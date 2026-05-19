from __future__ import annotations

from typing import Any, Dict

from app.tools.core.schema import Tool
from app.tools.runtime.runtime_tools import process_handler


def process_checker_handler(args: Dict[str, Any], context: Dict[str, Any]) -> Dict[str, Any]:
    result = process_handler(args, context)
    result["tool"] = "process_checker"
    return result


PROCESS_CHECKER_TOOL = Tool(
    name="process_checker",
    version="1.0.0",
    group="system",
    description="按进程名筛选本机进程，适合排查 GPT-SoVITS、OpenClaw、Python 服务是否在运行。",
    parameters={"type": "object", "properties": {"name": {"type": "string"}, "limit": {"type": "integer"}}, "required": []},
    handler=process_checker_handler,
    risk_level="low",
    timeout_seconds=20,
)
