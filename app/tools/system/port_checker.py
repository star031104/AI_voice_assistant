from __future__ import annotations

import socket
from typing import Any, Dict

from app.tools.core.schema import Tool


def port_checker_handler(args: Dict[str, Any], context: Dict[str, Any]) -> Dict[str, Any]:
    host = str(args.get("host") or "127.0.0.1")
    port = int(args.get("port") or 9880)
    timeout = float(args.get("timeout") or 2.0)
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return {"ok": True, "tool": "port_checker", "host": host, "port": port, "open": True, "summary": f"{host}:{port} 可连接"}
    except Exception as exc:
        return {"ok": True, "tool": "port_checker", "host": host, "port": port, "open": False, "error": str(exc), "summary": f"{host}:{port} 不可连接"}


PORT_CHECKER_TOOL = Tool("port_checker", "检查本机或远程端口是否可连接。适合排查 GPT-SoVITS、WebUI、OpenClaw Gateway 等服务。", {"type":"object","properties":{"host":{"type":"string"},"port":{"type":"integer"},"timeout":{"type":"number"}},"required":["port"]}, port_checker_handler, group="system", timeout_seconds=10)
