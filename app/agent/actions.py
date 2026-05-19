from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict

from app.utils.json_utils import extract_json


CONTROL_KEYS = {
    "action", "type", "tool", "name", "args", "answer", "topic", "confidence",
    "memory_should_update", "reason",
}


@dataclass
class AgentAction:
    action: str = "final"  # final | tool | plan | subagent
    answer: str = ""
    tool: str = ""
    args: Dict[str, Any] = field(default_factory=dict)
    topic: str = "日常闲聊"
    confidence: float = 0.5
    memory_should_update: bool = False
    reason: str = ""
    raw: Dict[str, Any] = field(default_factory=dict)
    parse_error: str = ""


def _safe_float(value: Any, default: float = 0.5) -> float:
    try:
        return float(value)
    except Exception:
        return default


def _collect_tool_args(data: Dict[str, Any]) -> Dict[str, Any]:
    if isinstance(data.get("args"), dict):
        return data.get("args") or {}
    return {k: v for k, v in data.items() if k not in CONTROL_KEYS}


def parse_agent_action(content: str, default_topic: str = "日常闲聊") -> AgentAction:
    """Parse model output into a safe internal action.

    支持两类格式：
    1. 推荐格式：{"action":"tool","tool":"search","args":{"query":"...","mode":"auto"}}
    2. 兼容旧格式：{"action":"workspace_note","section":"USER","content":"..."}

    重点：只要模型输出的是工具动作 JSON，就绝不能被当作最终自然语言回复朗读。
    """
    raw_text = str(content or "").strip()
    data = extract_json(raw_text)

    if not isinstance(data, dict) or not data:
        return AgentAction(action="final", answer=raw_text, topic=default_topic, raw={})

    raw_action = str(data.get("action") or data.get("type") or "").strip()
    action_lc = raw_action.lower()
    topic = str(data.get("topic") or default_topic or "日常闲聊")

    if action_lc in {"final", "answer", "respond", "reply"}:
        answer = str(data.get("answer") or data.get("content") or data.get("reply") or "").strip()
        return AgentAction(
            action="final",
            answer=answer,
            topic=topic,
            confidence=_safe_float(data.get("confidence"), 0.5),
            memory_should_update=bool(data.get("memory_should_update", False)),
            reason=str(data.get("reason") or ""),
            raw=data,
        )

    if action_lc in {"tool", "tool_call", "call_tool"} or data.get("tool") or data.get("name"):
        tool = str(data.get("tool") or data.get("name") or "").strip()
        return AgentAction(
            action="tool",
            tool=tool,
            args=_collect_tool_args(data),
            topic=topic,
            confidence=_safe_float(data.get("confidence"), 0.5),
            memory_should_update=bool(data.get("memory_should_update", False)),
            reason=str(data.get("reason") or ""),
            raw=data,
        )

    # 兼容：{"action":"workspace_note", "section":"USER", "content":"..."}
    if raw_action and action_lc not in {"plan", "subagent"}:
        return AgentAction(
            action="tool",
            tool=raw_action,
            args=_collect_tool_args(data),
            topic=topic,
            confidence=_safe_float(data.get("confidence"), 0.5),
            memory_should_update=bool(data.get("memory_should_update", False)),
            reason=str(data.get("reason") or ""),
            raw=data,
        )

    if action_lc in {"plan", "subagent"}:
        return AgentAction(
            action=action_lc,
            answer=str(data.get("answer") or "").strip(),
            args=_collect_tool_args(data),
            topic=topic,
            confidence=_safe_float(data.get("confidence"), 0.5),
            memory_should_update=bool(data.get("memory_should_update", False)),
            reason=str(data.get("reason") or ""),
            raw=data,
        )

    # 不认识的 JSON 不应该直接朗读，返回安全自然语言兜底。
    return AgentAction(
        action="final",
        answer=str(data.get("answer") or "我已经处理好了。"),
        topic=topic,
        confidence=_safe_float(data.get("confidence"), 0.5),
        memory_should_update=bool(data.get("memory_should_update", False)),
        reason=str(data.get("reason") or "unknown_json_fallback"),
        raw=data,
    )
