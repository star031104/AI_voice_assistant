from __future__ import annotations

from typing import Any, Dict, Tuple

# OpenClaw-style aliases. Keep model mistakes from turning into hard failures.
TOOL_ALIASES: Dict[str, str] = {
    # location / weather
    "location_manager": "geolocation",
    "current_location": "geolocation",
    "get_location": "geolocation",
    "where_am_i": "geolocation",
    # weather is intentionally not registered as a direct tool; weather is a skill.
    # If the model still calls it, we resolve to search with a weather query.
    "weather": "search",
    "local_weather": "search",
    "get_weather": "search",
    # search
    "search": "search",
    "web_search": "search",
    "rag_search": "search",
    "web": "search",
    "fetch": "web_fetch",
    # memory
    "forget": "memory_delete",
    # filesystem
    "read_file": "read",
    "write_file": "write",
    "edit_file": "edit",
}


def resolve_tool_alias(name: str, args: Dict[str, Any] | None, context: Dict[str, Any] | None = None) -> Tuple[str, Dict[str, Any]]:
    """Resolve tool aliases and normalize args for common model mistakes."""
    original = str(name or "").strip()
    resolved = TOOL_ALIASES.get(original, original)
    cleaned = dict(args or {})
    user_text = str((context or {}).get("user_text") or "")

    if original in {"weather", "local_weather", "get_weather"} and resolved == "search":
        loc = cleaned.get("location") or cleaned.get("city") or ""
        if loc and str(loc).lower() not in {"auto", "local", "here"}:
            cleaned = {"query": f"{loc} 今天 天气", "category": "天气", "mode": "auto"}
        else:
            cleaned = {"query": user_text or "当前位置 今天 天气", "category": "天气", "mode": "auto"}
    elif resolved == "search" and "query" not in cleaned:
        q = cleaned.get("q") or cleaned.get("keyword") or cleaned.get("text") or user_text
        cleaned = {"query": q, **{k:v for k,v in cleaned.items() if k not in {'q','keyword','text'}}}
    return resolved, cleaned
