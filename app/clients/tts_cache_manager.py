from __future__ import annotations

import time
from pathlib import Path
from typing import Any, Dict, List

from app.config import resolve_path


def cache_dir(tts_config: Dict[str, Any]) -> Path:
    return resolve_path(tts_config.get("cache_dir", "data/cache/tts"))


def _media_exts() -> set[str]:
    return {".wav", ".raw", ".ogg", ".aac", ".mp3"}


def list_cache(tts_config: Dict[str, Any]) -> List[Dict[str, Any]]:
    root = cache_dir(tts_config)
    if not root.exists():
        return []
    items: List[Dict[str, Any]] = []
    for path in sorted(root.iterdir(), key=lambda p: p.stat().st_mtime if p.exists() else 0, reverse=True):
        if not path.is_file() or path.suffix.lower() not in _media_exts():
            continue
        stat = path.stat()
        items.append({
            "name": path.name,
            "path": str(path),
            "size_bytes": stat.st_size,
            "size_mb": round(stat.st_size / (1024 ** 2), 3),
            "modified_at": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(stat.st_mtime)),
            "age_days": round((time.time() - stat.st_mtime) / 86400, 2),
        })
    return items


def cache_stats(tts_config: Dict[str, Any]) -> Dict[str, Any]:
    items = list_cache(tts_config)
    total_bytes = sum(int(x.get("size_bytes", 0)) for x in items)
    return {
        "enabled": bool(tts_config.get("cache_enabled", True)),
        "dir": str(cache_dir(tts_config)),
        "files": len(items),
        "total_mb": round(total_bytes / (1024 ** 2), 3),
        "max_files": int(tts_config.get("cache_max_files", 500)),
        "max_mb": float(tts_config.get("cache_max_mb", 1024)),
        "ttl_days": int(tts_config.get("cache_ttl_days", 30)),
    }


def clear_cache(tts_config: Dict[str, Any]) -> Dict[str, Any]:
    root = cache_dir(tts_config)
    removed = 0
    freed = 0
    if root.exists():
        for item in list_cache(tts_config):
            path = Path(str(item.get("path")))
            try:
                size = path.stat().st_size
                path.unlink()
                removed += 1
                freed += size
            except Exception:
                continue
    return {"removed": removed, "freed_mb": round(freed / (1024 ** 2), 3), "dir": str(root)}


def prune_cache(tts_config: Dict[str, Any]) -> Dict[str, Any]:
    """按 ttl / 文件数 / 总体积清理缓存。"""
    root = cache_dir(tts_config)
    root.mkdir(parents=True, exist_ok=True)
    items = list_cache(tts_config)
    ttl_days = int(tts_config.get("cache_ttl_days", 30))
    max_files = int(tts_config.get("cache_max_files", 500))
    max_mb = float(tts_config.get("cache_max_mb", 1024))
    removed = 0
    freed = 0

    def remove_item(item: Dict[str, Any]) -> None:
        nonlocal removed, freed
        path = Path(str(item.get("path")))
        try:
            size = path.stat().st_size
            path.unlink()
            removed += 1
            freed += size
        except Exception:
            pass

    # 先删过期
    if ttl_days > 0:
        for item in list(items):
            if float(item.get("age_days", 0)) > ttl_days:
                remove_item(item)
    items = list_cache(tts_config)
    # 再按数量删旧文件
    if max_files > 0 and len(items) > max_files:
        for item in items[max_files:]:
            remove_item(item)
    items = list_cache(tts_config)
    # 最后按体积删旧文件
    total_mb = sum(float(x.get("size_mb", 0)) for x in items)
    if max_mb > 0 and total_mb > max_mb:
        for item in reversed(items):
            if total_mb <= max_mb:
                break
            remove_item(item)
            total_mb -= float(item.get("size_mb", 0))

    return {"removed": removed, "freed_mb": round(freed / (1024 ** 2), 3), "stats": cache_stats(tts_config)}
