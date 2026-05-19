from __future__ import annotations

from typing import Any, Dict

from app.tools.core.registry import Tool
from app.workspace.memory import append_workspace_note, read_workspace_file
from app.memory.memory_router import is_sensitive_text


def workspace_read_handler(args: Dict[str, Any], context: Dict[str, Any]) -> Dict[str, Any]:
    file_name = str(args.get("file") or "PROJECT.md").strip()
    max_chars = int(args.get("max_chars") or 3000)
    text = read_workspace_file(context["config"], file_name, max_chars=max_chars)
    return {"ok": True, "file": file_name, "content": text}


def workspace_note_handler(args: Dict[str, Any], context: Dict[str, Any]) -> Dict[str, Any]:
    section = str(args.get("section") or "HISTORY")
    content = str(args.get("content") or "").strip()
    if is_sensitive_text(content):
        return {
            "ok": False,
            "error": "检测到个人敏感信息，workspace_note 拒绝写入。个人信息应进入 memory.json。",
            "tool": "workspace_note",
            "summary": "个人信息没有写入 workspace，应该由长期记忆系统保存。",
        }
    path = append_workspace_note(context["config"], section=section, content=content)
    return {"ok": True, "section": section, "path": str(path), "content": content}


WORKSPACE_READ_TOOL = Tool(
    name="workspace_read",
    description="读取工作区长期记忆文件，例如 USER.md、PROJECT.md、TASKS.md、KNOWLEDGE.md。适合需要项目背景、长期规则、任务列表时使用。",
    parameters={
        "type": "object",
        "properties": {
            "file": {"type": "string", "description": "文件名，例如 PROJECT.md、TASKS.md、KNOWLEDGE.md、USER.md"},
            "max_chars": {"type": "integer", "description": "最多读取字符数"},
        },
        "required": ["file"],
    },
    handler=workspace_read_handler,
)

WORKSPACE_NOTE_TOOL = Tool(
    name="workspace_note",
    description="在用户明确要求保存项目笔记、任务或长期知识时，把内容追加到 workspace。不要保存 QQ、微信、手机号、常住地、私人偏好等用户个人信息；个人信息应进入 memory.json。本工具属于中风险写入操作，默认需要用户确认。",
    parameters={
        "type": "object",
        "properties": {
            "section": {"type": "string", "description": "写入区域：USER、PROJECT、TASKS、KNOWLEDGE、HISTORY"},
            "content": {"type": "string", "description": "要保存的内容"},
        },
        "required": ["section", "content"],
    },
    handler=workspace_note_handler,
    risk_level="medium",
    write=True,
    requires_confirmation=True,
)


from app.tools.workspace.workspace_edit import WORKSPACE_EDIT_TOOL, workspace_edit_handler
