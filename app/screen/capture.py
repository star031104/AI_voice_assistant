from __future__ import annotations

import base64
import hashlib
import time
from pathlib import Path
from typing import Any, Dict

from app.config import get_data_dir, resolve_path


def _screen_cfg(config: Dict[str, Any]) -> Dict[str, Any]:
    return (config.get("screen", {}) or {})


def _capture_cfg(config: Dict[str, Any]) -> Dict[str, Any]:
    return (_screen_cfg(config).get("capture", {}) or {})


def _output_dir(config: Dict[str, Any]) -> Path:
    cfg = _capture_cfg(config)
    path = cfg.get("output_dir") or "data/cache/screen"
    return resolve_path(path)


def _cleanup_screen_cache(config: Dict[str, Any]) -> None:
    cfg = _capture_cfg(config)
    directory = _output_dir(config)
    if not directory.exists():
        return
    keep = int(cfg.get("keep_last_files", 8) or 8)
    ttl_minutes = float(cfg.get("ttl_minutes", 60) or 60)
    now = time.time()
    files = sorted(directory.glob("screen_*.png"), key=lambda p: p.stat().st_mtime if p.exists() else 0, reverse=True)
    for idx, path in enumerate(files):
        try:
            age_minutes = (now - path.stat().st_mtime) / 60
            if idx >= keep or age_minutes > ttl_minutes:
                path.unlink(missing_ok=True)
        except Exception:
            pass


def _capture_with_mss(monitor: int | str | None, path: Path) -> Dict[str, Any]:
    import mss  # lazy import
    from PIL import Image

    with mss.mss() as sct:
        monitors = sct.monitors
        if monitor in [None, "", "primary"]:
            idx = 1 if len(monitors) > 1 else 0
        else:
            try:
                idx = int(monitor)
            except Exception:
                idx = 1 if len(monitors) > 1 else 0
        idx = max(0, min(idx, len(monitors) - 1))
        shot = sct.grab(monitors[idx])
        image = Image.frombytes("RGB", shot.size, shot.rgb)
        image.save(path)
        return {"width": image.width, "height": image.height, "monitor_index": idx, "backend": "mss"}


def _capture_with_imagegrab(path: Path) -> Dict[str, Any]:
    from PIL import ImageGrab
    image = ImageGrab.grab()
    image.save(path)
    return {"width": image.width, "height": image.height, "monitor_index": "primary", "backend": "PIL.ImageGrab"}


def capture_screen(config: Dict[str, Any], *, monitor: int | str | None = None, save_debug: bool | None = None) -> Dict[str, Any]:
    """Capture the current visible screen to a short-lived PNG file.

    This function always writes to data/cache/screen because VLM providers
    need a local image file. The retention is short and controlled by configs/screen.yaml.
    """
    screen_cfg = _screen_cfg(config)
    if not screen_cfg.get("enabled", True):
        return {"ok": False, "error": "screen.enabled=false，屏幕能力未启用。"}

    cfg = _capture_cfg(config)
    directory = _output_dir(config)
    directory.mkdir(parents=True, exist_ok=True)
    monitor = monitor if monitor is not None else cfg.get("monitor", "primary")
    file_path = directory / f"screen_{int(time.time() * 1000)}.png"

    try:
        try:
            meta = _capture_with_mss(monitor, file_path)
        except Exception as first_exc:
            try:
                meta = _capture_with_imagegrab(file_path)
                meta["fallback_reason"] = str(first_exc)
            except Exception as second_exc:
                return {"ok": False, "error": f"截图失败：{second_exc}", "details": str(first_exc)}

        data = file_path.read_bytes()
        sha = hashlib.sha256(data).hexdigest()[:16]
        _cleanup_screen_cache(config)
        return {
            "ok": True,
            "path": str(file_path),
            "sha256_16": sha,
            "bytes": len(data),
            "content_type": "image/png",
            **meta,
        }
    except Exception as exc:
        return {"ok": False, "error": f"截图失败：{exc}"}


def image_to_data_url(path: str | Path) -> str:
    data = Path(path).read_bytes()
    b64 = base64.b64encode(data).decode("ascii")
    return f"data:image/png;base64,{b64}"
