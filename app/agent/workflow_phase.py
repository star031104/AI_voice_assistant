from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List

from app.skills.selector import select_workflow_skills
from app.skills.executor import SkillWorkflowExecutor
from app.tools.core.registry import ToolRegistry
from app.utils.logging import log_event, log_exception


@dataclass
class WorkflowPhaseResult:
    selected: bool = False
    skill_name: str = ""
    score: int = 0
    ok: bool = False
    completed: bool = False
    tool_results: List[Dict[str, Any]] = field(default_factory=list)
    observations: List[str] = field(default_factory=list)
    pending_confirmation: Dict[str, Any] | None = None
    final_instruction: str = ""
    raw: Any = None


def run_workflow_phase(
    *,
    user_text: str,
    config: Dict[str, Any],
    registry: ToolRegistry,
    context: Dict[str, Any],
) -> WorkflowPhaseResult:
    workflow_cfg = (config.get("skills", {}) or {}).get("workflow_engine", {}) or {}
    if workflow_cfg.get("enabled", True) is False:
        return WorkflowPhaseResult(selected=False)
    try:
        selections = select_workflow_skills(user_text, config, limit=int(workflow_cfg.get("max_selected", 1) or 1))
    except Exception as exc:
        log_exception("agent", "skill_workflow_select_failed", exc, config=config, extra={"user_text": user_text})
        return WorkflowPhaseResult(selected=False)
    if not selections:
        return WorkflowPhaseResult(selected=False)
    selection = selections[0]
    executor = SkillWorkflowExecutor(registry)
    wf_result = executor.execute(selection.skill, user_text=user_text, context=context)
    log_event("agent", "skill_workflow_phase_finished", {
        "skill": selection.skill.name,
        "score": selection.score,
        "ok": wf_result.ok,
        "completed": wf_result.completed,
        "tool_count": len(wf_result.tool_results),
        "error": wf_result.error,
    }, config)
    return WorkflowPhaseResult(
        selected=True,
        skill_name=selection.skill.name,
        score=selection.score,
        ok=wf_result.ok,
        completed=wf_result.completed,
        tool_results=wf_result.tool_results,
        observations=wf_result.observations,
        pending_confirmation=wf_result.pending_confirmation,
        final_instruction=wf_result.final_instruction,
        raw=wf_result,
    )
