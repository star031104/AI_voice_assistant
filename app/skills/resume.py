from __future__ import annotations

from typing import Any, Dict

from app.skills.loader import load_workflow_skills
from app.skills.executor import SkillWorkflowExecutor
from app.skills.state import load_workflow_run, mark_workflow_run_status
from app.tools.core.registry import ToolRegistry


def resume_workflow_run(config: Dict[str, Any], registry: ToolRegistry, run_id: str, *, confirmed: bool = True, extra_context: Dict[str, Any] | None = None):
    """Resume a persisted workflow run from its stored next_step/current_step.

    This is intentionally explicit: users resume a specific run id from WebUI or
    a future slash command. It reuses the original user_text, saved state and
    next_step. Tool calls still go through ToolRegistry permissions.
    """
    run = load_workflow_run(config, run_id)
    if not run:
        return {"ok": False, "error": f"Workflow run not found: {run_id}", "summary": "未找到可恢复的 workflow。"}
    skill_name = str(run.get("skill") or "")
    skills = load_workflow_skills(config)
    skill = skills.get(skill_name)
    if not skill:
        return {"ok": False, "error": f"Skill not found: {skill_name}", "summary": f"未找到 Skill：{skill_name}"}
    context = {
        "config": config,
        "llm_config": config.get("llm", {}),
        "rag_config": config.get("rag", {}),
        "role_config": config.get("role", {}),
        "user_text": run.get("user_text") or "继续 workflow",
        "topic": "workflow_resume",
        "related_memories": [],
        "tool_results": [],
        "_confirmed_tool": bool(confirmed),
    }
    if extra_context:
        context.update(extra_context)
    result = SkillWorkflowExecutor(registry).execute(
        skill,
        user_text=str(run.get("user_text") or "继续 workflow"),
        context=context,
        resume_run=run,
        confirmed=confirmed,
    )
    if result.status == "finished":
        mark_workflow_run_status(config, run_id, "finished", resumed=True)
    return {"ok": result.ok, "completed": result.completed, "status": result.status, "result": result.to_prompt(), "workflow_run_id": result.workflow_run_id, "summary": f"Workflow {run_id} 恢复执行完成，状态：{result.status}"}
