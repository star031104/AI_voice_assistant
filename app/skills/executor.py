from __future__ import annotations

import importlib.util
import json
import re
import time
from pathlib import Path
from urllib.parse import quote
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any, Dict, List, Optional

from app.agent.observation import observe_tool_result
from app.planning.engine import DynamicPlanningEngine
from app.skills.models import SkillDefinition, SkillWorkflowResult, SkillWorkflowStep
from app.tools.core.registry import ToolRegistry
from app.utils.logging import log_event, log_exception
from app.runtime.state import set_last_workflow
from app.skills.state import make_run_id, save_workflow_run, update_workflow_run

_LOCATION_WORDS = ["我这里", "这里", "当地", "本地", "当前位置", "我这", "附近"]


def _now() -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S")


def _extract_explicit_location(text: str) -> str:
    text = str(text or "")
    if any(w in text for w in _LOCATION_WORDS):
        return ""
    for city in ["北京", "上海", "广州", "深圳", "杭州", "南京", "成都", "重庆", "武汉", "西安", "东京", "大阪", "纽约", "伦敦", "巴黎"]:
        if city in text:
            return city
    match = re.search(r"([\u4e00-\u9fff]{2,}(?:市|省|区|县|州|国))", text)
    return match.group(1) if match else ""


def _has_explicit_location(text: str) -> bool:
    return bool(_extract_explicit_location(text))


def _lookup_state(state: Dict[str, Any], path: str) -> Any:
    cur: Any = state
    for part in str(path).split("."):
        if isinstance(cur, dict):
            cur = cur.get(part)
        else:
            return ""
    return cur


def _location_parts_from_state(state: Dict[str, Any]) -> Dict[str, str]:
    loc = state.get("location") or state.get("geolocation") or {}
    if isinstance(loc, dict):
        content = loc.get("content") if isinstance(loc.get("content"), dict) else loc
        city = str(content.get("city") or content.get("city_name") or "").strip()
        region = str(content.get("region") or content.get("region_name") or "").strip()
        country = str(content.get("country_name") or content.get("country") or "").strip()
        full = " ".join([x for x in [city, region, country] if x])
        return {"city": city, "region": region, "country": country, "full": full, "query": full or city}
    return {"city": "", "region": "", "country": "", "full": "", "query": ""}


def _location_text_from_state(state: Dict[str, Any]) -> str:
    return _location_parts_from_state(state).get("query", "")


def _format_template(value: Any, *, user_text: str, state: Dict[str, Any]) -> Any:
    if isinstance(value, str):
        loc_parts = _location_parts_from_state(state)
        text = value.replace("{user_text}", user_text)
        text = text.replace("{location}", loc_parts.get("query", ""))
        text = text.replace("{location_city}", loc_parts.get("city", "") or loc_parts.get("query", ""))
        text = text.replace("{location_full}", loc_parts.get("full", ""))
        text = text.replace("{location_url}", quote(loc_parts.get("city", "") or loc_parts.get("query", ""), safe=""))
        for match in re.findall(r"\{([a-zA-Z0-9_.]+)\}", text):
            repl = _lookup_state(state, match)
            if repl in [None, ""] and match.startswith("location."):
                repl = _lookup_state(state, "location.content." + match.split(".", 1)[1])
            text = text.replace("{" + match + "}", str(repl or ""))
        return re.sub(r"\s+", " ", text).strip()
    if isinstance(value, list):
        return [_format_template(v, user_text=user_text, state=state) for v in value]
    if isinstance(value, dict):
        return {k: _format_template(v, user_text=user_text, state=state) for k, v in value.items()}
    return value


def _is_truthy(v: Any) -> bool:
    if isinstance(v, bool):
        return v
    if v in [None, "", [], {}]:
        return False
    if isinstance(v, (int, float)):
        return v != 0
    return True


def _condition_matches(condition: str, *, user_text: str, state: Dict[str, Any]) -> bool:
    condition = str(condition or "always").strip()
    if condition in {"always", "true"}:
        return True
    if condition in {"never", "false"}:
        return False
    if condition == "no_explicit_location":
        return not _has_explicit_location(user_text)
    if condition == "explicit_location":
        return _has_explicit_location(user_text)
    if condition == "has_location":
        return bool(_location_text_from_state(state))
    if condition == "missing_location":
        return not bool(_location_text_from_state(state))
    if condition.startswith("has_state:"):
        return _is_truthy(_lookup_state(state, condition.split(":", 1)[1]))
    if condition.startswith("missing_state:"):
        return not _is_truthy(_lookup_state(state, condition.split(":", 1)[1]))
    if condition.startswith("tool_failed:"):
        item = _lookup_state(state, condition.split(":", 1)[1])
        return isinstance(item, dict) and not item.get("ok", False)
    if condition.startswith("tool_ok:"):
        item = _lookup_state(state, condition.split(":", 1)[1])
        return isinstance(item, dict) and bool(item.get("ok"))
    if condition.startswith("evidence_not_enough:"):
        item = _lookup_state(state, condition.split(":", 1)[1])
        if not isinstance(item, dict):
            return True
        judge = item.get("evidence_judge") or {}
        if not judge:
            return int(item.get("evidence_count", 0) or 0) <= 0
        return not bool(judge.get("enough", True))
    if condition.startswith("contains_any:"):
        _, payload = condition.split(":", 1)
        path, _, words = payload.partition(":")
        value = str(_lookup_state(state, path) or "")
        return any(w and w in value for w in words.split("|") if w)
    if condition.startswith("equals:"):
        _, payload = condition.split(":", 1)
        path, _, expected = payload.partition(":")
        return str(_lookup_state(state, path) or "") == expected
    if condition.startswith("not_equals:"):
        _, payload = condition.split(":", 1)
        path, _, expected = payload.partition(":")
        return str(_lookup_state(state, path) or "") != expected
    return True


class SkillWorkflowExecutor:
    """Executes structured SKILL.md workflows.

    This executor now supports graph workflows, bounded real parallel tool calls,
    sub-workflows, persisted runs, pause/resume points and confirmation-aware
    continuation. It remains conservative by routing every tool through the same
    ToolRegistry permissions, timeout and logging layer.
    """

    def __init__(self, registry: ToolRegistry) -> None:
        self.registry = registry

    def _initial_state(self, user_text: str) -> Dict[str, Any]:
        explicit_location = _extract_explicit_location(user_text)
        state: Dict[str, Any] = {"user_text": user_text, "__last_ok__": True}
        if explicit_location:
            state["location"] = {"ok": True, "content": {"city": explicit_location, "source": "explicit_user_text"}, "summary": explicit_location}
        return state

    def _next_step_id(self, step: SkillWorkflowStep, result: Dict[str, Any], steps: List[SkillWorkflowStep], current_index: int, state: Dict[str, Any]) -> str:
        ok = bool(result.get("ok", True))
        # Multi-branch graph routing. Branches have priority over on_success/on_failure
        # when their condition matches. Example: branches: [{when: evidence_not_enough:search, next: retry}]
        for branch in step.branches or []:
            if not isinstance(branch, dict):
                continue
            cond = str(branch.get("when") or "always")
            target = str(branch.get("next") or "")
            if target and _condition_matches(cond, user_text=state.get("user_text", ""), state=state):
                return target
        if ok and step.on_success:
            return step.on_success
        if not ok and step.on_failure:
            return step.on_failure
        if step.loop_until and not _condition_matches(step.loop_until, user_text=state.get("user_text", ""), state=state):
            return step.id
        if step.next:
            return step.next
        if current_index + 1 < len(steps):
            return steps[current_index + 1].id
        return ""

    def _execute_single_tool(self, *, tool: str, args: Dict[str, Any], context: Dict[str, Any], config: Dict[str, Any], step_id: str, idx: int = 0) -> Dict[str, Any]:
        try:
            result = self.registry.run(tool, args, context)
        except Exception as exc:
            log_exception("agent", "skill_workflow_tool_exception", exc, config=config, extra={"step": step_id, "tool": tool})
            result = {"ok": False, "tool": tool, "error": str(exc), "summary": f"workflow 子工具 {tool} 执行失败"}
        result["tool"] = result.get("tool") or tool
        result["workflow_step"] = step_id
        if idx:
            result["parallel_index"] = idx
        return result

    def _execute_parallel_step(self, step: SkillWorkflowStep, *, user_text: str, state: Dict[str, Any], context: Dict[str, Any], config: Dict[str, Any]) -> Dict[str, Any]:
        items = [item for item in (step.parallel or []) if isinstance(item, dict) and item.get("tool")]
        max_workers = int(((config.get("skills", {}) or {}).get("workflow_engine", {}) or {}).get("max_parallel_tools", 4) or 4)
        if not items:
            return {"ok": True, "tool": "parallel", "summary": "并行步骤没有可执行子工具。", "results": []}

        def run_item(pair: tuple[int, Dict[str, Any]]) -> Dict[str, Any]:
            idx, item = pair
            tool = str(item.get("tool") or "")
            args = _format_template(item.get("args") or {}, user_text=user_text, state=state)
            result = self._execute_single_tool(tool=tool, args=args, context=context, config=config, step_id=step.id, idx=idx)
            result["parallel_parent_step"] = step.id
            if item.get("save_as"):
                result["save_as"] = item.get("save_as")
            return result

        indexed = list(enumerate(items, 1))
        results: List[Dict[str, Any]] = []
        # True bounded concurrency. Order is restored by parallel_index after completion.
        with ThreadPoolExecutor(max_workers=max(1, min(max_workers, len(indexed)))) as pool:
            futures = [pool.submit(run_item, pair) for pair in indexed]
            for fut in as_completed(futures):
                try:
                    results.append(fut.result())
                except Exception as exc:
                    log_exception("agent", "skill_workflow_parallel_future_failed", exc, config=config, extra={"step": step.id})
                    results.append({"ok": False, "tool": "parallel", "error": str(exc), "summary": "并行子步骤执行异常"})
        results.sort(key=lambda r: int(r.get("parallel_index", 9999) or 9999))
        for r in results:
            if r.get("save_as"):
                state[str(r.get("save_as"))] = r
        all_ok = all(bool(r.get("ok")) for r in results)
        return {
            "ok": all_ok,
            "tool": "parallel",
            "summary": f"并行步骤完成：{len(results)} 个子工具，成功 {sum(1 for r in results if r.get('ok'))} 个。",
            "results": results,
            "content": {"results": results},
        }


    def _execute_skill_python_step(self, skill: SkillDefinition, step: SkillWorkflowStep, *, args: Dict[str, Any], context: Dict[str, Any], config: Dict[str, Any], run_id: str) -> Dict[str, Any]:
        """Execute a trusted local Skill package Python entrypoint.

        This is intentionally not a Tool Registry entry. It is a Skill workflow
        extension for local, versioned Skill packages that need private package
        code while still being orchestrated by SKILL.md/workflow.yaml.
        """
        meta = skill.metadata if isinstance(skill.metadata, dict) else {}
        metadata = meta.get("metadata") if isinstance(meta.get("metadata"), dict) else meta
        local_agent = metadata.get("local_agent") if isinstance(metadata.get("local_agent"), dict) else {}
        if not bool(local_agent.get("allow_skill_python", False)):
            return {"ok": False, "tool": "skill_python", "error": "skill_python disabled for this skill", "summary": "Skill 未声明允许执行本地 Python 入口。"}
        if skill.trust not in {"builtin", "local"}:
            return {"ok": False, "tool": "skill_python", "error": f"untrusted skill: {skill.trust}", "summary": "非本地可信 Skill 不允许执行 Python 入口。"}

        root = Path(skill.root or "").resolve()
        if not root.exists():
            return {"ok": False, "tool": "skill_python", "error": "skill root missing", "summary": "Skill 根目录不存在。"}
        script = str(args.get("script") or args.get("module") or "").strip()
        function = str(args.get("function") or "run").strip() or "run"
        payload = args.get("payload") if isinstance(args.get("payload"), dict) else {}
        if not script:
            return {"ok": False, "tool": "skill_python", "error": "missing script", "summary": "Skill Python 步骤缺少 script。"}
        script_path = (root / script).resolve()
        try:
            script_path.relative_to(root)
        except Exception:
            return {"ok": False, "tool": "skill_python", "error": "script path escapes skill root", "summary": "Skill Python 脚本路径越界，已拒绝。"}
        if script_path.suffix.lower() != ".py" or not script_path.exists():
            return {"ok": False, "tool": "skill_python", "error": f"script not found: {script}", "summary": "Skill Python 脚本不存在。"}

        module_name = f"_local_skill_{re.sub(r'[^a-zA-Z0-9_]', '_', skill.name)}_{re.sub(r'[^a-zA-Z0-9_]', '_', step.id)}_{abs(hash(str(script_path))) % 100000}"
        try:
            spec = importlib.util.spec_from_file_location(module_name, script_path)
            if not spec or not spec.loader:
                return {"ok": False, "tool": "skill_python", "error": "failed to load module spec", "summary": "Skill Python 模块加载失败。"}
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)  # type: ignore[union-attr]
            entry = getattr(module, function, None)
            if not callable(entry):
                return {"ok": False, "tool": "skill_python", "error": f"function not found: {function}", "summary": "Skill Python 入口函数不存在。"}
            skill_context = dict(context or {})
            skill_context.update({"skill_name": skill.name, "skill_root": str(root), "workflow_run_id": run_id})
            result = entry(payload, skill_context)
            if not isinstance(result, dict):
                result = {"ok": True, "content": result, "summary": "Skill Python 入口已执行。"}
            result.setdefault("ok", True)
            result.setdefault("tool", "skill_python")
            result.setdefault("summary", result.get("answer") or result.get("message") or "Skill Python 入口已执行。")
            return result
        except Exception as exc:
            log_exception("agent", "skill_python_step_failed", exc, config=config, extra={"skill": skill.name, "step": step.id, "script": script})
            return {"ok": False, "tool": "skill_python", "error": str(exc), "summary": "Skill Python 入口执行失败。"}

    def _execute_subworkflow_step(self, step: SkillWorkflowStep, *, user_text: str, state: Dict[str, Any], context: Dict[str, Any], config: Dict[str, Any]) -> Dict[str, Any]:
        if not step.subworkflow:
            return {"ok": False, "tool": "subworkflow", "error": "missing subworkflow", "summary": "子 workflow 未指定名称"}
        if not context.get("allow_nested_workflow", True):
            return {"ok": False, "tool": "subworkflow", "error": "nested workflow disabled", "summary": "当前上下文不允许嵌套 workflow"}
        try:
            from app.skills.loader import load_workflow_skills
            skills = load_workflow_skills(config)
            child = skills.get(step.subworkflow)
            if not child:
                return {"ok": False, "tool": "subworkflow", "error": f"subworkflow not found: {step.subworkflow}", "summary": f"未找到子 workflow：{step.subworkflow}"}
            child_context = dict(context)
            child_context["allow_nested_workflow"] = False
            child_result = self.execute(child, user_text=user_text, context=child_context)
            return {
                "ok": bool(child_result.ok and child_result.completed),
                "tool": "subworkflow",
                "summary": f"子 workflow {step.subworkflow} 执行完成。",
                "content": child_result.to_prompt(),
                "child_workflow": child_result.to_prompt(),
            }
        except Exception as exc:
            log_exception("agent", "skill_workflow_subworkflow_failed", exc, config=config, extra={"step": step.id, "subworkflow": step.subworkflow})
            return {"ok": False, "tool": "subworkflow", "error": str(exc), "summary": f"子 workflow {step.subworkflow} 执行失败"}

    def execute(self, skill: SkillDefinition, *, user_text: str, context: Dict[str, Any], resume_run: Optional[Dict[str, Any]] = None, start_step_id: str = "", confirmed: bool = False) -> SkillWorkflowResult:
        config = context.get("config", {}) or {}
        workflow = skill.workflow
        run_id = str((resume_run or {}).get("id") or make_run_id(skill.name))
        state = dict((resume_run or {}).get("state") or self._initial_state(user_text))
        state["user_text"] = user_text or state.get("user_text", "")
        state["__workflow_run_id__"] = run_id
        tool_results: List[Dict[str, Any]] = list((resume_run or {}).get("tool_results_full") or [])
        observations: List[str] = list((resume_run or {}).get("observations") or [])
        execution_path: List[str] = list((resume_run or {}).get("execution_path") or [])
        ok = True
        replanned = bool((resume_run or {}).get("replanned", False))

        steps = workflow.steps or []
        if not steps:
            return SkillWorkflowResult(skill.name, ok=False, completed=False, error="workflow has no steps", workflow_run_id=run_id, status="failed")
        step_map = {s.id: s for s in steps}
        current_id = start_step_id or str((resume_run or {}).get("next_step") or (resume_run or {}).get("current_step") or workflow.start or steps[0].id)
        if confirmed and resume_run and resume_run.get("next_step"):
            current_id = str(resume_run.get("next_step"))
        step_attempts: Dict[str, int] = dict((resume_run or {}).get("step_attempts") or {})
        executed_count = 0
        max_steps = max(1, int(workflow.max_steps or len(steps) or 1))

        if workflow.persist_state and not resume_run:
            save_workflow_run(config, {
                "id": run_id,
                "skill": skill.name,
                "version": skill.version,
                "workflow_schema_version": workflow.schema_version,
                "status": "running",
                "user_text": user_text,
                "state": state,
                "execution_path": [],
                "tool_results": [],
                "tool_results_full": [],
                "observations": [],
                "created_at": _now(),
                "next_step": current_id,
            })

        while current_id and executed_count < max_steps:
            step = step_map.get(current_id)
            if not step:
                observations.append(f"工作流跳转目标不存在：{current_id}")
                ok = False
                break
            idx = steps.index(step)
            execution_path.append(step.id)
            state["__current_step__"] = step.id

            if not _condition_matches(step.when, user_text=user_text, state=state):
                current_id = step.next or (steps[idx + 1].id if idx + 1 < len(steps) else "")
                continue

            executed_count += 1
            if step.parallel and workflow.allow_parallel:
                result = self._execute_parallel_step(step, user_text=user_text, state=state, context=context, config=config)
            elif step.subworkflow and workflow.allow_subworkflow:
                result = self._execute_subworkflow_step(step, user_text=user_text, state=state, context=context, config=config)
            elif step.action == "noop" or (not step.tool and step.action not in {"replan", "final", "skill_python", "skill_script"}):
                result = {"ok": True, "tool": "noop", "summary": f"跳过步骤 {step.id}"}
            elif step.action == "replan":
                planner = DynamicPlanningEngine(llm_config=context.get("llm_config", {}), config=config)
                plan = planner.create_plan(user_text, observations=observations, tool_results=tool_results)
                state[step.save_as or step.id] = {"ok": True, "plan": plan.to_prompt(), "summary": "已生成重规划。"}
                replanned = True
                result = {"ok": True, "tool": "replan", "summary": "已生成重规划。", "content": {"plan": plan.to_prompt()}}
            elif step.action == "final":
                state[step.save_as or step.id] = {"ok": True, "summary": "workflow requested final"}
                result = {"ok": True, "tool": "final", "summary": "workflow requested final"}
            elif step.action in {"skill_python", "skill_script"}:
                args = _format_template(step.args or {}, user_text=user_text, state=state)
                log_event("agent", "skill_python_step_started", {"skill": skill.name, "run_id": run_id, "step": step.id, "args": {k: v for k, v in args.items() if k not in {"api_key", "password", "token"}}}, config)
                result = self._execute_skill_python_step(skill, step, args=args, context=context, config=config, run_id=run_id)
            else:
                args = _format_template(step.args or {}, user_text=user_text, state=state)
                log_event("agent", "skill_workflow_step_started", {"skill": skill.name, "run_id": run_id, "step": step.id, "tool": step.tool, "args": args}, config)
                attempts_allowed = max(1, int(step.retry or 0) + 1)
                last_result: Dict[str, Any] = {}
                for attempt in range(attempts_allowed):
                    last_result = self._execute_single_tool(tool=step.tool, args=args, context=context, config=config, step_id=step.id)
                    if last_result.get("ok") or attempt + 1 >= attempts_allowed:
                        break
                result = last_result

            result["tool"] = result.get("tool") or step.tool or step.action
            result["skill"] = skill.name
            result["workflow_step"] = step.id
            tool_results.append(result)
            state[step.save_as or step.merge_as or step.id] = result
            state["__last_ok__"] = bool(result.get("ok", True))

            obs = observe_tool_result(result.get("tool") or step.tool, result, user_text=user_text)
            observations.append(obs.to_prompt())
            next_id = self._next_step_id(step, result, steps, idx, state)

            if workflow.persist_state:
                save_workflow_run(config, {
                    "id": run_id,
                    "skill": skill.name,
                    "version": skill.version,
                    "workflow_schema_version": workflow.schema_version,
                    "status": "running",
                    "user_text": user_text,
                    "current_step": step.id,
                    "next_step": next_id,
                    "state": state,
                    "execution_path": execution_path,
                    "tool_results": [{"tool": r.get("tool"), "ok": r.get("ok"), "summary": r.get("summary"), "error": r.get("error"), "workflow_step": r.get("workflow_step")} for r in tool_results[-30:]],
                    "tool_results_full": tool_results[-30:],
                    "observations": observations[-30:],
                    "step_attempts": step_attempts,
                    "replanned": replanned,
                    "created_at": (resume_run or {}).get("created_at") or _now(),
                })

            if step.action == "final":
                break

            if result.get("requires_confirmation"):
                pending = result.get("pending_tool") or {"tool": step.tool, "args": step.args}
                if workflow.persist_state:
                    update_workflow_run(config, run_id, status="waiting_confirmation", current_step=step.id, next_step=next_id, pending_confirmation=pending, state=state, execution_path=execution_path)
                return SkillWorkflowResult(
                    skill_name=skill.name,
                    ok=False,
                    completed=False,
                    tool_results=tool_results,
                    observations=observations,
                    state=state,
                    error="workflow requires confirmation",
                    pending_confirmation=pending,
                    execution_path=execution_path,
                    replanned=replanned,
                    workflow_run_id=run_id,
                    status="waiting_confirmation",
                )

            if step.pause_on_completion:
                pending = {"type": "workflow_pause", "workflow_run_id": run_id, "skill": skill.name, "resume_after_step": step.id, "next_step": next_id, "message": f"Workflow {skill.name} 已在步骤 {step.id} 后暂停。确认后可继续。"}
                if workflow.persist_state:
                    update_workflow_run(config, run_id, status="waiting_confirmation", current_step=step.id, next_step=next_id, pending_confirmation=pending, state=state, execution_path=execution_path)
                return SkillWorkflowResult(
                    skill_name=skill.name,
                    ok=True,
                    completed=False,
                    tool_results=tool_results,
                    observations=observations,
                    state=state,
                    error="workflow paused for confirmation",
                    pending_confirmation=pending,
                    execution_path=execution_path,
                    replanned=replanned,
                    workflow_run_id=run_id,
                    status="waiting_confirmation",
                )

            if not result.get("ok"):
                ok = False
                if step.required and not step.continue_on_error and not step.on_failure:
                    break

            if next_id == step.id:
                step_attempts[step.id] = step_attempts.get(step.id, 0) + 1
                if step_attempts[step.id] > max(1, step.max_loops):
                    observations.append(f"步骤 {step.id} 达到循环上限，停止循环。")
                    next_id = steps[idx + 1].id if idx + 1 < len(steps) else ""
            current_id = next_id

        final_cfg = workflow.final or {}
        instruction = str(final_cfg.get("instruction") or "请根据 Skill Workflow 的工具结果，用自然语言直接回答用户。不要输出 JSON，不要暴露内部工具细节。")
        completed = bool(tool_results) and (ok or bool(final_cfg.get("allow_partial", True)))
        result_obj = SkillWorkflowResult(
            skill_name=skill.name,
            ok=ok,
            completed=completed,
            tool_results=tool_results,
            observations=observations,
            state=state,
            final_instruction=instruction,
            execution_path=execution_path,
            replanned=replanned,
            workflow_run_id=run_id,
            status="finished" if completed else "failed",
        )
        try:
            set_last_workflow(config, {
                "id": run_id,
                "skill": skill.name,
                "version": skill.version,
                "workflow_schema_version": workflow.schema_version,
                "ok": ok,
                "completed": completed,
                "status": result_obj.status,
                "execution_path": execution_path,
                "observations": observations[-10:],
                "state_keys": list(state.keys()),
                "tool_results": [{"tool": r.get("tool"), "ok": r.get("ok"), "summary": r.get("summary"), "error": r.get("error"), "workflow_step": r.get("workflow_step")} for r in tool_results[-10:]],
            })
        except Exception:
            pass
        if workflow.persist_state:
            try:
                update_workflow_run(config, run_id, status=result_obj.status, completed=completed, ok=ok, state=state, execution_path=execution_path, observations=observations[-30:], tool_results=[{"tool": r.get("tool"), "ok": r.get("ok"), "summary": r.get("summary"), "error": r.get("error"), "workflow_step": r.get("workflow_step")} for r in tool_results[-30:]], tool_results_full=tool_results[-30:])
            except Exception:
                pass
        return result_obj
