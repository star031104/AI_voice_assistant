from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List

from app.workspace.memory import append_workspace_note, ensure_workspace_memory_files, read_workspace_file
from app.workspace.loader import get_workspace_dir
from app.utils.logging import log_event, log_exception


def select_workspace_files(user_text: str, base_files: List[str] | None = None) -> List[str]:
    text = str(user_text or "").lower()
    files = list(base_files or ["SOUL.md", "USER.md"])
    def add(name: str) -> None:
        if name not in files:
            files.append(name)
    if any(k in text for k in ["项目", "代码", "部署", "架构", "github", "重构", "gpt-sovits", "openclaw"]):
        add("PROJECT.md"); add("KNOWLEDGE.md")
    if any(k in text for k in ["任务", "计划", "继续", "博客", "文档", "产物", "导出"]):
        add("TASKS.md"); add("PROJECT.md")
    if any(k in text for k in ["记住", "偏好", "我的", "用户", "常住", "联系方式"]):
        add("USER.md")
    return files


def build_workspace_context(config: Dict[str, Any], user_text: str, max_chars_per_file: int = 1800) -> str:
    ensure_workspace_memory_files(config)
    parts: List[str] = []
    for name in select_workspace_files(user_text):
        text = read_workspace_file(config, name, max_chars=max_chars_per_file).strip()
        if text:
            parts.append(f"# Workspace Context: {name}\n{text}")
    return "\n\n".join(parts)



def _contains_private_info(text: str) -> bool:
    private_markers = ["微信", "QQ", "手机号", "电话", "常住地", "住址", "身份证", "密码", "token", "api_key", "API Key"]
    return any(k.lower() in str(text or "").lower() for k in private_markers)


def _tools_signature(tool_results: List[Dict[str, Any]] | None) -> str:
    tools = [str(r.get("tool") or "") for r in (tool_results or []) if r.get("tool")]
    if not tools:
        return "无"
    out: List[str] = []
    for t in tools:
        if t not in out:
            out.append(t)
    return " → ".join(out[:10])

def update_workspace_after_turn(config: Dict[str, Any], *, user_text: str, reply: str, tool_results: List[Dict[str, Any]] | None = None, task_id: str = "") -> Dict[str, Any]:
    """Lightweight active workspace maintenance.

    Does not write private/contact information. It only appends project/task/knowledge
    notes when the user explicitly works on project-like tasks or task artifacts.
    """
    workspace_cfg = config.get("workspace", {}) or {}
    if not workspace_cfg.get("auto_maintain", True):
        return {"updated": False, "reason": "workspace.auto_maintain=false"}
    if not workspace_cfg.get("enable_write", False):
        return {"updated": False, "reason": "workspace.enable_write=false"}

    text = f"{user_text}\n{reply}"
    if _contains_private_info(text):
        return {"updated": False, "reason": "contains_private_info"}

    section = "HISTORY"
    if any(k in user_text.lower() for k in ["项目", "代码", "部署", "架构", "github", "重构", "gpt-sovits", "openclaw", "目录", "入口"]):
        section = "PROJECT"
    elif any(k in user_text for k in ["任务", "计划", "继续", "博客", "文档", "产物", "完成", "暂停"]):
        section = "TASKS"
    elif any(k in user_text for k in ["总结", "知识", "经验", "记录", "报错", "修复", "解决", "配置"]):
        section = "KNOWLEDGE"
    else:
        return {"updated": False, "reason": "not_workspace_relevant"}

    tool_summaries = []
    for r in (tool_results or [])[:5]:
        tool_summaries.append({"tool": r.get("tool"), "ok": r.get("ok"), "summary": r.get("summary")})
    note = (
        f"用户请求：{user_text}\n\n"
        f"助手结果摘要：{reply[:800]}\n\n"
        f"关联任务：{task_id or '无'}\n\n"
        f"工具摘要：{json.dumps(tool_summaries, ensure_ascii=False)}\n\n"
        f"行动路径：{_tools_signature(tool_results)}"
    )
    try:
        path = append_workspace_note(config, section, note)
        log_event("agent", "workspace_auto_updated", {"section": section, "path": str(path)}, config)
        return {"updated": True, "section": section, "path": str(path)}
    except Exception as exc:
        log_exception("agent", "workspace_auto_update_failed", exc, config=config)
        return {"updated": False, "reason": str(exc)}


def summarize_task_artifacts_into_workspace(config: Dict[str, Any], task_id: str, artifacts: List[Dict[str, Any]] | None = None) -> Dict[str, Any]:
    if not task_id:
        return {"updated": False, "reason": "missing_task_id"}
    content = f"任务 {task_id} 产物已更新。\n\n" + json.dumps(artifacts or [], ensure_ascii=False, indent=2)[:1500]
    try:
        path = append_workspace_note(config, "TASKS", content)
        return {"updated": True, "path": str(path)}
    except Exception as exc:
        return {"updated": False, "reason": str(exc)}


def maybe_update_workspace_faq(config: Dict[str, Any], *, user_text: str, reply: str) -> Dict[str, Any]:
    """Add repeated/useful Q&A patterns to KNOWLEDGE without storing private data."""
    if not ((config.get("workspace", {}) or {}).get("auto_maintain", True)):
        return {"updated": False, "reason": "workspace.auto_maintain=false"}
    text = f"{user_text}\n{reply}"
    if _contains_private_info(text):
        return {"updated": False, "reason": "contains_private_info"}
    if not any(k in user_text for k in ["为什么", "怎么", "如何", "报错", "部署", "配置", "修复", "优化"]):
        return {"updated": False, "reason": "not_faq_like"}
    note = (
        f"### FAQ：{user_text[:80]}\n\n"
        f"答复摘要：{reply[:700]}\n\n"
        f"记录时间：{datetime.now().isoformat(timespec='seconds')}\n"
    )
    try:
        path = append_workspace_note(config, "KNOWLEDGE", note)
        return {"updated": True, "path": str(path), "section": "KNOWLEDGE"}
    except Exception as exc:
        return {"updated": False, "reason": str(exc)}

def maintain_workspace_after_task(config: Dict[str, Any], *, task_id: str, goal: str, status: str, artifacts: List[Dict[str, Any]] | None = None) -> Dict[str, Any]:
    """Persist task outcomes into TASKS/KNOWLEDGE so Workspace becomes active memory."""
    if not task_id:
        return {"updated": False, "reason": "missing_task_id"}
    content = (
        f"任务ID：{task_id}\n"
        f"目标：{goal}\n"
        f"状态：{status}\n"
        f"产物：{json.dumps(artifacts or [], ensure_ascii=False, indent=2)[:1200]}\n"
        f"更新时间：{datetime.now().isoformat(timespec='seconds')}"
    )
    try:
        path = append_workspace_note(config, "TASKS", content)
        return {"updated": True, "path": str(path), "section": "TASKS"}
    except Exception as exc:
        return {"updated": False, "reason": str(exc)}



def sync_action_experience_to_workspace(config: Dict[str, Any], *, user_text: str, reply: str, tool_results: List[Dict[str, Any]] | None = None, success: bool = True) -> Dict[str, Any]:
    """Promote useful successful tool paths into KNOWLEDGE.

    This bridges Action Memory and Workspace Intelligence: Action Memory is the
    machine-readable operation log, while KNOWLEDGE.md is the human-readable
    long-term playbook. Private info is filtered out.
    """
    if not ((config.get("workspace", {}) or {}).get("auto_maintain", True)):
        return {"updated": False, "reason": "workspace.auto_maintain=false"}
    text = f"{user_text}\n{reply}"
    if _contains_private_info(text):
        return {"updated": False, "reason": "contains_private_info"}
    tools = _tools_signature(tool_results)
    if tools == "无" or not success:
        return {"updated": False, "reason": "no_successful_tool_path"}
    if not any(k in user_text for k in ["部署", "报错", "修复", "项目", "代码", "调研", "博客", "文档", "优化", "重构", "分析"]):
        return {"updated": False, "reason": "not_action_knowledge"}
    note = (
        f"### 行动经验：{user_text[:80]}\n\n"
        f"成功工具路径：{tools}\n\n"
        f"结果摘要：{reply[:700]}\n\n"
        f"记录时间：{datetime.now().isoformat(timespec='seconds')}\n"
    )
    try:
        path = append_workspace_note(config, "KNOWLEDGE", note)
        return {"updated": True, "path": str(path), "section": "KNOWLEDGE"}
    except Exception as exc:
        return {"updated": False, "reason": str(exc)}
