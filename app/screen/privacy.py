from __future__ import annotations

import re
from typing import Any, Dict

SENSITIVE_PATTERNS = [
    (re.compile(r"(?<!\d)(1[3-9]\d{9})(?!\d)"), "[手机号]"),
    (re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"), "[邮箱]"),
    (re.compile(r"(?<!\d)(\d{15}|\d{17}[0-9Xx])(?!\d)"), "[身份证号]"),
    (re.compile(r"(?<!\d)(\d{12,19})(?!\d)"), "[长数字]"),
]


def redact_sensitive_text(text: str, config: Dict[str, Any] | None = None) -> str:
    """Redact common sensitive tokens from screen text before injecting it into LLM context."""
    cfg = (((config or {}).get("screen", {}) or {}).get("privacy", {}) or {})
    if not cfg.get("redact_sensitive_text", True):
        return str(text or "")
    value = str(text or "")
    for pattern, repl in SENSITIVE_PATTERNS:
        value = pattern.sub(repl, value)
    return value


def truncate_visible_text(text: str, config: Dict[str, Any] | None = None, limit: int | None = None) -> str:
    cfg = (((config or {}).get("screen", {}) or {}).get("privacy", {}) or {})
    max_chars = int(limit or cfg.get("max_visible_text_chars", 3000) or 3000)
    value = str(text or "").strip()
    if len(value) <= max_chars:
        return value
    return value[:max_chars] + "\n...（屏幕文字较长，已截断）"


def privacy_notice(config: Dict[str, Any] | None = None) -> str:
    cfg = (((config or {}).get("screen", {}) or {}).get("privacy", {}) or {})
    if cfg.get("never_auto_send_messages", True):
        return "我只会给回复建议，不会自动发送消息。"
    return ""
