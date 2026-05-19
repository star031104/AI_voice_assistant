from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any, Dict

from app.config import get_data_dir, resolve_path


def _state_path(config: Dict[str, Any]) -> Path:
    data_dir = get_data_dir(config)
    return data_dir / "runtime_state" / "screen_state.json"


def load_screen_state(config: Dict[str, Any]) -> Dict[str, Any]:
    path = _state_path(config)
    if not path.exists():
        return {"watching": False, "updated_at": 0, "frames": []}
    try:
        return json.loads(path.read_text(encoding="utf-8")) or {"watching": False, "updated_at": 0, "frames": []}
    except Exception:
        return {"watching": False, "updated_at": 0, "frames": []}


def save_screen_state(config: Dict[str, Any], state: Dict[str, Any]) -> None:
    path = _state_path(config)
    path.parent.mkdir(parents=True, exist_ok=True)
    state = dict(state or {})
    state["updated_at"] = time.time()
    path.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")


def add_frame_state(config: Dict[str, Any], frame: Dict[str, Any]) -> Dict[str, Any]:
    state = load_screen_state(config)
    frames = list(state.get("frames") or [])
    frames.append(frame)
    keep = int((((config.get("screen", {}) or {}).get("watcher", {}) or {}).get("keep_last_frames", 3)) or 3)
    state["frames"] = frames[-max(1, keep):]
    state["last_frame"] = state["frames"][-1] if state["frames"] else {}
    save_screen_state(config, state)
    return state


def set_watching(config: Dict[str, Any], enabled: bool, meta: Dict[str, Any] | None = None) -> Dict[str, Any]:
    state = load_screen_state(config)
    state["watching"] = bool(enabled)
    if meta:
        state.update(meta)
    save_screen_state(config, state)
    return state
