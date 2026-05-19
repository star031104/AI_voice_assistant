from __future__ import annotations
from typing import Any, Dict


def get_tool_policy(config: Dict[str, Any], tool_name: str) -> Dict[str, Any]:
    return ((config or {}).get("tools", {}) or {}).get(tool_name, {}) or {}


def is_tool_enabled(config: Dict[str, Any], tool_name: str, default: bool = True) -> bool:
    return bool(get_tool_policy(config, tool_name).get("enabled", default))
