from __future__ import annotations

from datetime import datetime
from typing import Any, Dict

from app.tools.core.schema import Tool


def current_time_handler(args: Dict[str, Any], context: Dict[str, Any]) -> Dict[str, Any]:
    now = datetime.now().astimezone()
    return {
        "ok": True,
        "tool": "current_time",
        "content": {"datetime": now.strftime("%Y-%m-%d %H:%M:%S"), "timezone": str(now.tzinfo), "iso": now.isoformat()},
        "summary": f"当前时间：{now.strftime('%Y-%m-%d %H:%M:%S')}",
    }


CURRENT_TIME_TOOL = Tool(
    name="current_time",
    version="1.0.0",
    description="获取本机当前时间和时区。适合用户问现在几点、今天日期、当前时间。",
    parameters={"type": "object", "properties": {}, "required": []},
    handler=current_time_handler,
)
