from __future__ import annotations

import re
import time
from typing import Any, Dict, List

from app.desktop_context import get_active_desktop_context, read_active_window_accessibility_text
from app.utils.logging import log_event


def _screen_cfg(config: Dict[str, Any]) -> Dict[str, Any]:
    return config.get("screen", {}) or {}


def _cfg(config: Dict[str, Any]) -> Dict[str, Any]:
    return ((_screen_cfg(config).get("browser_context", {}) or {}))


def _short(text: str, limit: int = 400) -> str:
    text = re.sub(r"\s+", " ", str(text or "")).strip()
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _extract_url(text: str) -> str:
    m = re.search(r"https?://[^\s\]\[<>\"']+", str(text or ""), re.I)
    return m.group(0).strip(" ，。,.；;）)") if m else ""


def _title_without_browser_suffix(title: str) -> str:
    title = str(title or "").strip()
    patterns = [
        r"\s+[-–—]\s+[^-–—]*(?:browser|edge|chrome|firefox|safari)\s*$",
        r"\s+[-–—]\s+.*浏览器\s*$",
        r"\s+[-–—]\s+个人\s+[-–—]\s+.*$",
        r"\s+[-–—]\s+Microsoft\s*Edge\s*$",
        r"\s+[-–—]\s+Google\s*Chrome\s*$",
    ]
    out = title
    for pat in patterns:
        out = re.sub(pat, "", out, flags=re.I).strip()
    return out or title


def _extract_lines(text: str, max_lines: int = 80) -> List[str]:
    lines: List[str] = []
    seen = set()
    for raw in str(text or "").splitlines():
        line = re.sub(r"\s+", " ", raw).strip()
        if not line or len(line) < 2:
            continue
        key = line.lower()
        if key in seen:
            continue
        seen.add(key)
        lines.append(line)
        if len(lines) >= max_lines:
            break
    return lines


def _window_blob(window: Dict[str, Any]) -> str:
    return "\n".join([
        str(window.get("title") or ""),
        str(window.get("process_name") or ""),
        str(window.get("process_exe") or ""),
        str(window.get("class_name") or ""),
    ])


def _video_score(title: str, text: str, url: str, window: Dict[str, Any] | None = None, category: str = "") -> int:
    blob = "\n".join([title, text[:3000], url, _window_blob(window or {}), str(category or "")]).lower()
    score = 0
    patterns = [
        r"\b(video|watch|player|episode|stream|live|subtitle|caption|duration|playlist|media)\b",
        r"视频|播放|播放器|字幕|弹幕|直播|合集|第\s*\d+\s*[集期]|时长|暂停|倍速|全屏|番剧|电影|电视剧|课程|教程",
        r"\d{1,2}:\d{2}(?::\d{2})?",
    ]
    weights = [3, 3, 1]
    for pat, w in zip(patterns, weights):
        if re.search(pat, blob, re.I):
            score += w
    if re.search(r"/video|/watch|/play|/episode", url, re.I):
        score += 3
    if str(category or "") == "media":
        score += 4
    return score


def _extract_time_hints(text: str) -> List[str]:
    hints = re.findall(r"(?<!\d)(?:\d{1,2}:)?\d{1,2}:\d{2}(?!\d)", str(text or ""))
    return list(dict.fromkeys(hints))[:12]


def extract_search_query_from_title(title: str, url: str = "") -> str:
    raw = str(title or "").strip()
    url = str(url or "").strip()
    # Generic browser search-title patterns. These are not site-specific rules;
    # they only recover the query text from common title/URL shapes.
    patterns = [
        r"^(.+?)\s*[-–—]\s*(?:搜索|Search|Google|Bing|百度|DuckDuckGo)",
        r"^(?:搜索|Search)[:：]\s*(.+)$",
        r"^(.+?)\s*的搜索结果",
        r"^(.+?)\s*搜索",
    ]
    for pat in patterns:
        m = re.search(pat, raw, re.I)
        if m:
            q = re.sub(r"\s+", " ", m.group(1)).strip(" -–—_｜|：:")
            if q and len(q) <= 120:
                return q
    # URL query parameter fallback.
    m = re.search(r"[?&](?:q|query|wd|keyword|search_query)=([^&]+)", url, re.I)
    if m:
        try:
            from urllib.parse import unquote_plus
            return unquote_plus(m.group(1)).strip()[:120]
        except Exception:
            return m.group(1).strip()[:120]
    return ""


def get_active_page_context(config: Dict[str, Any]) -> Dict[str, Any]:
    """Read active page/window context without screenshots.

    This is a generic text-first path. It works for browsers when UIA exposes
    page text, and also gives useful title/process metadata for native apps.
    """
    start = time.perf_counter()
    desktop = get_active_desktop_context(config)
    window = desktop.get("window") if desktop.get("ok") else {}
    acc_cfg = (_screen_cfg(config).get("accessibility", {}) or {})
    acc = read_active_window_accessibility_text(config) if acc_cfg.get("enabled", True) else {"ok": False}
    text = str(acc.get("text") or "") if acc.get("ok") else ""
    title = str((window or {}).get("title") or "")
    page_title = _title_without_browser_suffix(title)
    url = _extract_url(text) or _extract_url(title)
    lines = _extract_lines(text, max_lines=int(_cfg(config).get("max_lines", 80) or 80))
    max_chars = int(_cfg(config).get("max_chars", 8000) or 8000)
    ok = bool(desktop.get("ok")) or bool(acc.get("ok")) or bool(title)
    result = {
        "ok": ok,
        "source": "os_accessibility_first",
        "window": window,
        "category": desktop.get("category") or "unknown",
        "title": title,
        "page_title": page_title,
        "url": url,
        "search_query": extract_search_query_from_title(page_title, url),
        "text": text[:max_chars],
        "lines": lines,
        "accessibility": {"ok": bool(acc.get("ok")), "error": acc.get("error"), "chars": len(text)},
        "desktop": {"ok": bool(desktop.get("ok")), "error": desktop.get("error"), "source": desktop.get("source")},
        "elapsed_ms": round((time.perf_counter() - start) * 1000, 2),
    }
    if not result["ok"]:
        result["error"] = desktop.get("error") or acc.get("error") or "无法读取当前页面上下文。"
    log_event("browser", "active_page_context", {"ok": result.get("ok"), "title": title[:160], "page_title": page_title[:160], "url": url[:200], "chars": len(text), "search_query": result.get("search_query"), "elapsed_ms": result.get("elapsed_ms")}, config)
    return result


def get_active_video_context(config: Dict[str, Any]) -> Dict[str, Any]:
    """Detect and extract media/video context without screenshots.

    For browser video pages this prefers title, URL, visible text, captions and
    timestamps. For native video clients it can still use window title/process
    metadata as a lightweight companion context, then callers may use VLM for
    current-frame understanding.
    """
    start = time.perf_counter()
    page = get_active_page_context(config)
    window = page.get("window") or {}
    title = str(page.get("page_title") or page.get("title") or "")
    text = str(page.get("text") or "")
    url = str(page.get("url") or "")
    category = str(page.get("category") or "unknown")
    score = _video_score(title, text, url, window=window, category=category)
    time_hints = _extract_time_hints(text)
    lines = page.get("lines") or []
    transcript_like = []
    for line in lines:
        if re.search(r"(?<!\d)(?:\d{1,2}:)?\d{1,2}:\d{2}(?!\d)", line) or re.search(r"字幕|caption|transcript|转写|简介|章节|chapter|弹幕", line, re.I):
            transcript_like.append(line)
        if len(transcript_like) >= 50:
            break
    title_context = title or str((window or {}).get("title") or "")
    ok = bool(page.get("ok")) or bool(title_context)
    source = "page_metadata_accessibility_video_context"
    if not text.strip() and title_context:
        source = "window_title_video_context"
    result = {
        "ok": ok,
        "source": source,
        "is_video_like": score >= 3 or category == "media",
        "video_score": score,
        "title": page.get("title") or title_context,
        "page_title": title_context,
        "url": url,
        "search_query": page.get("search_query") or extract_search_query_from_title(title_context, url),
        "window": window,
        "category": category,
        "time_hints": time_hints,
        "transcript_like_lines": transcript_like,
        "visible_text": text,
        "context_lines": lines[:120],
        "summary_hint": _short(" / ".join([x for x in [title_context, url] if x]), 500),
        "recommendation": "已优先读取标题、页面文本、字幕/时间戳等文本上下文；如果要理解当前画面，请使用分析当前窗口。",
        "elapsed_ms": round((time.perf_counter() - start) * 1000, 2),
    }
    if not ok:
        result["error"] = page.get("error") or "无法读取视频页面或窗口标题上下文。"
    log_event("browser", "active_video_context", {"ok": result.get("ok"), "source": source, "title": title_context[:180], "is_video_like": result.get("is_video_like"), "score": score, "chars": len(text), "time_hints": len(time_hints), "elapsed_ms": result.get("elapsed_ms")}, config)
    return result
