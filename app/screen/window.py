from __future__ import annotations

import time
from pathlib import Path
from typing import Any, Dict, List

from PIL import Image

from app.config import resolve_path
from app.utils.logging import log_event, log_exception
from app.screen.capture import _cleanup_screen_cache, _output_dir


def _window_cfg(config: Dict[str, Any]) -> Dict[str, Any]:
    return ((config.get("screen", {}) or {}).get("window", {}) or {})


def _load_pygetwindow():
    try:
        import pygetwindow as gw  # type: ignore
        return gw, "pygetwindow"
    except Exception as exc:  # pragma: no cover - depends on host OS
        return None, str(exc)


def _window_dict_from_hwnd(hwnd: int, index: int = 0) -> Dict[str, Any]:
    try:
        import win32gui  # type: ignore
        import win32process  # type: ignore
        import psutil  # type: ignore
        title = str(win32gui.GetWindowText(hwnd) or "").strip()
        left, top, right, bottom = win32gui.GetWindowRect(hwnd)
        width = max(int(right - left), 0)
        height = max(int(bottom - top), 0)
        visible = bool(win32gui.IsWindowVisible(hwnd) and title and width > 20 and height > 20)
        info: Dict[str, Any] = {
            "index": index,
            "title": title,
            "hwnd": int(hwnd),
            "left": int(left),
            "top": int(top),
            "width": width,
            "height": height,
            "visible": visible,
            "is_active": False,
            "is_minimized": bool(win32gui.IsIconic(hwnd)),
            "is_maximized": False,
        }
        try:
            _, pid = win32process.GetWindowThreadProcessId(hwnd)
            info["pid"] = int(pid)
            proc = psutil.Process(pid)
            info["process_name"] = proc.name()
            info["process_exe"] = proc.exe()
        except Exception:
            pass
        return info
    except Exception as exc:
        raise RuntimeError(str(exc))


def _list_windows_pywin32(include_empty: bool = False, limit: int = 80) -> Dict[str, Any]:
    try:
        import win32gui  # type: ignore
        active = win32gui.GetForegroundWindow()
        items: List[Dict[str, Any]] = []

        def callback(hwnd, _extra):
            try:
                item = _window_dict_from_hwnd(hwnd, len(items))
                if int(hwnd) == int(active):
                    item["is_active"] = True
                if include_empty or item.get("visible"):
                    items.append(item)
            except Exception:
                pass
            return True

        win32gui.EnumWindows(callback, None)
        items = sorted(items, key=lambda x: (not x.get("is_active"), x.get("title", "")))[: max(int(limit or 80), 1)]
        return {"ok": True, "count": len(items), "windows": items, "backend": "pywin32"}
    except Exception as exc:
        return {"ok": False, "error": str(exc), "windows": []}


def _window_to_dict(win: Any, index: int) -> Dict[str, Any]:
    title = str(getattr(win, "title", "") or "")
    left = int(getattr(win, "left", 0) or 0)
    top = int(getattr(win, "top", 0) or 0)
    width = int(getattr(win, "width", 0) or 0)
    height = int(getattr(win, "height", 0) or 0)
    return {
        "index": index,
        "title": title,
        "left": left,
        "top": top,
        "width": width,
        "height": height,
        "visible": bool(title.strip() and width > 20 and height > 20),
        "is_active": bool(getattr(win, "isActive", False)),
        "is_minimized": bool(getattr(win, "isMinimized", False)),
        "is_maximized": bool(getattr(win, "isMaximized", False)),
    }


def list_windows(config: Dict[str, Any] | None = None, *, include_empty: bool = False, limit: int = 80) -> Dict[str, Any]:
    """List visible top-level windows.

    Prefer Win32 enumeration on Windows because it detects small/non-maximized
    foreground windows more reliably than pygetwindow. Falls back gracefully.
    """
    native = _list_windows_pywin32(include_empty=include_empty, limit=limit)
    if native.get("ok"):
        return native

    gw, err = _load_pygetwindow()
    if gw is None:
        return {
            "ok": False,
            "error": f"窗口列表需要 pywin32 或 pygetwindow 支持。pywin32：{native.get('error')}；pygetwindow：{err}",
            "hint": "请先 pip install pygetwindow pywin32。",
            "windows": [],
        }
    try:
        raw = gw.getAllWindows()
        items = [_window_to_dict(w, i) for i, w in enumerate(raw)]
        if not include_empty:
            items = [x for x in items if x.get("visible")]
        items = sorted(items, key=lambda x: (not x.get("is_active"), x.get("title", "")))[: max(int(limit or 80), 1)]
        return {"ok": True, "count": len(items), "windows": items, "backend": "pygetwindow", "fallback_reason": native.get("error")}
    except Exception as exc:
        return {"ok": False, "error": f"读取窗口列表失败：{exc}", "windows": []}

def _match_score(title: str, query: str) -> int:
    title_l = title.lower()
    query_l = query.lower().strip()
    if not query_l:
        return 0
    score = 0
    if title_l == query_l:
        score += 1000
    if query_l in title_l:
        score += 500 + len(query_l)
    for token in [x for x in query_l.replace("_", " ").replace("-", " ").split() if x]:
        if token in title_l:
            score += 100 + len(token)
    # Generic category aliases. Keep this broad and editable; do not encode
    # user-specific app assumptions in the core matching logic. Users can always
    # provide an exact window-title fragment for best results.
    aliases = {
        "浏览器": ["browser", "web", "http", "网页", "搜索"],
        "browser": ["browser", "web", "http"],
        "编辑器": ["editor", "ide", "code", "project", "开发"],
        "editor": ["editor", "ide", "code", "project"],
        "终端": ["terminal", "cmd", "powershell", "shell", "console"],
        "terminal": ["terminal", "cmd", "powershell", "shell", "console"],
        "播放器": ["player", "video", "media", "播放", "stream"],
        "player": ["player", "video", "media", "stream"],
        "聊天": ["chat", "message", "聊天", "消息", "reply"],
        "chat": ["chat", "message", "reply"],
        "文档": ["document", "pdf", "word", "paper", "文档"],
        "document": ["document", "pdf", "word", "paper"],
    }
    for key, values in aliases.items():
        if key in query_l:
            for val in values:
                if val.lower() in title_l:
                    score += 180
    return score


def find_window(config: Dict[str, Any], query: str) -> Dict[str, Any]:
    listing = list_windows(config)
    if not listing.get("ok"):
        return listing | {"query": query}
    wins: List[Dict[str, Any]] = listing.get("windows") or []
    scored = [(w, _match_score(str(w.get("title") or ""), str(query or ""))) for w in wins]
    scored = [(w, s) for w, s in scored if s > 0]
    scored.sort(key=lambda x: x[1], reverse=True)
    if not scored:
        return {"ok": False, "error": f"没有找到标题匹配“{query}”的窗口。", "query": query, "windows": wins[:20]}
    best, score = scored[0]
    alternatives = [w | {"score": s} for w, s in scored[1:6]]
    return {"ok": True, "query": query, "window": best | {"score": score}, "alternatives": alternatives, "backend": listing.get("backend")}


def _activate_window_by_title(title: str) -> None:
    gw, _ = _load_pygetwindow()
    if gw is None:
        return
    try:
        wins = [w for w in gw.getAllWindows() if str(getattr(w, "title", "") or "") == title]
        if not wins:
            return
        win = wins[0]
        try:
            if getattr(win, "isMinimized", False):
                win.restore()
        except Exception:
            pass
        try:
            win.activate()
        except Exception:
            pass
    except Exception:
        pass


def capture_window(config: Dict[str, Any], query: str, *, activate: bool | None = None, padding: int | None = None) -> Dict[str, Any]:
    """Capture a named top-level window by title substring.

    The implementation captures the screen rectangle occupied by the matched
    window. If `activate` is true, it first tries to bring the target window to
    front so the captured region is not covered by other windows.
    """
    screen_cfg = config.get("screen", {}) or {}
    if not screen_cfg.get("enabled", True):
        return {"ok": False, "error": "screen.enabled=false，屏幕能力未启用。"}
    wcfg = _window_cfg(config)
    if activate is None:
        activate = bool(wcfg.get("activate_before_capture", True))
    if padding is None:
        padding = int(wcfg.get("padding", 0) or 0)

    found = find_window(config, query)
    if not found.get("ok"):
        return found | {"tool": "screen_window_capture"}
    win = found.get("window") or {}
    title = str(win.get("title") or "")
    if activate and title:
        _activate_window_by_title(title)
        time.sleep(float(wcfg.get("activate_wait_seconds", 0.35) or 0.35))

    left = max(int(win.get("left", 0) or 0) - padding, 0)
    top = max(int(win.get("top", 0) or 0) - padding, 0)
    width = max(int(win.get("width", 0) or 0) + padding * 2, 1)
    height = max(int(win.get("height", 0) or 0) + padding * 2, 1)
    out_dir = _output_dir(config)
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"window_{int(time.time() * 1000)}.png"

    try:
        try:
            import mss  # lazy import
            with mss.mss() as sct:
                shot = sct.grab({"left": left, "top": top, "width": width, "height": height})
                image = Image.frombytes("RGB", shot.size, shot.rgb)
                image.save(path)
                backend = "mss-window-region"
        except Exception as first_exc:
            from PIL import ImageGrab
            image = ImageGrab.grab(bbox=(left, top, left + width, top + height))
            image.save(path)
            backend = "PIL.ImageGrab-window-region"
            win["fallback_reason"] = str(first_exc)
        _cleanup_screen_cache(config)
        log_event("screen", "window_capture_finished", {"query": query, "title": title, "path": str(path), "width": width, "height": height, "backend": backend}, config)
        return {
            "ok": True,
            "path": str(path),
            "title": title,
            "query": query,
            "left": left,
            "top": top,
            "width": width,
            "height": height,
            "backend": backend,
            "window": win,
            "alternatives": found.get("alternatives") or [],
            "content_type": "image/png",
        }
    except Exception as exc:
        log_exception("screen", "window_capture_failed", exc, config=config, extra={"query": query, "window": win})
        return {"ok": False, "error": f"窗口截图失败：{exc}", "window": win, "query": query}


def get_active_window(config: Dict[str, Any] | None = None) -> Dict[str, Any]:
    """Return the currently active top-level window if available."""
    try:
        import win32gui  # type: ignore
        hwnd = win32gui.GetForegroundWindow()
        if hwnd:
            item = _window_dict_from_hwnd(hwnd, 0)
            item["is_active"] = True
            if item.get("visible"):
                return {"ok": True, "window": item, "backend": "pywin32"}
    except Exception:
        pass

    gw, err = _load_pygetwindow()
    if gw is None:
        return {"ok": False, "error": f"读取活动窗口需要 pywin32 或 pygetwindow 支持，当前不可用：{err}"}
    try:
        win = gw.getActiveWindow()
        if win is None:
            return {"ok": False, "error": "没有检测到活动窗口。"}
        item = _window_to_dict(win, 0)
        item["is_active"] = True
        if not item.get("visible"):
            return {"ok": False, "error": "当前活动窗口不可见或尺寸过小。", "window": item}
        return {"ok": True, "window": item, "backend": "pygetwindow"}
    except Exception as exc:
        return {"ok": False, "error": f"读取活动窗口失败：{exc}"}

def capture_active_window(config: Dict[str, Any], *, padding: int | None = None) -> Dict[str, Any]:
    """Capture the active window without changing focus.

    Used by the popup's proactive observer: when the user switches away from the
    assistant, it can analyze the newly active target window generically.
    """
    active = get_active_window(config)
    if not active.get("ok"):
        return active | {"tool": "screen_window_capture"}
    win = active.get("window") or {}
    title = str(win.get("title") or "").strip()
    if not title:
        return {"ok": False, "error": "活动窗口没有标题，无法截取。", "window": win}
    # Capture the region from active metadata directly to avoid fuzzy matching
    # selecting a different window with a similar title.
    screen_cfg = config.get("screen", {}) or {}
    if not screen_cfg.get("enabled", True):
        return {"ok": False, "error": "screen.enabled=false，屏幕能力未启用。"}
    wcfg = _window_cfg(config)
    if padding is None:
        padding = int(wcfg.get("padding", 0) or 0)
    left = max(int(win.get("left", 0) or 0) - padding, 0)
    top = max(int(win.get("top", 0) or 0) - padding, 0)
    width = max(int(win.get("width", 0) or 0) + padding * 2, 1)
    height = max(int(win.get("height", 0) or 0) + padding * 2, 1)
    out_dir = _output_dir(config)
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"active_window_{int(time.time() * 1000)}.png"
    try:
        try:
            import mss
            with mss.mss() as sct:
                shot = sct.grab({"left": left, "top": top, "width": width, "height": height})
                image = Image.frombytes("RGB", shot.size, shot.rgb)
                image.save(path)
                backend = "mss-active-window-region"
        except Exception as first_exc:
            from PIL import ImageGrab
            image = ImageGrab.grab(bbox=(left, top, left + width, top + height))
            image.save(path)
            backend = "PIL.ImageGrab-active-window-region"
            win["fallback_reason"] = str(first_exc)
        _cleanup_screen_cache(config)
        log_event("screen", "active_window_capture_finished", {"title": title, "path": str(path), "width": width, "height": height, "backend": backend}, config)
        return {
            "ok": True,
            "path": str(path),
            "title": title,
            "query": title,
            "left": left,
            "top": top,
            "width": width,
            "height": height,
            "backend": backend,
            "window": win,
            "content_type": "image/png",
        }
    except Exception as exc:
        log_exception("screen", "active_window_capture_failed", exc, config=config, extra={"window": win})
        return {"ok": False, "error": f"活动窗口截图失败：{exc}", "window": win}
