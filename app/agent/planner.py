from __future__ import annotations

from typing import Any, Dict

from app.planning.engine import DynamicPlan as Plan, DynamicPlanStep as PlanStep, DynamicPlanningEngine, looks_complex_task


def make_simple_plan(user_text: str) -> Plan:
    return DynamicPlanningEngine(config={}).create_plan(user_text)


def plan_task(user_text: str, llm_config: Dict[str, Any], agent_config: Dict[str, Any]) -> Plan:
    config = {"agent": {"planning": agent_config.get("planning", {}) or {}}}
    return DynamicPlanningEngine(llm_config=llm_config, config=config).create_plan(user_text)
