from __future__ import annotations

import hashlib
import shutil
from pathlib import Path
from typing import Any, Dict

from app.config import resolve_path


def _cache_dir(tts_config: Dict[str, Any]) -> Path:
    return resolve_path(tts_config.get("cache_dir", "data/cache/tts"))


def cache_key(text: str, tts_config: Dict[str, Any]) -> str:
    material = "|".join([
        str(text or ""),
        str(tts_config.get("ref_audio_path", "")),
        str(tts_config.get("prompt_text", "")),
        str(tts_config.get("prompt_lang", "")),
        str(tts_config.get("text_lang", "")),
        str(tts_config.get("speed_factor", "")),
        str(tts_config.get("media_type", "wav")),
        str(tts_config.get("top_k", "")),
        str(tts_config.get("top_p", "")),
        str(tts_config.get("temperature", "")),
    ])
    return hashlib.sha256(material.encode("utf-8")).hexdigest()


def get_cached_audio(text: str, tts_config: Dict[str, Any]) -> Path | None:
    if not tts_config.get("cache_enabled", True):
        return None
    media_type = str(tts_config.get("media_type", "wav") or "wav")
    path = _cache_dir(tts_config) / f"{cache_key(text, tts_config)}.{media_type}"
    return path if path.exists() and path.stat().st_size > 0 else None


def save_cached_audio(text: str, source_path: Path, tts_config: Dict[str, Any]) -> Path | None:
    if not tts_config.get("cache_enabled", True):
        return None
    media_type = str(tts_config.get("media_type", "wav") or "wav")
    path = _cache_dir(tts_config) / f"{cache_key(text, tts_config)}.{media_type}"
    path.parent.mkdir(parents=True, exist_ok=True)
    if source_path.exists():
        shutil.copyfile(source_path, path)
        return path
    return None
