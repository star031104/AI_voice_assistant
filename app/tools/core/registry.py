from __future__ import annotations

import json
import time
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeout
from typing import Any, Dict, List

from app.tools.core.schema import Tool, ToolCall
from app.utils.logging import log_event, log_exception
from app.runtime.pending_actions import create_pending_action
from app.agent.intent_router import is_memory_create_request, is_memory_update_request


from app.tools.core.aliases import resolve_tool_alias
from app.tools.core.policy import resolve_tool_policy
from app.tools.core.groups import tools_in_group


def _is_plain_memory_create_request(text: str) -> bool:
    return is_memory_create_request(text)


def _is_memory_update_request(text: str) -> bool:
    return is_memory_update_request(text)


def _apply_common_arg_aliases(tool: Tool, args: Dict[str, Any]) -> Dict[str, Any]:
    """Repair common LLM parameter aliases before schema validation.

    This is intentionally conservative: it only fills a missing canonical key
    when a semantically equivalent alias exists. It prevents generic failures
    like task_plan(query=...) while keeping tool schemas strict.
    """
    args = dict(args or {})
    props = (tool.parameters or {}).get("properties", {}) or {}
    aliases = {
        "query": ["q", "question", "task", "goal", "prompt", "text"],
        "task": ["query", "goal", "title", "prompt", "text", "question"],
        "content": ["text", "body", "note", "markdown"],
        "path": ["file", "filename", "filepath"],
        "task_id": ["id"],
    }
    for canonical, candidates in aliases.items():
        if canonical in props and canonical not in args:
            for alt in candidates:
                if alt in args and args.get(alt) not in [None, ""]:
                    args[canonical] = args[alt]
                    break
    return args


def _compact_value(value: Any, max_chars: int) -> Any:
    if isinstance(value, str):
        return value if len(value) <= max_chars else value[:max_chars] + "\n...（内容过长，已截断）"
    if isinstance(value, list):
        return [_compact_value(v, max_chars) for v in value[:20]]
    if isinstance(value, dict):
        return {k: _compact_value(v, max_chars) for k, v in value.items()}
    return value


def summarize_tool_result(result: Dict[str, Any], max_chars: int = 800) -> str:
    if not result:
        return "工具没有返回内容。"
    if not result.get("ok"):
        return f"工具失败：{result.get('error') or result.get('details') or '未知错误'}"

    if result.get("tool") == "search" or "evidence_count" in result:
        count = result.get("evidence_count", 0)
        judge = result.get("evidence_judge") or {}
        confidence = judge.get("confidence", "")
        enough = judge.get("enough", "")
        return f"联网搜索完成，证据数：{count}，证据足够：{enough}，置信度：{confidence}。"

    if result.get("tool") == "memory_delete":
        return f"记忆删除完成，删除数量：{result.get('deleted_count', 0)}。"
    if result.get("tool") == "memory_update":
        if result.get("skipped") and result.get("handled_by") == "memory_extractor":
            return "普通新增记忆交由长期记忆抽取器处理。"
        return f"记忆更新完成，更新数量：{result.get('updated_count', 0)}。"
    if str(result.get("tool") or "").startswith("skill_"):
        if result.get("tool") == "skill_list":
            return f"Skill 列表读取完成，数量：{result.get('count', 0)}。"
        if result.get("name"):
            return f"Skill 操作完成：{result.get('name')}。"
        return "Skill 操作完成。"
    if result.get("tool") in {"browser_page_context", "browser_video_context"}:
        return str(result.get("answer") or result.get("summary") or "浏览器上下文读取完成。")[:max_chars]

    if str(result.get("tool") or "").startswith("screen_"):
        tool = str(result.get("tool") or "")
        if tool == "screen_capture":
            return f"屏幕截图完成，尺寸：{result.get('width', '?')}x{result.get('height', '?')}。"
        if tool == "screen_read_text":
            return f"VLM 屏幕文字读取完成，返回字符数：{len(str(result.get('visible_text') or (result.get('content') or {}).get('visible_text') or ''))}。"
        if tool == "screen_analyze":
            return str(result.get("answer") or result.get("summary") or "屏幕分析完成。")[:max_chars]
        if tool == "screen_watch_start":
            return "已开始屏幕观察。"
        if tool == "screen_watch_stop":
            return "已停止屏幕观察。"
        if tool == "screen_watch_status":
            return str(result.get("summary") or "屏幕观察状态已读取。")[:max_chars]
        return "屏幕工具执行完成。"

    if "memories" in result:
        return f"记忆召回完成，数量：{len(result.get('memories') or [])}。"
    if "recent_messages" in result:
        return f"会话上下文读取完成，消息数：{len(result.get('recent_messages') or [])}。"
    if "content" in result:
        text = str(result.get("content") or "")
        return text[:max_chars] + ("..." if len(text) > max_chars else "")

    text = json.dumps(result, ensure_ascii=False)
    return text[:max_chars] + ("..." if len(text) > max_chars else "")


class ToolRegistry:
    def __init__(self) -> None:
        self._tools: Dict[str, Tool] = {}

    def register(self, tool: Tool) -> None:
        # If legacy tool definitions did not set group, infer it from OpenClaw-style groups.
        if getattr(tool, "group", "general") == "general":
            for group_name, names in __import__("app.tools.core.groups", fromlist=["TOOL_GROUPS"]).TOOL_GROUPS.items():
                if tool.name in names:
                    tool.group = group_name
                    break
        self._tools[tool.name] = tool

    def get(self, name: str) -> Tool | None:
        return self._tools.get(name)

    def _model_visible_names(self, config: Dict[str, Any] | None = None, user_text: str = "") -> set[str]:
        """Return tools exposed to the model.

        Tools can remain registered and executable while being hidden from the
        default prompt. This keeps the model's tool menu small, but still lets
        explicit user requests such as "调用联网搜索" expose the canonical search tool for
        the current turn.
        """
        tools_config = ((config or {}).get("tools", {}) or {})
        visible = tools_config.get("model_visible") or tools_config.get("exposed")
        if not visible:
            visible = [
                "search", "system_info", "current_time", "geolocation",
                "memory_search", "memory_delete",
                "session_status", "session_search",
                "workspace_read", "workspace_note", "workspace_edit",
                "task_plan", "task_continue", "healthcheck",
            ]
        names = {str(x) for x in visible}

        # 普通“记住/保存某个事实”由 Memory Extractor 负责，不暴露 memory_update，
        # 避免模型同时走工具确认和自动记忆抽取，造成重复写入/确认失败。
        if _is_plain_memory_create_request(user_text):
            names.discard("memory_update")
            names.discard("workspace_note")
            names.discard("workspace_edit")
        if _is_memory_update_request(user_text):
            names.add("memory_update")

        explicit_text = str(user_text or "").lower()
        # Hidden but still callable tools: expose their spec only when the user
        # explicitly names the tool. This avoids prompt bloat while preserving
        # advanced/manual usage.
        for name in self._tools:
            if name.lower() in explicit_text:
                names.add(name)

        # Natural-language explicit requests for risky/manual tools.
        if any(k in explicit_text for k in ["执行命令", "运行命令", "终端", "shell", "powershell", "cmd", "命令行"]):
            names.add("exec")
        if any(k in explicit_text for k in ["web_search", "网页搜索", "联网搜索", "搜索工具"]):
            names.add("search")
        if any(k in explicit_text for k in ["web_fetch", "抓网页", "网页正文"]):
            names.add("web_fetch")
        return names

    def list_tools(self, config: Dict[str, Any] | None = None, user_text: str = "", include_hidden: bool = False) -> List[Dict[str, Any]]:
        visible_names = set(self._tools) if include_hidden else self._model_visible_names(config, user_text)
        return [tool.to_model_spec() for name, tool in self._tools.items() if name in visible_names]

    def describe_tools(self, config: Dict[str, Any] | None = None, user_text: str = "", include_hidden: bool = False) -> str:
        specs = self.list_tools(config=config, user_text=user_text, include_hidden=include_hidden)
        lines = []
        for spec in specs:
            lines.append(f"- {spec.get('name')}: {spec.get('description')}\n  parameters: {spec.get('parameters')}")
        return "\n".join(lines)

    def _runtime_config(self, context: Dict[str, Any]) -> Dict[str, Any]:
        config = context.get("config", {}) if isinstance(context, dict) else {}
        return config.get("tool_runtime", {}) or {}



    def _tool_policy(self, tool: Tool, context: Dict[str, Any]) -> Dict[str, Any]:
        # Central resolver keeps YAML policy, group/default policy and runtime
        # defaults separate from the Python Tool dataclass.  This fixes the old
        # issue where app/tools/search/__init__.py timeout_seconds=90 could win
        # unexpectedly over config-level runtime/tool policy.
        return resolve_tool_policy(tool, context).to_dict()

    def _permission_result(self, tool: Tool, name: str, args: Dict[str, Any], policy: Dict[str, Any], context: Dict[str, Any]) -> Dict[str, Any] | None:
        config = context.get("config", {}) if isinstance(context, dict) else {}
        if not policy.get("enabled", True):
            result = {
                "ok": False,
                "tool": name,
                "error": f"工具 {name} 未启用。",
                "summary": f"工具 {name} 被权限系统禁用。",
                "permission_denied": True,
            }
            log_event("tool", "tool_permission_denied", {"tool": name, "reason": "disabled", "args": args}, config)
            return result

        if policy.get("risk_level") == "high" and not context.get("_confirmed_tool"):
            message = f"我准备执行高风险工具 {name}，需要你明确确认。回复“确认”继续，或回复“取消”。"
            pending = create_pending_action(config, name, args, risk_level="high", message=message)
            result = {
                "ok": False,
                "tool": name,
                "error": f"高风险工具 {name} 默认禁止自动执行。",
                "summary": f"高风险工具 {name} 需要用户确认或修改配置后才能执行。",
                "requires_confirmation": True,
                "pending_tool": pending,
                "pending_id": pending.get("id"),
                "message": message,
            }
            log_event("tool", "tool_requires_confirmation", {"tool": name, "risk": "high", "args": args, "pending_id": pending.get("id")}, config)
            return result

        if policy.get("requires_confirmation") and not context.get("_confirmed_tool"):
            message = f"我准备调用 {name} 执行写入或中风险操作，是否确认？回复“确认”继续，或回复“取消”。"
            pending = create_pending_action(config, name, args, risk_level=policy.get("risk_level", "medium"), message=message)
            result = {
                "ok": False,
                "tool": name,
                "error": f"工具 {name} 需要用户确认。",
                "summary": f"工具 {name} 等待用户确认。",
                "requires_confirmation": True,
                "pending_tool": pending,
                "pending_id": pending.get("id"),
                "message": message,
            }
            log_event("tool", "tool_requires_confirmation", {"tool": name, "risk": policy.get("risk_level"), "args": args, "pending_id": pending.get("id")}, config)
            return result
        return None

    def _execute_once(self, tool: Tool, cleaned_args: Dict[str, Any], context: Dict[str, Any], timeout: int) -> Dict[str, Any]:
        # 不使用 with：Future 超时后 shutdown(wait=False)，避免主流程被卡到 handler 真正结束。
        executor = ThreadPoolExecutor(max_workers=1)
        future = executor.submit(tool.handler, cleaned_args, context)
        try:
            return future.result(timeout=timeout)
        finally:
            executor.shutdown(wait=False, cancel_futures=True)

    def run(self, name: str, args: Dict[str, Any] | None, context: Dict[str, Any]) -> Dict[str, Any]:
        config = context.get("config", {}) if isinstance(context, dict) else {}
        runtime = self._runtime_config(context)
        start = time.perf_counter()

        original_name = name
        name, args = resolve_tool_alias(str(name or ""), args or {}, context)

        # 普通新增记忆不通过 memory_update 工具执行。
        # 保存新记忆由 session_runner 后置的 Memory Gate + Memory Extractor 统一处理；
        # memory_update 只用于“更新/修改已有记忆”。
        if name == "memory_update" and _is_plain_memory_create_request(context.get("user_text", "")):
            result = {
                "ok": True,
                "tool": "memory_update",
                "skipped": True,
                "handled_by": "memory_extractor",
                "summary": "普通新增记忆已交由长期记忆抽取器处理；memory_update 仅用于修改已有记忆。",
                "elapsed_ms": round((time.perf_counter() - start) * 1000, 2),
            }
            log_event("tool", "memory_update_redirected_to_extractor", {"args": args or {}, "user_text": context.get("user_text", "")}, config)
            return result

        tool = self.get(name)
        if not tool:
            result = {"ok": False, "error": f"未知工具：{name}", "tool": name}
            log_event("tool", "tool_unknown", {"tool": name, "args": args or {}, "result": result}, config)
            return result

        args = _apply_common_arg_aliases(tool, args or {})
        valid, errors, cleaned_args = tool.validate_args(args or {})
        if not valid:
            result = {
                "ok": False,
                "error": "工具参数校验失败",
                "details": errors,
                "tool": name,
                "args": args or {},
                "hint": "请修正参数后重新调用，或直接向用户说明缺少什么信息。",
            }
            log_event("tool", "tool_validation_failed", {"tool": name, "args": args or {}, "errors": errors}, config)
            return result

        policy = self._tool_policy(tool, context)
        permission_result = self._permission_result(tool, name, cleaned_args, policy, context)
        if permission_result is not None:
            return permission_result

        # 先尊重单个工具/配置里的策略，再用全局 runtime 兜底。
        # 旧版本全局 tool_runtime.retries 会覆盖 Tool(max_retries=0)，导致 search/RAG
        # 超时后被强制重试，单轮天气或调研会卡到 120 秒以上。
        timeout = int(policy.get("timeout_seconds") or runtime.get("timeout_seconds") or getattr(tool, "timeout_seconds", 60) or 60)
        retries = int(policy.get("max_retries") if policy.get("max_retries") is not None else runtime.get("retries", getattr(tool, "max_retries", 0) or 0))
        max_result_chars = int(policy.get("result_max_chars") or runtime.get("max_result_chars") or getattr(tool, "result_max_chars", 8000) or 8000)
        retry_delay = float(runtime.get("retry_delay_seconds", 0.4))

        last_error = ""
        for attempt in range(retries + 1):
            attempt_start = time.perf_counter()
            try:
                raw = self._execute_once(tool, cleaned_args, context, timeout=timeout)
                if not isinstance(raw, dict):
                    raw = {"ok": True, "result": raw}
                raw.setdefault("ok", True)
                raw.setdefault("tool", name)
                if original_name != name:
                    raw["requested_tool"] = original_name
                    raw["resolved_tool"] = name
                raw["elapsed_ms"] = round((time.perf_counter() - attempt_start) * 1000, 2)
                raw["effective_policy"] = {
                    "timeout_seconds": timeout,
                    "max_retries": retries,
                    "result_max_chars": max_result_chars,
                    "policy_sources": policy.get("policy_sources", {}),
                }
                raw["summary"] = summarize_tool_result(raw)

                compacted = _compact_value(raw, max_result_chars)
                if isinstance(compacted, dict):
                    compacted.setdefault("ok", raw.get("ok", True))
                    compacted.setdefault("tool", name)
                    compacted.setdefault("summary", raw.get("summary", ""))
                log_event(
                    "tool",
                    "tool_finished",
                    {
                        "tool": name,
                        "attempt": attempt + 1,
                        "args": cleaned_args,
                        "ok": compacted.get("ok") if isinstance(compacted, dict) else True,
                        "elapsed_ms": round((time.perf_counter() - start) * 1000, 2),
                        "summary": compacted.get("summary") if isinstance(compacted, dict) else "",
                    },
                    config,
                )
                return compacted if isinstance(compacted, dict) else {"ok": True, "tool": name, "result": compacted}

            except FutureTimeout:
                last_error = f"工具调用超时：{timeout} 秒"
                log_event("tool", "tool_timeout", {"tool": name, "attempt": attempt + 1, "timeout": timeout, "args": cleaned_args}, config)
            except Exception as exc:
                last_error = str(exc)
                log_exception("tool", "tool_exception", exc, config=config, extra={"tool": name, "attempt": attempt + 1, "args": cleaned_args})

            if attempt < retries and retry_delay > 0:
                time.sleep(retry_delay)

        result = {
            "ok": False,
            "error": last_error or "工具执行失败",
            "tool": name,
            "args": cleaned_args,
            "elapsed_ms": round((time.perf_counter() - start) * 1000, 2),
            "summary": f"工具 {name} 执行失败：{last_error or '未知错误'}",
            "effective_policy": {
                "timeout_seconds": timeout,
                "max_retries": retries,
                "result_max_chars": max_result_chars,
                "policy_sources": policy.get("policy_sources", {}),
            },
        }
        log_event("tool", "tool_failed", result, config)
        return result


__all__ = ["Tool", "ToolCall", "ToolRegistry", "summarize_tool_result"]
