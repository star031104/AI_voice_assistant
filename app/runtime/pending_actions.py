
from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional

from app.config import get_data_dir, resolve_path


def _now() -> datetime:
    return datetime.now()


def _dt_text(dt: datetime) -> str:
    return dt.strftime('%Y-%m-%d %H:%M:%S')


def _parse_dt(text: str) -> datetime:
    return datetime.strptime(text, '%Y-%m-%d %H:%M:%S')


def pending_dir(config: Dict[str, Any]) -> Path:
    raw = config.get('pending_actions', {}).get('dir', '')
    path = resolve_path(raw) if raw else get_data_dir(config) / 'pending_actions'
    path.mkdir(parents=True, exist_ok=True)
    return path


def create_pending_action(config: Dict[str, Any], tool: str, args: Dict[str, Any], risk_level: str = 'medium', message: str = '') -> Dict[str, Any]:
    cfg = config.get('pending_actions', {}) or {}
    ttl_minutes = int(cfg.get('ttl_minutes', 30))
    item = {
        'id': 'pending_' + uuid.uuid4().hex[:10],
        'tool': tool,
        'args': args or {},
        'risk_level': risk_level,
        'message': message or f'我准备调用 {tool}，是否确认？',
        'status': 'pending',
        'created_at': _dt_text(_now()),
        'expires_at': _dt_text(_now() + timedelta(minutes=ttl_minutes)),
    }
    path = pending_dir(config) / f"{item['id']}.json"
    path.write_text(json.dumps(item, ensure_ascii=False, indent=2), encoding='utf-8')
    return item


def list_pending_actions(config: Dict[str, Any], include_expired: bool = False) -> List[Dict[str, Any]]:
    result: List[Dict[str, Any]] = []
    now = _now()
    for path in sorted(pending_dir(config).glob('pending_*.json')):
        try:
            item = json.loads(path.read_text(encoding='utf-8'))
            if item.get('status') != 'pending':
                continue
            expired = False
            try:
                expired = _parse_dt(item.get('expires_at', '1970-01-01 00:00:00')) < now
            except Exception:
                expired = False
            if expired and not include_expired:
                item['status'] = 'expired'
                path.write_text(json.dumps(item, ensure_ascii=False, indent=2), encoding='utf-8')
                continue
            result.append(item)
        except Exception:
            continue
    return result


def get_latest_pending_action(config: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    items = list_pending_actions(config)
    if not items:
        return None
    return sorted(items, key=lambda x: x.get('created_at', ''))[-1]


def mark_pending_action(config: Dict[str, Any], pending_id: str, status: str) -> None:
    path = pending_dir(config) / f'{pending_id}.json'
    if not path.exists():
        return
    try:
        item = json.loads(path.read_text(encoding='utf-8'))
        item['status'] = status
        item['updated_at'] = _dt_text(_now())
        path.write_text(json.dumps(item, ensure_ascii=False, indent=2), encoding='utf-8')
    except Exception:
        pass
