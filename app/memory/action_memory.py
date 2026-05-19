from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List

from app.config import get_data_dir


def _path(config: Dict[str, Any]) -> Path:
    path = Path((config.get("memory", {}) or {}).get("action_memory_path", "data/action_memory.json"))
    if not path.is_absolute():
        path = Path(config.get("paths", {}).get("data_dir", "data")).parent / path if str(path).startswith("data/") else get_data_dir(config) / path
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def load_action_memories(config: Dict[str, Any]) -> List[Dict[str, Any]]:
    p = _path(config)
    if not p.exists():
        return []
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except Exception:
        return []


def save_action_memories(config: Dict[str, Any], items: List[Dict[str, Any]]) -> None:
    p = _path(config)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(items[-500:], ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(p)


def record_action_memory(config: Dict[str, Any], *, user_text: str, tool_results: List[Dict[str, Any]], success: bool, answer: str = "") -> Dict[str, Any]:
    tools = [str(r.get("tool") or "") for r in tool_results if r.get("tool")]
    if not tools:
        return {"saved": False, "reason": "no_tools"}
    items = load_action_memories(config)
    item = {
        "id": f"am_{datetime.now().strftime('%Y%m%d%H%M%S%f')}",
        "goal": user_text,
        "tools": tools,
        "success": bool(success),
        "answer_preview": answer[:300],
        "created_at": datetime.now().isoformat(timespec="seconds"),
    }
    items.append(item)
    save_action_memories(config, items)
    return {"saved": True, "item": item}


def retrieve_action_memory(config: Dict[str, Any], user_text: str, limit: int = 3) -> List[Dict[str, Any]]:
    text = str(user_text or "").lower()
    tokens = {x for x in text.replace("，", " ").replace("。", " ").split() if len(x) >= 2}
    scored = []
    for item in load_action_memories(config):
        goal = str(item.get("goal") or "").lower()
        score = sum(1 for t in tokens if t in goal)
        if any(k in goal for k in ["天气", "位置", "部署", "项目", "博客", "论文", "代码"]):
            for k in ["天气", "位置", "部署", "项目", "博客", "论文", "代码"]:
                if k in text and k in goal:
                    score += 2
        if item.get("success"):
            score += 1
        else:
            score -= 1
        if score > 0:
            scored.append((score, item))
    scored.sort(key=lambda x: x[0], reverse=True)
    return [i for _, i in scored[:limit]]


def action_memory_prompt(config: Dict[str, Any], user_text: str) -> str:
    items = retrieve_action_memory(config, user_text)
    if not items:
        return ""
    simplified = [{"goal": i.get("goal"), "tools": i.get("tools"), "success": i.get("success")} for i in items]
    return "# Action Memory\n过去类似任务的工具路径，可用于优先选择工具或避免失败路径：\n" + json.dumps(simplified, ensure_ascii=False, indent=2)
