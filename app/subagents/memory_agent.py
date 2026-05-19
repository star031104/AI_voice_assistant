from __future__ import annotations

from typing import Any, Dict

from app.memory.manager import retrieve_memories
from app.subagents.base import BaseSubAgent, SubAgentResult


class MemoryAgent(BaseSubAgent):
    name = "memory_agent"
    description = "负责召回长期用户记忆。"

    def run(self, query: str, context: Dict[str, Any]) -> SubAgentResult:
        query = str(query or context.get("user_text") or "").strip()
        memories = retrieve_memories(context["config"], query)
        return SubAgentResult(True, {"query": query, "memories": memories})
