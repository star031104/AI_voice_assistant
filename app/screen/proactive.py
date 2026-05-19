from __future__ import annotations

import time
from typing import Any, Dict

from app.desktop_context import get_active_desktop_context
from app.desktop_context.activity_interpreter import interpret_desktop_activity
from app.desktop_context.activity_state import update_activity_state
from app.screen.window import get_active_window


def _proactive_cfg(config: Dict[str, Any]) -> Dict[str, Any]:
    return ((config.get("screen", {}) or {}).get("proactive", {}) or {})


def should_ignore_window_title(config: Dict[str, Any], title: str) -> bool:
    raw = str(title or "").strip()
    if not raw:
        return True
    cfg = _proactive_cfg(config)
    ignores = [str(x).lower() for x in (cfg.get("ignore_title_keywords") or [])]
    popup_title = str((((config.get("ui", {}) or {}).get("popup", {}) or {}).get("title") or "AI语音助手")).lower()
    ignores.append(popup_title)
    low = raw.lower()
    return any(x and x in low for x in ignores)


def get_current_active_window(config: Dict[str, Any]) -> Dict[str, Any]:
    return get_active_window(config)


def analyze_active_window_for_proactive(config: Dict[str, Any], llm_config: Dict[str, Any] | None = None) -> Dict[str, Any]:
    """Generate a proactive message from desktop metadata.

    Design: OS metadata first, local generic semantic interpretation by default,
    optional LLM enhancement with timeout. This avoids hard-coded app behavior
    while keeping window-switch prompts fast and robust.
    """
    start = time.perf_counter()
    ctx = get_active_desktop_context(config)
    if not ctx.get("ok"):
        return {"ok": False, "error": ctx.get("error") or "无法读取活动窗口", "context": ctx}
    state = update_activity_state(config, ctx)
    interpreted = interpret_desktop_activity(config, ctx, state, llm_config=llm_config)
    win = ctx.get("window") or {}
    return {
        "ok": True,
        "title": win.get("title") or "当前窗口",
        "window": win,
        "category": interpreted.get("category") or ctx.get("category"),
        "message": interpreted.get("message") or "我看到你切到了一个新窗口。需要时可以让我分析当前窗口。",
        "context": ctx,
        "interpretation": interpreted,
        "activity_state": {
            "changed": bool(state.get("changed")),
            "current_since": state.get("current_since"),
            "previous_category": str((state.get("previous") or {}).get("category") or ""),
        },
        "elapsed_ms": round((time.perf_counter() - start) * 1000, 2),
        "source": interpreted.get("source") or "os_window_metadata",
    }
