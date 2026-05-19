from __future__ import annotations

from typing import Any, Dict

from app.agent.planner import plan_task
from app.subagents.base import BaseSubAgent, SubAgentResult


class PlanningAgent(BaseSubAgent):
    name = "planning_agent"
    description = "负责为复杂任务生成轻量执行计划。"

    def run(self, user_text: str, context: Dict[str, Any]) -> SubAgentResult:
        plan = plan_task(user_text, context["llm_config"], context["config"].get("agent", {}))
        return SubAgentResult(True, {"plan": plan.to_prompt(), "enabled": plan.enabled})
