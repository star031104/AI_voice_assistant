from __future__ import annotations

import hashlib
import json
from datetime import datetime, timedelta
from pathlib import Path
import re
from typing import Any, Dict, Optional

from app.config import resolve_path


def _now() -> datetime:
    return datetime.now()


def _norm_question(question: str) -> str:
    q = re.sub(r"\s+", " ", str(question or "").strip().lower())
    return q[:500]


def _cache_dir(config: Dict[str, Any]) -> Path:
    path = resolve_path(config.get("dir", "data/cache/answers"))
    path.mkdir(parents=True, exist_ok=True)
    return path


def _ttl_hours(question: str, config: Dict[str, Any]) -> float:
    q = str(question or "")
    # Dynamic TTL by generic volatility signals. Do not key off one domain.
    if re.search(r"(今天|现在|最新|目前|当前|近期|实时|价格|新闻|结果|状态|release|版本|current|latest|today|now|price|status)", q, re.I):
        return float(config.get("fresh_ttl_minutes", 10)) / 60.0
    if re.search(r"(安装|部署|配置|文档|api|github|源码|教程|报错|docs?|guide|install|deploy)", q, re.I):
        return float(config.get("technical_ttl_hours", 6))
    return float(config.get("default_ttl_hours", 3))


def _cache_version(config: Dict[str, Any]) -> str:
    return str(config.get("version") or "search-cache-v4")


def _path(question: str, mode: str, config: Dict[str, Any]) -> Path:
    raw = f"{_cache_version(config)}|{mode}|{_norm_question(question)}".encode("utf-8")
    return _cache_dir(config) / f"{hashlib.sha1(raw).hexdigest()}.json"


def get_answer_cache(question: str, mode: str, cache_config: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    if not bool(cache_config.get("enabled", True)):
        return None
    p = _path(question, mode, cache_config)
    if not p.exists():
        return None
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        if str(data.get("cache_version") or "") != _cache_version(cache_config):
            return None
        created = datetime.strptime(data.get("created_at", ""), "%Y-%m-%d %H:%M:%S")
        if _now() - created > timedelta(hours=_ttl_hours(question, cache_config)):
            return None
        return data.get("payload") if isinstance(data.get("payload"), dict) else None
    except Exception:
        return None


def set_answer_cache(question: str, mode: str, payload: Dict[str, Any], cache_config: Dict[str, Any]) -> None:
    if not bool(cache_config.get("enabled", True)):
        return
    # Cache only useful answers with enough evidence; weak/failed answers must be
    # short-lived or not cached, otherwise one bad retrieval poisons later runs.
    judge = payload.get("evidence_judge") or {}
    min_conf = float(cache_config.get("min_confidence_to_cache", 0.55) or 0.55)
    if not payload.get("grounded_answer"):
        return
    if judge and (not judge.get("enough", False)) and float(judge.get("confidence", 0.0) or 0.0) < min_conf:
        return
    p = _path(question, mode, cache_config)
    data = {"cache_version": _cache_version(cache_config), "created_at": _now().strftime("%Y-%m-%d %H:%M:%S"), "question": question, "mode": mode, "payload": payload}
    p.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    _cleanup(cache_config)


def _cleanup(config: Dict[str, Any]) -> None:
    files = sorted(_cache_dir(config).glob("*.json"), key=lambda x: x.stat().st_mtime)
    max_files = int(config.get("max_cache_files", 256) or 256)
    for p in files[: max(0, len(files) - max_files)]:
        try:
            p.unlink()
        except Exception:
            pass
