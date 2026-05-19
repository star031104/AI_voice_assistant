from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List

from app.tools.core.registry import ToolRegistry
from app.utils.logging import log_event


@dataclass
class ToolPhaseResult:
    result: Dict[str, Any]
    requires_confirmation: bool = False
    message: str = ""
    pending_confirmation: Dict[str, Any] | None = None


def run_tool_phase(
    *,
    registry: ToolRegistry,
    tool_name: str,
    args: Dict[str, Any],
    context: Dict[str, Any],
    config: Dict[str, Any],
) -> ToolPhaseResult:
    """Execute one tool call through the registry and normalize confirmation."""
    log_event("tool", "tool_phase_started", {"tool": tool_name, "args": args}, config)
    result = registry.run(tool_name, args or {}, context)
    result["tool"] = result.get("tool") or tool_name
    requires_confirmation = bool(result.get("requires_confirmation"))
    message = result.get("message") or (f"我准备调用 {tool_name}，需要你确认。回复“确认”继续，或回复“取消”。" if requires_confirmation else "")
    return ToolPhaseResult(
        result=result,
        requires_confirmation=requires_confirmation,
        message=message,
        pending_confirmation=result.get("pending_tool") or ({"tool": tool_name, "args": args or {}} if requires_confirmation else None),
    )
