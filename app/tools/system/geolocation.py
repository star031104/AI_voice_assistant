from __future__ import annotations

from typing import Any, Dict

from app.runtime.location_manager import get_current_location, location_display, refresh_location
from app.tools.core.schema import Tool


def geolocation_handler(args: Dict[str, Any], context: Dict[str, Any]) -> Dict[str, Any]:
    config = context.get("config", {}) or {}
    force_refresh = bool(args.get("force_refresh", True))
    try:
        if force_refresh:
            content = refresh_location(config, reason="user_geolocation_request")
            source_state = "refreshed"
        else:
            content, source_state = get_current_location(
                config,
                allow_refresh=True,
                verify_ip_change=True,
                reason="geolocation_tool",
            )
        return {
            "ok": True,
            "tool": "geolocation",
            "content": content,
            "location_state": source_state,
            "summary": f"定位结果：{location_display(content)}；来源：{content.get('source') or content.get('provider') or 'unknown'}。",
        }
    except Exception as exc:
        return {"ok": False, "tool": "geolocation", "error": str(exc), "summary": "无法自动获取当前位置。"}


GEOLOCATION_TOOL = Tool(
    name="geolocation",
    version="1.1.0",
    description=(
        "获取用户当前大致地理位置，并写入 runtime_state.location。"
        "定位顺序：WebUI 浏览器授权定位、Windows 位置服务、IP 多源定位、手动默认城市、缓存位置。"
    ),
    parameters={
        "type": "object",
        "properties": {
            "force_refresh": {"type": "boolean", "description": "是否强制刷新定位，默认 true。"}
        },
        "required": [],
    },
    handler=geolocation_handler,
)
