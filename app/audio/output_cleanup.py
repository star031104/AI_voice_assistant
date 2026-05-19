from __future__ import annotations

import time
from pathlib import Path
from typing import Any, Dict, Iterable

from app.config import get_data_dir, resolve_path
from app.utils.logging import log_event, log_exception


def _output_audio_cfg(config: Dict[str, Any]) -> Dict[str, Any]:
    tts = (config.get("tts", {}) or {}) if isinstance(config, dict) else {}
    cfg = dict(tts.get("output_audio") or {})
    cfg.setdefault("dir", "data/outputs/audio")
    cfg.setdefault("delete_after_play", True)
    cfg.setdefault("cleanup_on_interrupt", True)
    cfg.setdefault("keep_last_files", 20)
    cfg.setdefault("ttl_hours", 24)
    cfg.setdefault("max_mb", 200)
    return cfg


def output_audio_dir(config: Dict[str, Any]) -> Path:
    raw = _output_audio_cfg(config).get("dir") or "data/outputs/audio"
    p = Path(str(raw))
    if not p.is_absolute():
        # Prefer data_dir-relative when the configured path starts with data/.
        try:
            return resolve_path(p)
        except Exception:
            return get_data_dir(config) / "outputs" / "audio"
    return p


def safe_unlink_audio(path: str | Path, config: Dict[str, Any], *, reason: str = "cleanup") -> bool:
    try:
        p = Path(path)
        if not p.exists() or not p.is_file():
            return False
        # Only delete generated output audio files, never cache files.
        out_dir = output_audio_dir(config).resolve()
        rp = p.resolve()
        if out_dir not in [rp.parent, *rp.parents]:
            return False
        p.unlink(missing_ok=True)
        log_event("tts", "tts_output_audio_deleted", {"path": str(p), "reason": reason}, config)
        return True
    except Exception as exc:
        log_exception("tts", "tts_output_audio_delete_failed", exc, config=config, extra={"path": str(path), "reason": reason})
        return False


def cleanup_paths(paths: Iterable[str | Path], config: Dict[str, Any], *, reason: str = "cleanup") -> int:
    count = 0
    for item in list(paths or []):
        if safe_unlink_audio(item, config, reason=reason):
            count += 1
    return count


def cleanup_output_audio(config: Dict[str, Any], *, reason: str = "periodic") -> Dict[str, Any]:
    cfg = _output_audio_cfg(config)
    out_dir = output_audio_dir(config)
    out_dir.mkdir(parents=True, exist_ok=True)
    files = [p for p in out_dir.glob("*.wav") if p.is_file()]
    now = time.time()
    ttl_hours = float(cfg.get("ttl_hours", 24) or 24)
    keep_last = int(cfg.get("keep_last_files", 20) or 20)
    max_mb = float(cfg.get("max_mb", 200) or 200)
    deleted = 0

    # TTL cleanup.
    for p in list(files):
        try:
            if ttl_hours >= 0 and now - p.stat().st_mtime > ttl_hours * 3600:
                if safe_unlink_audio(p, config, reason=f"{reason}:ttl"):
                    deleted += 1
        except Exception:
            pass
    files = [p for p in out_dir.glob("*.wav") if p.is_file()]
    files.sort(key=lambda x: x.stat().st_mtime if x.exists() else 0, reverse=True)

    # Count cap.
    for p in files[keep_last:]:
        if safe_unlink_audio(p, config, reason=f"{reason}:keep_last"):
            deleted += 1

    files = [p for p in out_dir.glob("*.wav") if p.is_file()]
    files.sort(key=lambda x: x.stat().st_mtime if x.exists() else 0, reverse=True)
    total = sum((p.stat().st_size for p in files if p.exists()), 0)
    limit = int(max_mb * 1024 * 1024)
    # Size cap: delete oldest while over limit.
    for p in reversed(files):
        if total <= limit:
            break
        try:
            size = p.stat().st_size
        except Exception:
            size = 0
        if safe_unlink_audio(p, config, reason=f"{reason}:max_mb"):
            deleted += 1
            total -= size
    if deleted:
        log_event("tts", "tts_output_audio_cleanup", {"deleted": deleted, "reason": reason, "dir": str(out_dir)}, config)
    return {"deleted": deleted, "dir": str(out_dir), "remaining": len(list(out_dir.glob("*.wav")))}
