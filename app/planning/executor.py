from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from typing import Any, Dict, List

from app.planning.engine import DynamicPlanStep, PlanExecutionState
from app.tools.core.registry import ToolRegistry
from app.utils.logging import log_event, log_exception


@dataclass
class PlanStepExecutionResult:
    executed: List[Dict[str, Any]] = field(default_factory=list)
    skipped: List[Dict[str, Any]] = field(default_factory=list)
    blocked: List[Dict[str, Any]] = field(default_factory=list)

    @property
    def has_work(self) -> bool:
        return bool(self.executed or self.skipped or self.blocked)

    def to_prompt(self) -> str:
        return json.dumps(
            {
                "executed": self.executed,
                "skipped": self.skipped,
                "blocked": self.blocked,
            },
            ensure_ascii=False,
            indent=2,
        )


def _default_args_for_step(step: DynamicPlanStep, *, user_text: str, context: Dict[str, Any]) -> Dict[str, Any]:
    """Build safe default tool args from a PlanStep.

    A plan step is allowed to carry explicit input_data; otherwise this helper
    maps common tools to predictable arguments. The planner remains responsible
    for deciding *what* should happen, while this executor decides the minimal
    args needed to call the selected tool.
    """
    data = dict(step.input_data or {})
    if data.get("args") and isinstance(data.get("args"), dict):
        return dict(data["args"])

    tool = str(step.tool or "")
    strategy = str((context.get("plan") or {}).get("strategy") if isinstance(context.get("plan"), dict) else "")
    if tool == "search":
        mode = "deep" if strategy == "deep_research" or step.action in {"deep_research", "cross_check"} else "auto"
        return {
            "query": data.get("query") or user_text,
            "mode": data.get("mode") or mode,
            "category": data.get("category") or step.action or "规划步骤",
        }
    if tool == "session_search":
        return {"query": data.get("query") or user_text}
    if tool == "workspace_read":
        file_name = data.get("file")
        if not file_name:
            text = f"{user_text} {step.goal} {step.action}".lower()
            if any(k in text for k in ["任务", "博客", "文档", "产物"]):
                file_name = "TASKS.md"
            elif any(k in text for k in ["知识", "经验", "报错", "修复"]):
                file_name = "KNOWLEDGE.md"
            elif any(k in text for k in ["用户", "偏好", "我的"]):
                file_name = "USER.md"
            else:
                file_name = "PROJECT.md"
        return {"file": file_name, "max_chars": data.get("max_chars", 3000)}
    if tool == "task_plan":
        return {"task": data.get("task") or user_text, "persist": bool(data.get("persist", True))}
    if tool == "task_continue":
        return {"task_id": data.get("task_id", ""), "note": data.get("note") or f"继续计划步骤：{step.goal}"}
    if tool == "healthcheck":
        return {}
    if tool == "system_info":
        return {}
    if tool == "geolocation":
        return {}
    if tool == "current_time":
        return {}
    return data


class PlanStepExecutor:
    """Execute ready DynamicPlanStep objects.

    This is intentionally conservative: it executes only ready steps that name a
    concrete tool and respects the same ToolRuntime permissions, confirmation,
    timeout, retry and logging rules as normal Agent tool calls.
    """

    def __init__(self, registry: ToolRegistry) -> None:
        self.registry = registry

    def execute_ready_steps(
        self,
        *,
        plan_state: PlanExecutionState,
        user_text: str,
        context: Dict[str, Any],
        config: Dict[str, Any],
        max_steps: int = 2,
    ) -> PlanStepExecutionResult:
        result = PlanStepExecutionResult()
        ready = plan_state.next_ready_steps()
        count = 0
        for step in ready:
            if count >= max_steps:
                break
            if not step.tool:
                step.mark_skipped("该计划步骤没有绑定可执行工具，交给最终回答阶段处理。")
                result.skipped.append({"step": step.step, "goal": step.goal, "reason": step.failure_reason})
                continue
            args = _default_args_for_step(step, user_text=user_text, context={**context, "plan": plan_state.plan.to_dict()})
            plan_state.mark_tool_started(step.tool, args)
            log_event("agent", "plan_step_started", {"step": step.step, "tool": step.tool, "args": args, "goal": step.goal}, config)
            start = time.perf_counter()
            try:
                tool_result = self.registry.run(step.tool, args, context)
            except Exception as exc:
                log_exception("agent", "plan_step_exception", exc, config=config, extra={"step": step.step, "tool": step.tool})
                tool_result = {"ok": False, "tool": step.tool, "error": str(exc), "summary": f"计划步骤 {step.step} 执行失败"}
            tool_result.setdefault("tool", step.tool)
            tool_result["plan_step"] = step.step
            tool_result["plan_goal"] = step.goal
            tool_result["plan_elapsed_ms"] = round((time.perf_counter() - start) * 1000, 2)
            plan_state.mark_tool_result(step.tool, tool_result)
            if tool_result.get("requires_confirmation"):
                # The caller should return the pending confirmation to the user.
                result.blocked.append({"step": step.step, "tool": step.tool, "pending": tool_result.get("pending_tool"), "message": tool_result.get("message")})
                result.executed.append(tool_result)
                break
            result.executed.append(tool_result)
            count += 1
        plan_state.skip_blocked_steps()
        return result
