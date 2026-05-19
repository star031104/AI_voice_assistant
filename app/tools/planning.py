from __future__ import annotations

from typing import Any, Dict

from app.subagents.planning_agent import PlanningAgent
from app.tools.core.registry import Tool


def planning_handler(args: Dict[str, Any], context: Dict[str, Any]) -> Dict[str, Any]:
    user_text = str(args.get("task") or context.get("user_text") or "")
    return PlanningAgent().run(user_text=user_text, context=context).to_dict()


PLANNING_TOOL = Tool(
    name="planning",
    description="为复杂任务生成轻量执行计划。普通聊天不需要使用，复杂分析、重构、部署、写作任务可以使用。",
    parameters={
        "type": "object",
        "properties": {"task": {"type": "string", "description": "需要规划的用户任务"}},
        "required": ["task"],
    },
    handler=planning_handler,
)
