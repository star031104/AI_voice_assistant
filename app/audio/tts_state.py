from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any, Dict

from app.config import resolve_path


def _state_path(config: Dict[str, Any] | None = None) -> Path:
    rel = (((config or {}).get("voice_input", {}) or {}).get("tts_state_file") or "data/runtime_state/tts_state.json")
    return resolve_path(str(rel))


def set_tts_state(config: Dict[str, Any] | None, state: str, *, reason: str = "") -> None:
    path = _state_path(config)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {"state": str(state or "idle"), "reason": str(reason or ""), "ts": time.time()}
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


def read_tts_state(config_or_path: Dict[str, Any] | str | Path | None = None) -> Dict[str, Any]:
    if isinstance(config_or_path, (str, Path)):
        path = Path(config_or_path)
    else:
        path = _state_path(config_or_path)
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {"state": "idle", "reason": "missing", "ts": 0.0}


def is_tts_recently_speaking(config_or_path: Dict[str, Any] | str | Path | None = None, *, recent_seconds: float = 1.0) -> bool:
    data = read_tts_state(config_or_path)
    state = str(data.get("state") or "idle")
    ts = float(data.get("ts") or 0.0)
    if state == "speaking":
        return True
    return state in {"stopping", "idle"} and ts > 0 and (time.time() - ts) <= float(recent_seconds)
