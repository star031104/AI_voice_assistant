from __future__ import annotations
from typing import Any, Dict

from app.tools.core.schema import Tool
from app.tools.fs.files import edit_handler


def workspace_edit_handler(args: Dict[str, Any], context: Dict[str, Any]) -> Dict[str, Any]:
    result = edit_handler(args, context)
    result["tool"] = "workspace_edit"
    return result


WORKSPACE_EDIT_TOOL = Tool(
    name="workspace_edit",
    description="编辑 workspace/ 或 data/tasks/ 等安全工作区内的文本文件。适合修改项目笔记、任务文档或知识库内容；默认需要确认。",
    parameters={
        "type": "object",
        "properties": {
            "path": {"type": "string", "description": "要编辑的文件路径，例如 workspace/PROJECT.md"},
            "old_text": {"type": "string", "description": "要被替换的原文"},
            "new_text": {"type": "string", "description": "替换后的新文本"},
        },
        "required": ["path", "old_text", "new_text"],
    },
    handler=workspace_edit_handler,
    group="workspace",
    risk_level="medium",
    write=True,
    requires_confirmation=True,
)
