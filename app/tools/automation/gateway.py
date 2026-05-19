from __future__ import annotations
from typing import Any, Dict
from app.tools.core.schema import Tool
from app.tools.system.port_checker import port_checker_handler

def gateway_handler(args: Dict[str, Any], context: Dict[str, Any]) -> Dict[str, Any]:
    host=str(args.get("host") or "127.0.0.1")
    port=int(args.get("port") or 18789)
    result=port_checker_handler({"host":host,"port":port}, context)
    result["tool"]="gateway"
    result["summary"] = f"OpenClaw/Gateway {host}:{port} " + ("可连接" if result.get("open") else "不可连接")
    return result
GATEWAY_TOOL=Tool("gateway","检查 OpenClaw Gateway 或其他本地网关端口状态。", {"type":"object","properties":{"host":{"type":"string"},"port":{"type":"integer"}},"required":[]}, gateway_handler, group="automation")
