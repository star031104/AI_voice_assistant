import hashlib
import json
import os
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, Optional

from app.config import resolve_path


def now() -> datetime:
    return datetime.now()


def cache_dir(cache_config: Dict[str, Any]) -> Path:
    path = resolve_path(cache_config.get("dir", "data/cache/pages"))
    path.mkdir(parents=True, exist_ok=True)
    return path


def url_to_cache_path(url: str, cache_config: Dict[str, Any]) -> Path:
    key = hashlib.md5(url.encode("utf-8")).hexdigest()
    return cache_dir(cache_config) / f"{key}.json"


def is_expired(fetched_at: str, ttl_hours: int) -> bool:
    try:
        t = datetime.strptime(fetched_at, "%Y-%m-%d %H:%M:%S")
        return now() - t > timedelta(hours=ttl_hours)
    except Exception:
        return True


def get_page_cache(url: str, cache_config: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    path = url_to_cache_path(url, cache_config)
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if is_expired(data.get("fetched_at", ""), int(cache_config.get("ttl_hours", 24))):
            return None
        return data
    except Exception:
        return None


def cleanup_cache(cache_config: Dict[str, Any]) -> None:
    directory = cache_dir(cache_config)
    files = []
    for name in os.listdir(directory):
        if not name.endswith(".json"):
            continue
        path = directory / name
        try:
            files.append((path.stat().st_mtime, path))
        except Exception:
            pass
    max_files = int(cache_config.get("max_cache_files", 300))
    if len(files) <= max_files:
        return
    files.sort(key=lambda x: x[0])
    for _, path in files[:len(files) - max_files]:
        try:
            path.unlink()
        except Exception:
            pass


def set_page_cache(url: str, page: Dict[str, Any], cache_config: Dict[str, Any]) -> None:
    data = {
        "url": url,
        "domain": page.get("domain", ""),
        "title": page.get("title", ""),
        "text": page.get("text", ""),
        "fetch_mode": page.get("fetch_mode", "http"),
        "content_type": page.get("content_type", ""),
        "fetched_at": now().strftime("%Y-%m-%d %H:%M:%S"),
    }
    path = url_to_cache_path(url, cache_config)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    cleanup_cache(cache_config)
