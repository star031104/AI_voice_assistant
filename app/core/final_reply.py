from __future__ import annotations

import json
import re
from typing import Any

from app.agent.actions import parse_agent_action


def looks_like_internal_json(text: str) -> bool:
    raw = str(text or "").strip()
    if not raw:
        return False
    if raw.startswith("{") and raw.endswith("}"):
        try:
            data: Any = json.loads(raw)
            return isinstance(data, dict) and any(k in data for k in ["action", "tool", "args", "memory_should_update"])
        except Exception:
            return '"action"' in raw or "'action'" in raw
    return bool(re.search(r'"action"\s*:', raw) and re.search(r'"(tool|args|answer)"\s*:', raw))


def safe_final_reply(reply: str, fallback: str = "好的，我已经处理好了。") -> str:
    """最终回复保险：内部 action / 工具 JSON 永远不能展示或朗读。"""
    text = str(reply or "").strip()
    if not text:
        return fallback
    if looks_like_internal_json(text):
        action = parse_agent_action(text)
        if action.action == "final" and action.answer and not looks_like_internal_json(action.answer):
            return action.answer.strip()
        return fallback
    # 去掉极端情况下包裹在代码块里的 JSON action
    if text.startswith("```") and '"action"' in text:
        return fallback
    return text
