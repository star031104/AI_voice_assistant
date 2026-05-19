from __future__ import annotations

import json
from typing import Any, Dict, List

from app.config import load_config
from app.memory.manager import delete_memories, list_memories, load_memories, save_memories, update_memory
from app.webui.services.core_service import to_json


def _filter_memories(memories: List[Dict[str, Any]], search: str = "", category: str = "全部", sensitive_only: bool = False) -> List[Dict[str, Any]]:
    q = str(search or "").strip().lower()
    items: List[Dict[str, Any]] = []
    for m in memories:
        if category and category != "全部" and str(m.get("category") or "general") != category:
            continue
        if sensitive_only and not bool(m.get("sensitive")):
            continue
        blob = json.dumps(m, ensure_ascii=False).lower()
        if q and q not in blob:
            continue
        items.append(m)
    return items


def memory_text(search: str = "", category: str = "全部", sensitive_only: bool = False, reveal_sensitive: bool = False) -> str:
    config = load_config()
    memories = list_memories(config, reveal_sensitive=bool(reveal_sensitive))
    return to_json(_filter_memories(memories, search=search, category=category, sensitive_only=sensitive_only))


def memory_categories() -> List[str]:
    config = load_config()
    cats = sorted({str(m.get("category") or "general") for m in load_memories(config)})
    return ["全部"] + cats


def delete_memory_ui(query: str, memory_id: str, search: str, category: str, sensitive_only: bool, reveal_sensitive: bool):
    config = load_config()
    result = delete_memories(config, query=query, memory_id=memory_id)
    return to_json(result), memory_text(search, category, sensitive_only, reveal_sensitive)


def edit_memory_ui(memory_id: str, new_content: str, search: str, category: str, sensitive_only: bool, reveal_sensitive: bool):
    config = load_config()
    result = update_memory(config, memory_id=memory_id, new_content=new_content)
    return to_json(result), memory_text(search, category, sensitive_only, reveal_sensitive)


def clear_memory_ui():
    config = load_config()
    save_memories(config, [])
    return "已清空全部长期记忆。", memory_text("", "全部", False, False)


def export_memory_ui(reveal_sensitive: bool):
    return memory_text("", "全部", False, reveal_sensitive)
