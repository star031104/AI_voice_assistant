from __future__ import annotations

import json
import time
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List

from app.config import get_data_dir


def _dir(config: Dict[str, Any]) -> Path:
    path = get_data_dir(config) / "pending_tts"
    path.mkdir(parents=True, exist_ok=True)
    return path


def create_pending_tts(config: Dict[str, Any], text: str, reason: str = "tts_failed", meta: Dict[str, Any] | None = None) -> Dict[str, Any]:
    item = {
        "id": f"tts_{int(time.time())}_{uuid.uuid4().hex[:8]}",
        "text": text,
        "reason": reason,
        "status": "pending",
        "meta": meta or {},
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
    }
    (_dir(config) / f"{item['id']}.json").write_text(json.dumps(item, ensure_ascii=False, indent=2), encoding="utf-8")
    return item


def list_pending_tts(config: Dict[str, Any]) -> List[Dict[str, Any]]:
    items: List[Dict[str, Any]] = []
    for file in sorted(_dir(config).glob("*.json"), reverse=True):
        try:
            items.append(json.loads(file.read_text(encoding="utf-8")))
        except Exception:
            continue
    return items


def mark_pending_tts(config: Dict[str, Any], item_id: str, status: str) -> bool:
    path = _dir(config) / f"{item_id}.json"
    if not path.exists():
        return False
    data = json.loads(path.read_text(encoding="utf-8"))
    data["status"] = status
    data["updated_at"] = datetime.now().astimezone().isoformat(timespec="seconds")
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return True
