from __future__ import annotations

import re
import time
from typing import Any, Dict, List

from app.desktop_context.context import get_active_desktop_context


def _cfg(config: Dict[str, Any]) -> Dict[str, Any]:
    return ((config.get("screen", {}) or {}).get("accessibility", {}) or {})


def _clean_text(item: str) -> str:
    text = re.sub(r"\s+", " ", str(item or "")).strip()
    return text


def _dedupe(items: List[str], *, limit: int) -> List[str]:
    seen = set()
    out: List[str] = []
    for raw in items:
        text = _clean_text(raw)
        if not text:
            continue
        key = text.lower()
        if key in seen:
            continue
        seen.add(key)
        out.append(text)
        if len("\n".join(out)) >= limit:
            break
    return out


def _extract_with_pywinauto(hwnd: int, *, max_chars: int = 6000, max_nodes: int = 220) -> Dict[str, Any]:
    try:
        from pywinauto import Desktop  # type: ignore
    except Exception as exc:
        return {"ok": False, "error": f"pywinauto 不可用：{exc}", "backend": "pywinauto"}

    texts: List[str] = []
    start = time.perf_counter()
    try:
        win = Desktop(backend="uia").window(handle=hwnd)
        # Print control identifiers is too verbose; collect text from descendants.
        try:
            root_text = win.window_text()
            if root_text:
                texts.append(root_text)
        except Exception:
            pass
        try:
            descendants = win.descendants()[:max_nodes]
        except Exception:
            descendants = []
        for ctrl in descendants:
            if len("\n".join(texts)) >= max_chars:
                break
            for getter in ("window_text", "texts"):
                try:
                    value = getattr(ctrl, getter)()
                    if isinstance(value, list):
                        texts.extend([str(x) for x in value])
                    elif value:
                        texts.append(str(value))
                except Exception:
                    pass
    except Exception as exc:
        return {"ok": False, "error": f"UI Automation 读取失败：{exc}", "backend": "pywinauto"}

    cleaned = _dedupe(texts, limit=max_chars)
    full_text = "\n".join(cleaned)[:max_chars]
    return {
        "ok": bool(full_text.strip()),
        "backend": "pywinauto-uia",
        "text": full_text,
        "items": cleaned[:80],
        "char_count": len(full_text),
        "elapsed_ms": round((time.perf_counter() - start) * 1000, 2),
        "error": "未从当前窗口读取到可访问文本。" if not full_text.strip() else "",
    }


def read_active_window_accessibility_text(config: Dict[str, Any]) -> Dict[str, Any]:
    """Read visible/accessibility text from the active window.

    This is a best-effort Windows UI Automation layer. It is faster and cheaper
    than screenshots when the app exposes text through accessibility APIs, but
    many apps deliberately hide or virtualize their internal content. In those
    cases the caller should fall back to targeted window screenshot + VLM only
    when the user explicitly requests visual/content understanding.
    """
    start = time.perf_counter()
    if not _cfg(config).get("enabled", True):
        return {"ok": False, "error": "screen.accessibility.enabled=false", "source": "accessibility"}
    ctx = get_active_desktop_context(config)
    if not ctx.get("ok"):
        return {"ok": False, "error": ctx.get("error") or "无法读取当前活动窗口。", "source": "accessibility", "desktop_context": ctx}
    win = ctx.get("window") or {}
    hwnd = int(win.get("hwnd") or 0)
    if not hwnd:
        return {"ok": False, "error": "当前窗口没有可用 hwnd，无法通过 UI Automation 读取。", "source": "accessibility", "desktop_context": ctx}
    cfg = _cfg(config)
    max_chars = int(cfg.get("max_chars", 6000) or 6000)
    max_nodes = int(cfg.get("max_nodes", 220) or 220)
    extracted = _extract_with_pywinauto(hwnd, max_chars=max_chars, max_nodes=max_nodes)
    extracted.update(
        {
            "source": "accessibility",
            "window": win,
            "category": ctx.get("category"),
            "desktop_context": ctx,
            "total_elapsed_ms": round((time.perf_counter() - start) * 1000, 2),
        }
    )
    return extracted
