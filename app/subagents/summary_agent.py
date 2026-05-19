from __future__ import annotations

from typing import Any, Dict

from app.clients.llm import chat_with_llm
from app.subagents.base import BaseSubAgent, SubAgentResult


class SummaryAgent(BaseSubAgent):
    name = "summary_agent"
    description = "负责压缩长工具结果或长上下文。"

    def run(self, text: str, context: Dict[str, Any], max_tokens: int = 400) -> SubAgentResult:
        if not text:
            return SubAgentResult(True, {"summary": ""})
        prompt = "请把下面内容压缩成适合 Agent 后续使用的中文要点，保留事实、结论和不确定性。"
        summary = chat_with_llm(
            messages=[{"role": "system", "content": prompt}, {"role": "user", "content": text}],
            llm_config=context["llm_config"],
            temperature=0.2,
            max_tokens=max_tokens,
        )
        return SubAgentResult(True, {"summary": summary.strip()})
