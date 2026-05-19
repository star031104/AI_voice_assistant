from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any, Dict, List


def _load_pygetwindow():
    try:
        import pygetwindow as gw  # type: ignore
        return gw, None
    except Exception as exc:  # pragma: no cover - host dependent
        return None, str(exc)


def _process_from_hwnd(hwnd: int | None) -> Dict[str, Any]:
    """Best-effort process metadata for a Windows window handle.

    Falls back gracefully on non-Windows platforms or when optional packages are
    unavailable. This module is intentionally metadata-only: it does not read
    application-internal content, keystrokes, messages, or files.
    """
    if not hwnd:
        return {}
    info: Dict[str, Any] = {"hwnd": hwnd}
    try:  # Windows only
        import win32process  # type: ignore
        import win32gui  # type: ignore
        import psutil  # type: ignore

        _, pid = win32process.GetWindowThreadProcessId(hwnd)
        info["pid"] = int(pid)
        try:
            info["class_name"] = str(win32gui.GetClassName(hwnd) or "")
        except Exception:
            pass
        try:
            proc = psutil.Process(pid)
            info["process_name"] = proc.name()
            info["process_exe"] = proc.exe()
        except Exception:
            pass
    except Exception:
        pass
    return info


def _active_window_dict() -> Dict[str, Any]:
    """Read active window metadata, preferring Win32 foreground APIs.

    Win32 foreground detection is more reliable for small/non-maximized windows
    than pygetwindow alone, so window-switch chat can react when the user clicks
    a floating or partial window.
    """
    try:
        import win32gui  # type: ignore
        hwnd = win32gui.GetForegroundWindow()
        if hwnd:
            title = str(win32gui.GetWindowText(hwnd) or "").strip()
            left, top, right, bottom = win32gui.GetWindowRect(hwnd)
            meta = _process_from_hwnd(int(hwnd))
            if title and int(right - left) > 20 and int(bottom - top) > 20:
                return {
                    "ok": True,
                    "window": {
                        "title": title,
                        "hwnd": int(hwnd),
                        "left": int(left),
                        "top": int(top),
                        "width": int(right - left),
                        "height": int(bottom - top),
                        "is_minimized": bool(win32gui.IsIconic(hwnd)),
                        "is_maximized": False,
                        **meta,
                    },
                    "backend": "pywin32",
                }
    except Exception:
        pass

    gw, err = _load_pygetwindow()
    if gw is None:
        return {"ok": False, "error": f"读取活动窗口需要 pywin32 或 pygetwindow，当前不可用：{err}"}
    try:
        win = gw.getActiveWindow()
        if win is None:
            return {"ok": False, "error": "没有检测到活动窗口。"}
        title = str(getattr(win, "title", "") or "").strip()
        hwnd = int(getattr(win, "_hWnd", 0) or getattr(win, "hWnd", 0) or 0)
        left = int(getattr(win, "left", 0) or 0)
        top = int(getattr(win, "top", 0) or 0)
        width = int(getattr(win, "width", 0) or 0)
        height = int(getattr(win, "height", 0) or 0)
        meta = _process_from_hwnd(hwnd)
        return {
            "ok": True,
            "window": {
                "title": title,
                "hwnd": hwnd or None,
                "left": left,
                "top": top,
                "width": width,
                "height": height,
                "is_minimized": bool(getattr(win, "isMinimized", False)),
                "is_maximized": bool(getattr(win, "isMaximized", False)),
                **meta,
            },
            "backend": "pygetwindow" + ("+pywin32" if meta.get("process_name") else ""),
        }
    except Exception as exc:
        return {"ok": False, "error": f"读取活动窗口失败：{exc}"}

def _default_category_rules() -> Dict[str, List[str]]:
    # Generic category hints only. Specific app names should be interpreted by
    # the local desktop interpreter model, not hard-coded here.
    return {
        "communication": ["chat", "message", "mail", "meeting", "inbox", "dm", "reply", "聊天", "消息", "邮件", "会议", "回复", "通话"],
        "media": ["player", "video", "audio", "music", "media", "movie", "episode", "stream", "live", "播放", "视频", "音频", "音乐", "直播"],
        "coding": ["code", "editor", "ide", "terminal", "shell", "console", "debug", "git", "commit", "error", "exception", "traceback", "代码", "终端", "命令", "报错", "异常", "日志"],
        "document": ["document", "pdf", "reader", "note", "markdown", "doc", "paper", "文档", "论文", "笔记", "阅读", "资料"],
        "browser": ["browser", "web", "http", "https", "网页", "浏览器", "搜索"],
        "data_view": ["sheet", "table", "dashboard", "chart", "csv", "data", "表格", "图表", "数据", "仪表盘"],
        "creative": ["design", "paint", "image", "canvas", "edit", "studio", "创作", "设计", "绘图", "图片", "剪辑"],
        "game": ["game", "interactive", "游戏", "互动"],
        "settings": ["settings", "control panel", "preferences", "config", "设置", "配置", "控制面板"],
    }

def _category_rules(config: Dict[str, Any]) -> Dict[str, List[str]]:
    cfg = ((config.get("screen", {}) or {}).get("desktop_context", {}) or {})
    rules = _default_category_rules()
    custom = cfg.get("category_keywords") or {}
    if isinstance(custom, dict):
        for key, vals in custom.items():
            if isinstance(vals, list):
                rules[str(key)] = [str(x) for x in vals]
    return rules


def classify_desktop_context(config: Dict[str, Any], window: Dict[str, Any]) -> str:
    title = str(window.get("title") or "").lower()
    process_name = os.path.basename(str(window.get("process_name") or "")).lower()
    process_exe = os.path.basename(str(window.get("process_exe") or "")).lower()
    class_name = str(window.get("class_name") or "").lower()
    full = " ".join([title, process_name, process_exe, class_name]).strip()
    if not full:
        return "unknown"

    # Strong generic content signals from the active title. These are about
    # file/task types, not fixed application names.
    if re_search := __import__('re').search:
        if re_search(r"\.(py|js|ts|java|cpp|c|cs|go|rs|php|rb|kt|swift|sql|html|css|vue|tsx|jsx|log)\b|traceback|exception|error|debug|报错|异常|日志", title):
            return "coding"
        if re_search(r"\.(pdf|docx?|xlsx?|pptx?|md)\b|论文|文档|笔记|资料", title):
            return "document"

    rules = _category_rules(config)

    # Browser engines are treated as browser containers first; page semantics can
    # still be refined by the optional model interpreter from the title.
    browser_process_tokens = ["edge", "msedge", "chrome", "firefox", "safari", "browser"]
    if any(tok in process_name or tok in process_exe for tok in browser_process_tokens) or "chrome_widget" in class_name:
        return "browser"

    scores: Dict[str, int] = {}
    for category, keywords in rules.items():
        score = 0
        for kw in keywords:
            token = str(kw).lower().strip()
            if not token:
                continue
            if token in process_name or token in process_exe:
                score += 10
            if token in class_name:
                score += 4
            if token in title:
                score += 2
        if score > 0:
            scores[str(category)] = score
    if not scores:
        return "desktop"
    return max(scores.items(), key=lambda item: item[1])[0]

def build_activity_message(config: Dict[str, Any], ctx: Dict[str, Any], *, proactive: bool = False) -> str:
    """Create a generic user-facing message from OS-level metadata only."""
    win = ctx.get("window") or {}
    title = str(win.get("title") or "当前窗口").strip() or "当前窗口"
    category = str(ctx.get("category") or "unknown")
    title_short = title[:54] + ("…" if len(title) > 54 else "")

    base = {
        "coding": "看起来你现在在开发、写代码或处理命令行相关内容。是不是准备开始工作了？如果有代码、报错或思路问题，可以直接让我分析当前窗口。",
        "communication": "看起来你现在在沟通或处理消息。需要我帮你整理回复、润色语气或判断怎么回，可以让我分析当前窗口。",
        "media": "看起来你现在在看视频、音乐或媒体内容。想让我陪你看、解释当前画面或聊聊内容，可以直接让我分析当前窗口。",
        "browser": "看起来你现在在浏览网页。需要总结页面、提炼重点或回答这个页面里的问题，可以让我总结当前页面。",
        "document": "看起来你现在在看文档或资料。需要我提炼重点、解释术语或整理结构，可以让我总结当前窗口。",
        "data_view": "看起来你现在在看数据、表格或图表。需要我找重点、看趋势或解释异常，可以让我分析当前窗口。",
        "creative": "看起来你现在在创作或设计相关界面。需要灵感、文案、结构或调整建议，可以叫我一起看。",
        "game": "看起来你现在在互动或游戏窗口。需要我看当前画面或帮你分析情况，可以让我分析当前窗口。",
        "settings": "看起来你现在在配置系统或工具。需要我帮你确认选项或下一步，可以告诉我目标。",
        "desktop": "我看到你切到了一个桌面窗口。需要我理解里面具体内容时，可以让我分析当前窗口。",
        "unknown": "我看到你切到了一个活动窗口。需要我理解里面具体内容时，可以让我分析当前窗口。",
    }.get(category, "我看到你切到了一个活动窗口。需要我理解里面具体内容时，可以让我分析当前窗口。")
    if proactive:
        return base.split("。", 1)[0] + "。需要的话我可以继续帮你看。"
    return f"当前窗口：{title_short}\n{base}"



def _data_dir(config: Dict[str, Any]) -> Path:
    raw = ((config.get("paths", {}) or {}).get("data_dir") or "data")
    return Path(raw)


def _state_path(config: Dict[str, Any]) -> Path:
    return _data_dir(config) / "runtime_state" / "desktop_context.json"


def _is_ignored_title(config: Dict[str, Any], title: str) -> bool:
    raw = str(title or "").strip().lower()
    if not raw:
        return True
    proactive = ((config.get("screen", {}) or {}).get("proactive", {}) or {})
    ignores = [str(x).lower() for x in (proactive.get("ignore_title_keywords") or [])]
    popup_title = str((((config.get("ui", {}) or {}).get("popup", {}) or {}).get("title") or "AI语音助手")).lower()
    ignores.append(popup_title)
    return any(x and x in raw for x in ignores)


def remember_desktop_context(config: Dict[str, Any], ctx: Dict[str, Any]) -> None:
    """Remember the latest non-assistant active window.

    This solves popup usage: while the user is typing in the assistant popup,
    the OS active window is the popup itself. For "what am I doing now" we can
    fall back to the last real external window observed by the monitor.
    """
    try:
        if not ctx.get("ok"):
            return
        win = ctx.get("window") or {}
        title = str(win.get("title") or "")
        if _is_ignored_title(config, title):
            return
        path = _state_path(config)
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = {"updated_at": time.time(), "last_external_context": ctx}
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:
        pass


def load_last_external_context(config: Dict[str, Any], *, max_age_seconds: float | None = None) -> Dict[str, Any]:
    try:
        path = _state_path(config)
        if not path.exists():
            return {}
        data = json.loads(path.read_text(encoding="utf-8"))
        updated = float(data.get("updated_at") or 0)
        if max_age_seconds is not None and time.time() - updated > max_age_seconds:
            return {}
        ctx = data.get("last_external_context") or {}
        return ctx if isinstance(ctx, dict) else {}
    except Exception:
        return {}

def get_active_desktop_context(config: Dict[str, Any]) -> Dict[str, Any]:
    start = time.perf_counter()
    active = _active_window_dict()
    if not active.get("ok"):
        active.update({"tool": "desktop_context", "elapsed_ms": round((time.perf_counter() - start) * 1000, 2)})
        return active
    win = active.get("window") or {}
    title = str(win.get("title") or "")
    if _is_ignored_title(config, title):
        ttl = float((((config.get("screen", {}) or {}).get("desktop_context", {}) or {}).get("last_external_ttl_seconds", 900) or 900))
        cached = load_last_external_context(config, max_age_seconds=ttl)
        if cached.get("ok"):
            cached = dict(cached)
            cached["using_last_external_window"] = True
            cached["active_window_ignored"] = title
            cached["elapsed_ms"] = round((time.perf_counter() - start) * 1000, 2)
            cached["summary"] = str(cached.get("summary") or "") + "（当前焦点在助手弹窗上，因此使用最近一次外部活动窗口判断。）"
            return cached
    category = classify_desktop_context(config, win)
    ctx = {
        "ok": True,
        "window": win,
        "category": category,
        "summary": build_activity_message(config, {"window": win, "category": category}),
        "backend": active.get("backend"),
        "source": "os_window_metadata",
        "capabilities": {
            "knows_window_title": True,
            "knows_process_name": bool(win.get("process_name")),
            "knows_app_internal_content": False,
            "needs_vision_for_visible_content": True,
        },
        "elapsed_ms": round((time.perf_counter() - start) * 1000, 2),
    }
    remember_desktop_context(config, ctx)
    return ctx

