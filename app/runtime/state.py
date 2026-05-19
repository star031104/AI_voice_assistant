from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any, Dict

from app.config import get_data_dir


def _state_path(config: Dict[str, Any]) -> Path:
    runtime_cfg = config.get("runtime_state", {}) or {}
    path = runtime_cfg.get("file")
    if path:
        p = Path(path)
        return p if p.is_absolute() else Path.cwd() / p
    return get_data_dir(config) / "runtime_state.json"


def load_runtime_state(config: Dict[str, Any]) -> Dict[str, Any]:
    path = _state_path(config)
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def save_runtime_state(config: Dict[str, Any], state: Dict[str, Any]) -> None:
    path = _state_path(config)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def update_runtime_state(config: Dict[str, Any], **updates: Any) -> Dict[str, Any]:
    state = load_runtime_state(config)
    state.update(updates)
    state["updated_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
    save_runtime_state(config, state)
    return state


def set_location(config: Dict[str, Any], location: Dict[str, Any]) -> Dict[str, Any]:
    content = dict(location or {})
    content.setdefault("updated_at", time.strftime("%Y-%m-%d %H:%M:%S"))
    content.setdefault("updated_ts", time.time())
    state = load_runtime_state(config)
    state["location"] = content
    state["updated_at"] = content["updated_at"]
    save_runtime_state(config, state)
    return content


def get_location(config: Dict[str, Any]) -> Dict[str, Any]:
    state = load_runtime_state(config)
    loc = state.get("location") or {}
    return loc if isinstance(loc, dict) else {}


def set_weather(config: Dict[str, Any], weather: Dict[str, Any]) -> Dict[str, Any]:
    content = dict(weather or {})
    content["updated_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
    state = load_runtime_state(config)
    state["weather"] = content
    state["updated_at"] = content["updated_at"]
    save_runtime_state(config, state)
    return content


def set_last_tool_results(config: Dict[str, Any], tool_results: list[dict[str, Any]]) -> None:
    compact = []
    for item in (tool_results or [])[-8:]:
        compact.append({
            "tool": item.get("tool"),
            "ok": item.get("ok"),
            "summary": item.get("summary"),
            "error": item.get("error"),
            "evidence_count": item.get("evidence_count"),
            "evidence_judge": item.get("evidence_judge"),
            "grounded_answer": item.get("grounded_answer"),
            "content": item.get("content"),
        })
    update_runtime_state(config, last_tool_results=compact)


def set_last_performance(config: Dict[str, Any], metrics: Dict[str, Any]) -> None:
    update_runtime_state(config, last_performance=metrics)


def set_last_workflow(config: Dict[str, Any], workflow: Dict[str, Any]) -> None:
    update_runtime_state(config, last_workflow=workflow)


def set_last_plan(config: Dict[str, Any], plan: Dict[str, Any]) -> None:
    update_runtime_state(config, last_plan=plan)
