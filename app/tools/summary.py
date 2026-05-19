from __future__ import annotations

from typing import Any, Dict

from app.subagents.summary_agent import SummaryAgent
from app.tools.core.registry import Tool


def summary_handler(args: Dict[str, Any], context: Dict[str, Any]) -> Dict[str, Any]:
    text = str(args.get("text") or "")
    max_tokens = int(args.get("max_tokens") or 400)
    return SummaryAgent().run(text=text, context=context, max_tokens=max_tokens).to_dict()


SUMMARY_TOOL = Tool(
    name="summarize",
    description="压缩长文本、长工具结果或复杂上下文，生成适合后续推理的摘要。",
    parameters={
        "type": "object",
        "properties": {
            "text": {"type": "string", "description": "需要总结的文本"},
            "max_tokens": {"type": "integer", "description": "摘要最大 token 数"},
        },
        "required": ["text"],
    },
    handler=summary_handler,
)
