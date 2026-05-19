from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict

from app.config import get_data_dir
from app.session.manager import format_session_state_for_prompt, get_recent_messages
from app.tools.core.schema import Tool


def session_context_handler(args: Dict[str, Any], context: Dict[str, Any]) -> Dict[str, Any]:
    topic = str(args.get("topic") or context.get("topic") or "日常闲聊")
    return {"ok": True, "tool":"session_context", "topic": topic, "recent_messages": get_recent_messages(context["config"], topic), "topic_summary": format_session_state_for_prompt(context["config"], topic)}


def _sessions_dir(config):
    return get_data_dir(config) / "sessions"


def sessions_list_handler(args: Dict[str, Any], context: Dict[str, Any]) -> Dict[str, Any]:
    base = _sessions_dir(context["config"])
    items=[]
    if base.exists():
        for p in base.iterdir():
            if p.is_dir(): items.append({"topic": p.name, "path": str(p)})
    return {"ok": True, "tool":"sessions_list", "sessions": items, "summary": f"会话主题数量：{len(items)}"}


def sessions_history_handler(args: Dict[str, Any], context: Dict[str, Any]) -> Dict[str, Any]:
    topic = str(args.get("topic") or context.get("topic") or "日常闲聊")
    limit = int(args.get("limit") or 20)
    messages = get_recent_messages(context["config"], topic)[-limit:]
    return {"ok": True, "tool":"sessions_history", "topic": topic, "messages": messages, "summary": f"读取 {len(messages)} 条会话历史"}


def session_status_handler(args: Dict[str, Any], context: Dict[str, Any]) -> Dict[str, Any]:
    return {"ok": True, "tool":"session_status", "topic": context.get("topic"), "plan": str(context.get("plan") or ""), "tool_results_count": len(context.get("tool_results") or []), "summary": "当前会话状态已读取"}


def session_search_handler(args: Dict[str, Any], context: Dict[str, Any]) -> Dict[str, Any]:
    query = str(args.get("query") or "").lower()
    base = _sessions_dir(context["config"])
    hits=[]
    if base.exists() and query:
        for p in base.rglob("*.json"):
            try:
                text=p.read_text(encoding="utf-8", errors="ignore")
                if query in text.lower(): hits.append({"file": str(p), "preview": text[:500]})
            except Exception: pass
    return {"ok": True, "tool":"session_search", "query": query, "hits": hits[:20], "summary": f"会话搜索命中：{len(hits)}"}

SESSION_CONTEXT_TOOL = Tool("session_context", "读取指定话题的最近对话和话题摘要。", {"type":"object","properties":{"topic":{"type":"string"}},"required":["topic"]}, session_context_handler, group="sessions")
SESSIONS_LIST_TOOL = Tool("sessions_list", "列出本地会话主题。", {"type":"object","properties":{},"required":[]}, sessions_list_handler, group="sessions")
SESSIONS_HISTORY_TOOL = Tool("sessions_history", "读取指定主题的会话历史。", {"type":"object","properties":{"topic":{"type":"string"},"limit":{"type":"integer"}},"required":[]}, sessions_history_handler, group="sessions")
SESSION_STATUS_TOOL = Tool("session_status", "查看当前 Agent 会话状态、话题、计划和工具结果数量。", {"type":"object","properties":{},"required":[]}, session_status_handler, group="sessions")
SESSION_SEARCH_TOOL = Tool("session_search", "搜索本地会话历史。", {"type":"object","properties":{"query":{"type":"string"}},"required":["query"]}, session_search_handler, group="sessions")
