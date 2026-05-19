from __future__ import annotations

import threading
import time
from typing import Any, Dict

from app.desktop_context import get_active_desktop_context
from app.screen.capture import capture_screen
from app.screen.observation import answer_image_direct
from app.screen.state import add_frame_state, load_screen_state, set_watching

_WATCHER_LOCK = threading.Lock()
_WATCHER_THREAD: threading.Thread | None = None
_STOP_EVENT = threading.Event()


def _loop(config: Dict[str, Any], interval_seconds: float, use_vlm: bool) -> None:
    """Explicit watcher.

    Default mode is fast OS-level active-window metadata. If the caller passes
    use_vlm=True, it can still capture/analyze frames, but normal proactive
    popup observation uses metadata only.
    """
    last_title = ""
    while not _STOP_EVENT.is_set():
        try:
            if use_vlm:
                shot = capture_screen(config)
                if shot.get("ok"):
                    answered = answer_image_direct(config, shot.get("path"), user_text="后台观察当前屏幕，生成简短摘要。", target="当前屏幕", mode="vision")
                    frame = {
                        "ts": time.time(),
                        "path": shot.get("path"),
                        "width": shot.get("width"),
                        "height": shot.get("height"),
                        "scene": "unknown",
                        "summary": answered.get("answer") or answered.get("error") or "已观察屏幕。",
                        "vision_used": True,
                        "text_source": "vision_direct",
                    }
                    add_frame_state(config, frame)
            else:
                ctx = get_active_desktop_context(config)
                if ctx.get("ok"):
                    win = ctx.get("window") or {}
                    title = str(win.get("title") or "")
                    if title != last_title:
                        last_title = title
                        frame = {
                            "ts": time.time(),
                            "scene": ctx.get("category") or "unknown",
                            "summary": ctx.get("summary") or f"当前活动窗口：{title}",
                            "desktop_context": ctx,
                            "vision_used": False,
                            "text_source": "os_window_metadata",
                        }
                        add_frame_state(config, frame)
        except Exception:
            pass
        _STOP_EVENT.wait(max(0.5, float(interval_seconds or 4)))
    set_watching(config, False, {"stopped_at": time.time()})


def start_screen_watcher(config: Dict[str, Any], *, interval_seconds: float | None = None, use_vlm: bool | None = None) -> Dict[str, Any]:
    global _WATCHER_THREAD
    watcher_cfg = ((config.get("screen", {}) or {}).get("watcher", {}) or {})
    if not (config.get("screen", {}) or {}).get("enabled", True):
        return {"ok": False, "error": "screen.enabled=false，桌面观察能力未启用。"}
    interval = float(interval_seconds or watcher_cfg.get("interval_seconds", 4) or 4)
    if use_vlm is None:
        use_vlm = bool(watcher_cfg.get("use_vlm", False))
    with _WATCHER_LOCK:
        if _WATCHER_THREAD and _WATCHER_THREAD.is_alive():
            state = set_watching(config, True, {"interval_seconds": interval, "use_vlm": bool(use_vlm), "text_source": "vision_direct" if use_vlm else "os_window_metadata"})
            return {"ok": True, "already_running": True, "state": state, "summary": "桌面观察器已经在运行。"}
        _STOP_EVENT.clear()
        _WATCHER_THREAD = threading.Thread(target=_loop, args=(config, interval, bool(use_vlm)), name="desktop-watcher", daemon=True)
        _WATCHER_THREAD.start()
        state = set_watching(config, True, {"interval_seconds": interval, "use_vlm": bool(use_vlm), "text_source": "vision_direct" if use_vlm else "os_window_metadata", "started_at": time.time()})
        mode = "视觉截图观察" if use_vlm else "快速窗口元数据观察"
        return {"ok": True, "state": state, "summary": f"已开始桌面观察，每 {interval:g} 秒更新一次，模式：{mode}。窗口切换会优先读取系统元数据；只有你明确要求分析内容时才截图调用视觉模型。"}


def stop_screen_watcher(config: Dict[str, Any]) -> Dict[str, Any]:
    with _WATCHER_LOCK:
        _STOP_EVENT.set()
        state = set_watching(config, False, {"stopped_at": time.time()})
        return {"ok": True, "state": state, "summary": "已停止桌面观察。"}


def screen_watcher_status(config: Dict[str, Any]) -> Dict[str, Any]:
    state = load_screen_state(config)
    running = bool(_WATCHER_THREAD and _WATCHER_THREAD.is_alive() and not _STOP_EVENT.is_set())
    if running and not state.get("watching"):
        state = set_watching(config, True)
    last = state.get("last_frame") or {}
    return {
        "ok": True,
        "watching": running or bool(state.get("watching")),
        "updated_at": state.get("updated_at"),
        "last_frame": last,
        "summary": last.get("summary") or ("桌面观察正在运行。" if running else "桌面观察未开启。"),
    }
