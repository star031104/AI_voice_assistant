from __future__ import annotations

# Compatibility wrapper: the actual round orchestration lives in round_runner.
from app.agent.final_phase import AgentResult
from app.agent.round_runner import run_agent

__all__ = ["AgentResult", "run_agent"]
