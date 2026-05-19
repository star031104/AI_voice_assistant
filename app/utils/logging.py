from __future__ import annotations

import json
import time
import traceback
from datetime import datetime
from pathlib import Path
from typing import Any, Dict

from app.config import resolve_path


LOG_FILES = {
    "agent": "agent.log",
    "tool": "tool_calls.log",
    "rag": "rag.log",
    "memory": "memory.log",
    "tts": "tts.log",
    "performance": "performance.log",
    "desktop_events": "desktop_events.log",
    "screen": "screen.log",
    "browser": "browser.log",
    "skills": "skills.log",
}


def _log_dir(config: Dict[str, Any] | None = None, debug: bool = True) -> Path:
    logging_config = (config or {}).get("logging", {}) if isinstance(config, dict) else {}
    base = resolve_path(logging_config.get("dir", "logs"))
    if logging_config.get("split_debug", True):
        p = base / ("debug" if debug else "user")
    else:
        p = base
    p.mkdir(parents=True, exist_ok=True)
    return p


def is_enabled(config: Dict[str, Any] | None = None) -> bool:
    if not isinstance(config, dict):
        return True
    return bool(config.get("logging", {}).get("enabled", True))


def log_event(channel: str, event: str, data: Dict[str, Any] | None = None, config: Dict[str, Any] | None = None) -> None:
    """Append a structured JSONL log record.

    日志永远不应该影响主流程，所以内部吞掉所有异常。
    """
    if not is_enabled(config):
        return
    try:
        file_name = LOG_FILES.get(channel, f"{channel}.log")
        record = {
            "ts": datetime.now().isoformat(timespec="seconds"),
            "epoch": round(time.time(), 3),
            "event": event,
            "data": data or {},
        }
        line = json.dumps(record, ensure_ascii=False)
        path = _log_dir(config, debug=True) / file_name
        with path.open("a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        return


def log_exception(channel: str, event: str, exc: BaseException, config: Dict[str, Any] | None = None, extra: Dict[str, Any] | None = None) -> None:
    payload = dict(extra or {})
    payload.update({
        "error": str(exc),
        "traceback": traceback.format_exc(limit=5),
    })
    log_event(channel, event, payload, config=config)



def user_notice(message: str, config: Dict[str, Any] | None = None, channel: str = "agent") -> None:
    """面向用户的简洁日志：写入 logs/user，同时可用于控制台简洁提示。"""
    if not is_enabled(config):
        return
    try:
        record = {
            "ts": datetime.now().isoformat(timespec="seconds"),
            "message": message,
            "channel": channel,
        }
        path = _log_dir(config, debug=False) / "user.log"
        with path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
    except Exception:
        return
