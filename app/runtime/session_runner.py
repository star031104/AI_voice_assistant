from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from typing import Any, Dict, List

from app.agent.loop import run_agent
from app.agent.final_renderer import render_final_outputs
from app.agent.intent_router import route_intent
from app.agent.final_phase import _direct_answer_from_tool, _compact_json, apply_evidence_caution
from app.audio.player import play_audio
from app.audio.tts_state import set_tts_state
from app.audio.tts_gate import judge_tts_text
from app.clients.tts import check_tts_service, generate_tts
from app.config import get_data_dir, get_llm_api_key
from app.core.final_reply import safe_final_reply
from app.core.text_sanitizer import sanitize_for_tts
from app.memory.classifier import classify_memory
from app.memory.gate import should_run_memory_classifier
from app.memory.manager import retrieve_memories, upsert_memory
from app.memory.action_memory import record_action_memory
from app.workspace.intelligence import update_workspace_after_turn, maybe_update_workspace_faq, sync_action_experience_to_workspace
from app.runtime.interrupts import InterruptController
from app.runtime.pending_actions import get_latest_pending_action, mark_pending_action
from app.runtime.pending_tts import create_pending_tts
from app.runtime.state import set_last_performance, set_last_tool_results
from app.session.manager import add_message, compress_session_if_needed
from app.streaming.tts_streamer import speak_text_segmented
from app.tools.defaults import build_default_registry
from app.utils.logging import log_event, log_exception, user_notice


CONFIRM_WORDS = {"确认", "确定", "是", "yes", "y", "ok", "继续", "执行"}
CANCEL_WORDS = {"取消", "算了", "不要", "no", "n", "停止"}


@dataclass
class TurnResult:
    reply: str
    tts_reply: str = ""
    debug_reply: str = ""
    topic: str = "日常闲聊"
    tool_calls: List[Dict[str, Any]] = field(default_factory=list)
    rag_evidence: Dict[str, Any] = field(default_factory=dict)
    memory_updates: List[Dict[str, Any]] = field(default_factory=list)
    pending_actions: List[Dict[str, Any]] = field(default_factory=list)
    performance: Dict[str, Any] = field(default_factory=dict)
    tts_status: Dict[str, Any] = field(default_factory=dict)
    debug: Dict[str, Any] = field(default_factory=dict)
    user_notices: List[str] = field(default_factory=list)
    handled_pending_only: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return {
            "reply": self.reply,
            "tts_reply": self.tts_reply,
            "debug_reply": self.debug_reply,
            "topic": self.topic,
            "tool_calls": self.tool_calls,
            "rag_evidence": self.rag_evidence,
            "memory_updates": self.memory_updates,
            "pending_actions": self.pending_actions,
            "performance": self.performance,
            "tts_status": self.tts_status,
            "debug": self.debug,
            "user_notices": self.user_notices,
            "handled_pending_only": self.handled_pending_only,
        }


def _is_confirm(text: str) -> bool:
    return str(text).strip().lower() in CONFIRM_WORDS


def _is_cancel(text: str) -> bool:
    return str(text).strip().lower() in CANCEL_WORDS


def _extract_rag(tool_results: List[Dict[str, Any]]) -> Dict[str, Any]:
    rag_items = [x for x in tool_results if x.get("tool") in {"search"}]
    if not rag_items:
        return {}
    item = rag_items[-1]
    return {
        "mode": item.get("mode"),
        "search_queries": item.get("queries") or item.get("search_queries") or item.get("query"),
        "pages": item.get("pages"),
        "evidence_count": item.get("evidence_count"),
        "evidence_judge": item.get("evidence_judge"),
        "second_search": item.get("second_search"),
        "grounded_answer": item.get("grounded_answer"),
        "evidence_text": item.get("evidence_text"),
        "search_results": item.get("results") or item.get("search_results"),
    }


class SessionRunner:
    """CLI / WebUI / future API 的统一单轮运行层。"""

    def __init__(self, config: Dict[str, Any], registry=None, interrupt: InterruptController | None = None) -> None:
        self.config = config
        self.registry = registry or build_default_registry()
        self.interrupt = interrupt or InterruptController()
        self._tts_available_cache: bool | None = None

    def check_tts_available(self) -> bool:
        runtime_config = self.config.get("runtime", {})
        tts_config = self.config.get("tts", {})
        if not runtime_config.get("enable_tts", True):
            return False
        if self._tts_available_cache is None:
            if tts_config.get("check_service_on_startup", True):
                self._tts_available_cache = check_tts_service(tts_config)
            else:
                self._tts_available_cache = True
        return bool(self._tts_available_cache)

    def _execute_pending_tool(self, pending: Dict[str, Any]) -> TurnResult:
        tool_name = pending.get("tool")
        args = pending.get("args") or {}
        context = {
            "config": self.config,
            "llm_config": self.config.get("llm", {}),
            "rag_config": self.config.get("rag", {}),
            "role_config": self.config.get("role", {}),
            "user_text": "用户确认执行工具",
            "topic": "工具确认",
            "related_memories": [],
            "tool_results": [],
            "_confirmed_tool": True,
        }
        result = self.registry.run(tool_name, args, context)
        pending_id = pending.get("id")
        if result.get("ok"):
            if pending_id:
                mark_pending_action(self.config, pending_id, "executed")
            if tool_name == "memory_delete":
                deleted_count = int(result.get("deleted_count", 0) or 0)
                if deleted_count > 0:
                    reply = f"已删除相关记忆，共 {deleted_count} 条。"
                else:
                    reply = "我没有找到匹配的长期记忆，因此没有删除任何内容。"
            elif tool_name == "memory_update":
                reply = result.get("summary") or f"已确认执行 {tool_name}。"
            elif str(tool_name or "").startswith("skill_"):
                reply = _direct_answer_from_tool(str(tool_name), result, "用户确认执行工具") or result.get("summary") or f"已确认执行 {tool_name}。"
            else:
                reply = _direct_answer_from_tool(str(tool_name), result, "用户确认执行工具") or f"已确认执行 {tool_name}。"
        else:
            if pending_id:
                mark_pending_action(self.config, pending_id, "failed")
            reply = f"{tool_name} 执行失败：{result.get('error') or result.get('summary')}"
        log_event("tool", "pending_tool_executed", {"tool": tool_name, "args": args, "result": result, "pending_id": pending_id}, self.config)
        return TurnResult(reply=reply, topic="工具确认", tool_calls=[result], pending_actions=[pending], handled_pending_only=True)

    def _play_tts(self, tts_reply: str, display_reply: str | None = None) -> Dict[str, Any]:
        runtime_config = self.config.get("runtime", {})
        tts_config = self.config.get("tts", {})
        status: Dict[str, Any] = {"enabled": bool(runtime_config.get("enable_tts", True)), "played": False, "skipped": False}
        if not status["enabled"]:
            status.update({"skipped": True, "reason": "runtime.enable_tts=false"})
            return status
        if not self.check_tts_available():
            status.update({"skipped": True, "reason": "GPT-SoVITS 服务不可用"})
            return status
        start = time.perf_counter()
        gate = judge_tts_text(tts_reply, tts_config)
        log_event("tts", "tts_gate", gate.to_dict(), self.config)
        if not gate.should_tts:
            status.update({"skipped": True, "reason": gate.reason})
            return status
        tts_text = sanitize_for_tts(gate.speak_text or tts_reply)
        if not tts_text:
            status.update({"skipped": True, "reason": "回复清洗后为空"})
            return status
        try:
            set_tts_state(self.config, "speaking", reason="play_tts")
            if tts_config.get("segmented_playback", False):
                paths = speak_text_segmented(tts_text, config=self.config, tts_config=tts_config, interrupt=self.interrupt)
                status.update({"played": True, "segmented": True, "segments": len(paths), "paths": [str(x) for x in paths]})
            else:
                output_dir = get_data_dir(self.config) / "outputs" / "audio"
                output_dir.mkdir(parents=True, exist_ok=True)
                audio_path = output_dir / f"reply_{int(time.time() * 1000)}.wav"
                output_path = generate_tts(tts_text, audio_path, tts_config)
                play_audio(str(output_path))
                status.update({"played": True, "segmented": False, "path": str(output_path)})
            status["elapsed_ms"] = round((time.perf_counter() - start) * 1000, 2)
            return status
        except Exception as exc:
            log_exception("tts", "tts_failed", exc, config=self.config)
            pending = create_pending_tts(self.config, tts_text, reason="tts_failed", meta={"error": str(exc), "reply_preview": str(display_reply or tts_reply)[:300]})
            status.update({"played": False, "error": str(exc), "pending_tts_id": pending.get("id"), "elapsed_ms": round((time.perf_counter() - start) * 1000, 2)})
            return status
        finally:
            try:
                set_tts_state(self.config, "idle", reason="play_tts_finished")
            except Exception:
                pass


    def _should_tts_block_turn(self) -> bool:
        """Whether a user turn should wait for TTS generation/playback.

        For an interactive assistant the screen reply should come back first;
        voice can continue in the background.  Set
        `tts.block_turn_until_done: true` only when synchronous voice playback
        is required for a special environment.
        """
        tts_config = self.config.get("tts", {}) or {}
        return bool(tts_config.get("block_turn_until_done", False))

    def _schedule_tts(self, tts_reply: str, display_reply: str | None = None, *, reason: str = "background_tts") -> Dict[str, Any]:
        """Start TTS in a daemon thread and return immediately.

        `_play_tts` intentionally keeps all existing checks, caching, segmented
        playback and pending-tts behavior.  This wrapper only changes *when* the
        caller waits: normal chat/weather turns no longer block for tens of
        seconds while GPT-SoVITS generates or plays audio.
        """
        runtime_config = self.config.get("runtime", {}) or {}
        if not runtime_config.get("enable_tts", True):
            return {"enabled": False, "played": False, "skipped": True, "reason": "runtime.enable_tts=false"}

        preview = str(display_reply or tts_reply or "")[:300]
        status: Dict[str, Any] = {
            "enabled": True,
            "played": False,
            "skipped": False,
            "async": True,
            "scheduled": True,
            "reason": reason,
        }

        def _worker() -> None:
            start = time.perf_counter()
            try:
                inner_status = self._play_tts(tts_reply, display_reply=display_reply)
                log_event(
                    "tts",
                    "tts_async_finished",
                    {"status": inner_status, "elapsed_ms": round((time.perf_counter() - start) * 1000, 2), "reply_preview": preview},
                    self.config,
                )
            except Exception as exc:  # pragma: no cover - defensive safety net
                log_exception("tts", "tts_async_worker_failed", exc, config=self.config, extra={"reply_preview": preview})

        thread = threading.Thread(target=_worker, name="tts-background", daemon=True)
        thread.start()
        log_event("tts", "tts_async_scheduled", {"reason": reason, "reply_preview": preview}, self.config)
        return status

    def _play_or_schedule_tts(self, tts_reply: str, display_reply: str | None = None, *, reason: str = "turn_tts") -> Dict[str, Any]:
        if str(reason or "").startswith("proactive_screen") or str(reason or "").startswith("window_switch"):
            return {"enabled": bool((self.config.get("runtime", {}) or {}).get("enable_tts", True)), "played": False, "skipped": True, "reason": "window_switch_no_tts"}
        if self._should_tts_block_turn():
            return self._play_tts(tts_reply, display_reply=display_reply)
        return self._schedule_tts(tts_reply, display_reply=display_reply, reason=reason)

    def _direct_tool_tts_enabled(self, tool_name: str) -> bool:
        """Return whether direct-tool fast-path replies should be spoken.

        Operational/tool-management answers can be long and are mainly meant for
        the screen. Skipping TTS for those paths prevents simple requests such as
        "列出当前安装的 skills" from being delayed by the voice pipeline.
        """
        fast_cfg = ((self.config.get("runtime", {}) or {}).get("direct_tool_fast_path", {}) or {})
        if fast_cfg.get("skip_tts", False):
            return False
        skip_tools = set(fast_cfg.get("skip_tts_tools") or [
            "skill_list", "skill_inspect", "skill_validate", "skill_create", "skill_install", "skill_enable", "skill_uninstall",
            "search",
            "workspace_read", "session_search", "session_status", "memory_search", "memory_get", "memory_list",
            "screen_capture", "screen_read_text", "screen_window_list", "screen_window_capture", "screen_watch_start", "screen_watch_stop", "screen_watch_status",
        ])
        return str(tool_name or "") not in skip_tools

    def _fallback_tool_reply(self, tool_name: str, result: Dict[str, Any]) -> str:
        if not result.get("ok"):
            return f"{tool_name} 执行失败：{result.get('error') or result.get('summary') or '未知错误'}"
        if result.get("summary"):
            return str(result.get("summary"))
        content = result.get("content")
        if content not in [None, "", [], {}]:
            text = _compact_json({"tool": tool_name, "content": content}, max_chars=1200)
            return f"{tool_name} 已执行完成：\n{text}"
        return f"{tool_name} 已执行完成。"

    def _run_direct_tool_fast_path(self, user_text: str, route, round_start: float, enable_tts: bool | None = None) -> TurnResult:
        """Execute deterministic IntentRoute directly from SessionRunner.

        This is the real fast-path: it bypasses planner, workflow selection,
        reflection, LLM finalization, workspace intelligence and memory
        classification. It is used for explicit operational requests such as
        skill_list / skill_create / search / current_time.
        """
        runtime_config = self.config.get("runtime", {})
        llm_config = self.config.get("llm", {})
        role_config = self.config.get("role", {})
        context = {
            "config": self.config,
            "llm_config": llm_config,
            "rag_config": self.config.get("rag", {}),
            "role_config": role_config,
            "user_text": user_text,
            "topic": route.topic,
            "related_memories": [],
            "tool_results": [],
            "_fast_path": True,
        }
        result = self.registry.run(route.direct_tool, route.tool_args or {}, context)
        tool_results = [result]

        if result.get("requires_confirmation"):
            reply = result.get("message") or f"我准备调用 {route.direct_tool}，需要你确认。回复“确认”继续，或回复“取消”。"
            pending_actions = [result.get("pending_tool") or {"tool": route.direct_tool, "args": route.tool_args or {}}]
        else:
            reply = _direct_answer_from_tool(route.direct_tool, result, user_text) or self._fallback_tool_reply(route.direct_tool, result)
            reply = safe_final_reply(apply_evidence_caution(reply, tool_results)).strip()
            pending_actions = []

        rendered = render_final_outputs(reply, tool_results)
        display_reply = safe_final_reply(rendered.reply)
        tts_reply = rendered.tts_reply or display_reply
        debug_reply = rendered.debug_reply

        set_last_tool_results(self.config, tool_results)
        current_topic = route.topic or runtime_config.get("default_topic", "日常闲聊")
        add_message(self.config, current_topic, "user", user_text)
        add_message(self.config, current_topic, "assistant", display_reply)
        compress_session_if_needed(self.config, current_topic, llm_config)

        should_tts = self._direct_tool_tts_enabled(route.direct_tool)
        if enable_tts is False:
            should_tts = False
        tts_status: Dict[str, Any]
        if should_tts:
            tts_status = self._play_or_schedule_tts(tts_reply, display_reply=display_reply, reason=f"direct_tool:{route.direct_tool}")
        else:
            tts_status = {"enabled": bool(runtime_config.get("enable_tts", True)), "played": False, "skipped": True, "reason": f"direct_tool_fast_path_skip_tts:{route.direct_tool}"}

        total_elapsed_ms = round((time.perf_counter() - round_start) * 1000, 2)
        perf = {
            "topic": current_topic,
            "elapsed_ms": total_elapsed_ms,
            "tool_elapsed_ms": sum(float(x.get("elapsed_ms", 0) or 0) for x in tool_results),
            "rag_elapsed_ms": sum(float(x.get("elapsed_ms", 0) or 0) for x in tool_results if x.get("tool") in {"search"}),
            "memory_elapsed_ms": 0,
            "tts_elapsed_ms": float(tts_status.get("elapsed_ms", 0) or 0),
            "tool_calls": len(tool_results),
            "fast_path": True,
            "direct_tool": route.direct_tool,
        }
        set_last_performance(self.config, perf)
        log_event("agent", "direct_tool_fast_path_finished", {"tool": route.direct_tool, "topic": current_topic, "elapsed_ms": total_elapsed_ms, "reply_preview": display_reply[:300]}, self.config)
        log_event("agent", "user_turn_finished", {"topic": current_topic, "elapsed_ms": total_elapsed_ms, "reply_preview": display_reply[:300], "tool_calls": len(tool_results), "fast_path": True}, self.config)
        return TurnResult(
            reply=display_reply,
            tts_reply=tts_reply,
            debug_reply=debug_reply,
            topic=current_topic,
            tool_calls=tool_results,
            rag_evidence=_extract_rag(tool_results),
            pending_actions=pending_actions,
            performance=perf,
            tts_status=tts_status,
            debug={"intent_route": route.to_dict(), "fast_path": True},
        )

    def run_user_turn(self, user_text: str, enable_tts: bool | None = None) -> TurnResult:
        round_start = time.perf_counter()
        runtime_config = self.config.get("runtime", {})
        llm_config = self.config.get("llm", {})
        role_config = self.config.get("role", {})
        if enable_tts is not None:
            runtime_config = dict(runtime_config)
            runtime_config["enable_tts"] = bool(enable_tts)
            self.config["runtime"] = runtime_config

        pending_confirmation = get_latest_pending_action(self.config)
        if pending_confirmation:
            if _is_confirm(user_text):
                return self._execute_pending_tool(pending_confirmation)
            if _is_cancel(user_text):
                mark_pending_action(self.config, pending_confirmation.get("id", ""), "cancelled")
                return TurnResult(reply="已取消待确认操作。", topic="工具确认", pending_actions=[pending_confirmation], handled_pending_only=True)
            return TurnResult(reply=f"当前有一个工具操作等待确认：{pending_confirmation.get('tool')}。回复“确认”继续，或回复“取消”。", topic="工具确认", pending_actions=[pending_confirmation], handled_pending_only=True)

        log_event("agent", "user_turn_input", {"user_text": user_text}, self.config)

        # Real direct-tool fast path. Keep memory_create in the normal path so
        # the memory extractor can save the fact after the agent result.
        route = route_intent(user_text)
        fast_cfg = ((runtime_config.get("direct_tool_fast_path", {}) or {}))
        if fast_cfg.get("enabled", True) and route.should_bypass_agent and route.direct_tool:
            return self._run_direct_tool_fast_path(user_text, route, round_start, enable_tts=enable_tts)

        memory_start = 0.0
        memory_elapsed_ms = 0.0
        memory_updates: List[Dict[str, Any]] = []
        related_memories = []
        if runtime_config.get("enable_memory", True):
            related_memories = retrieve_memories(self.config, user_text)
        result = run_agent(
            user_text=user_text,
            config=self.config,
            llm_config=llm_config,
            role_config=role_config,
            related_memories=related_memories,
            registry=self.registry,
            default_topic=runtime_config.get("default_topic", "日常闲聊"),
        )
        raw_reply = safe_final_reply(result.answer)
        rendered = render_final_outputs(raw_reply, result.tool_results)
        reply = safe_final_reply(rendered.reply)
        tts_reply = rendered.tts_reply or reply
        debug_reply = rendered.debug_reply
        current_topic = result.topic or runtime_config.get("default_topic", "日常闲聊")
        set_last_tool_results(self.config, result.tool_results)

        # Action Memory：记录工具路径，供后续类似任务优先选择稳定工具/避免失败路径。
        try:
            record_action_memory(self.config, user_text=user_text, tool_results=result.tool_results, success=bool(reply), answer=reply)
        except Exception as exc:
            log_exception("memory", "action_memory_record_failed", exc, config=self.config)

        # Workspace Intelligence：对项目/任务/知识类内容做轻量主动沉淀，避免把所有内容都塞进 Prompt。
        try:
            update_workspace_after_turn(self.config, user_text=user_text, reply=reply, tool_results=result.tool_results)
            maybe_update_workspace_faq(self.config, user_text=user_text, reply=reply)
            sync_action_experience_to_workspace(self.config, user_text=user_text, reply=reply, tool_results=result.tool_results, success=bool(reply))
        except Exception as exc:
            log_exception("agent", "workspace_intelligence_update_failed", exc, config=self.config)

        add_message(self.config, current_topic, "user", user_text)
        add_message(self.config, current_topic, "assistant", reply)
        compress_session_if_needed(self.config, current_topic, llm_config)

        memory_start = time.perf_counter()
        gate = should_run_memory_classifier(user_text, reply, result.memory_should_update, runtime_config)
        log_event("memory", "memory_gate", gate.to_dict() | {"user_text": user_text}, self.config)
        memory_saved = False
        if runtime_config.get("enable_memory", True) and gate.should_run:
            for memory_item in classify_memory(user_text, reply, llm_config):
                saved = upsert_memory(self.config, memory_item, llm_config, user_text=user_text)
                memory_updates.append(saved)
                if saved.get("target") == "memory":
                    memory_saved = True
                log_event("memory", "memory_saved", {"content": saved.get("content"), "id": saved.get("id"), "sensitive": saved.get("sensitive"), "category": saved.get("category")}, self.config)
        memory_elapsed_ms = round((time.perf_counter() - memory_start) * 1000, 2)

        remember_words = ["记住", "记一下", "帮我记", "保存", "记录"]
        if memory_saved and any(w in user_text for w in remember_words) and ("无法保存" in reply or "不能保存" in reply or "暂时无法" in reply):
            reply = "好的，我已经记住啦。"
            tts_reply = reply
            debug_reply = debug_reply or "记忆保存成功，已覆盖工具失败造成的消极回复。"

        tts_start = time.perf_counter()
        tts_status = self._play_or_schedule_tts(tts_reply, display_reply=reply, reason="normal_turn")
        tts_elapsed_ms = round((time.perf_counter() - tts_start) * 1000, 2)
        total_elapsed_ms = round((time.perf_counter() - round_start) * 1000, 2)
        rag_elapsed_ms = sum(float(x.get("elapsed_ms", 0) or 0) for x in result.tool_results if x.get("tool") in {"search"})
        tool_elapsed_ms = sum(float(x.get("elapsed_ms", 0) or 0) for x in result.tool_results)
        perf = {
            "topic": current_topic,
            "total_elapsed_ms": total_elapsed_ms,
            "llm_elapsed_ms": "见 logs/debug/agent.log 的 llm_call_finished",
            "rag_elapsed_ms": round(rag_elapsed_ms, 2),
            "embedding_elapsed_ms": "RAG 内部，降级时可能为空",
            "rerank_elapsed_ms": "RAG 内部，降级时可能为空",
            "tool_elapsed_ms": round(tool_elapsed_ms, 2),
            "tool_calls": len(result.tool_results),
            "degraded": any(not x.get("ok", True) or x.get("degraded") for x in result.tool_results),
            "memory_elapsed_ms": memory_elapsed_ms,
            "tts_elapsed_ms": tts_elapsed_ms,
            "memory_saved": memory_saved,
            "reply_chars": len(reply),
            "tts_reply_chars": len(tts_reply),
        }
        set_last_performance(self.config, perf)
        log_event("performance", "round_performance", perf, self.config)
        log_event("agent", "user_turn_finished", {"topic": current_topic, "elapsed_ms": total_elapsed_ms, "reply_preview": reply[:300], "tool_calls": len(result.tool_results)}, self.config)
        return TurnResult(
            reply=reply,
            tts_reply=tts_reply,
            debug_reply=debug_reply,
            topic=current_topic,
            tool_calls=result.tool_results,
            rag_evidence=_extract_rag(result.tool_results),
            memory_updates=memory_updates,
            pending_actions=[get_latest_pending_action(self.config)] if get_latest_pending_action(self.config) else [],
            performance=perf,
            tts_status=tts_status,
            debug={"plan": result.plan, "observations": result.observations, "raw_actions": result.raw_actions, "final_render": rendered.to_dict()},
        )


def run_user_turn(user_text: str, config: Dict[str, Any], registry=None, interrupt: InterruptController | None = None, enable_tts: bool | None = None) -> TurnResult:
    return SessionRunner(config=config, registry=registry, interrupt=interrupt).run_user_turn(user_text, enable_tts=enable_tts)
