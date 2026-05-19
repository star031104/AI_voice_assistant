from __future__ import annotations
from typing import Any, Dict
from app.memory.manager import retrieve_memories
from app.tools.core.schema import Tool

def memory_search_handler(args: Dict[str, Any], context: Dict[str, Any]) -> Dict[str, Any]:
    query = str(args.get("query") or context.get("user_text") or "")
    memories = retrieve_memories(context["config"], query)
    return {"ok": True, "tool": "memory_search", "query": query, "memories": memories, "summary": f"找到相关记忆：{len(memories)} 条"}

MEMORY_SEARCH_TOOL = Tool("memory_search", "按语义/关键词搜索长期记忆。默认遵守敏感信息脱敏策略。", {"type":"object","properties":{"query":{"type":"string"}},"required":["query"]}, memory_search_handler, group="memory")
