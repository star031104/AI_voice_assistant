from __future__ import annotations
from typing import Any, Dict
from app.memory.manager import load_memories, list_memories
from app.tools.core.schema import Tool

def memory_get_handler(args: Dict[str, Any], context: Dict[str, Any]) -> Dict[str, Any]:
    memory_id = str(args.get("id") or "")
    reveal = bool(args.get("reveal_sensitive", False))
    memories = list_memories(context["config"], reveal_sensitive=reveal)
    for m in memories:
        if str(m.get("id")) == memory_id:
            return {"ok": True, "tool": "memory_get", "memory": m, "summary": "已获取记忆。"}
    return {"ok": False, "tool": "memory_get", "error": f"未找到记忆 ID：{memory_id}"}

MEMORY_GET_TOOL = Tool("memory_get", "按 ID 获取一条长期记忆。敏感内容默认脱敏；只有用户明确询问本人信息时才传 reveal_sensitive=true。", {"type":"object","properties":{"id":{"type":"string"},"reveal_sensitive":{"type":"boolean"}},"required":["id"]}, memory_get_handler, group="memory")
