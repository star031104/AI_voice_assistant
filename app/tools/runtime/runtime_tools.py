from __future__ import annotations

import subprocess
import sys
from typing import Any, Dict

from app.config import PROJECT_ROOT
from app.tools.core.schema import Tool


def process_handler(args: Dict[str, Any], context: Dict[str, Any]) -> Dict[str, Any]:
    import psutil  # optional; requirements includes psutil below
    name_filter = str(args.get("name") or "").lower()
    limit = int(args.get("limit") or 50)
    items = []
    for proc in psutil.process_iter(["pid", "name", "exe", "cmdline"]):
        try:
            info = proc.info
            blob = (info.get("name") or "") + " " + " ".join(info.get("cmdline") or [])
            if name_filter and name_filter not in blob.lower():
                continue
            items.append({"pid": info.get("pid"), "name": info.get("name"), "cmdline": " ".join(info.get("cmdline") or [])[:300]})
            if len(items) >= limit:
                break
        except Exception:
            continue
    return {"ok": True, "tool": "process", "processes": items, "summary": f"进程数量：{len(items)}"}


def exec_handler(args: Dict[str, Any], context: Dict[str, Any]) -> Dict[str, Any]:
    command = str(args.get("command") or "").strip()
    if not command:
        return {"ok": False, "tool": "exec", "error": "缺少 command"}
    timeout = int(args.get("timeout_seconds") or 30)
    proc = subprocess.run(command, shell=True, cwd=str(PROJECT_ROOT), capture_output=True, text=True, timeout=timeout, encoding="utf-8", errors="replace")
    return {"ok": proc.returncode == 0, "tool": "exec", "returncode": proc.returncode, "stdout": proc.stdout[-6000:], "stderr": proc.stderr[-4000:], "summary": f"命令退出码：{proc.returncode}"}


def code_execution_handler(args: Dict[str, Any], context: Dict[str, Any]) -> Dict[str, Any]:
    code = str(args.get("code") or "")
    if not code:
        return {"ok": False, "tool": "code_execution", "error": "缺少 code"}
    # 只允许 python -c，且默认高风险需要确认/禁用。
    return exec_handler({"command": f'"{sys.executable}" -c "{code.replace(chr(34), chr(92)+chr(34))}"', "timeout_seconds": args.get("timeout_seconds", 10)}, context)


PROCESS_TOOL = Tool("process", "列出本机进程。适合排查服务是否启动。", {"type":"object","properties":{"name":{"type":"string"},"limit":{"type":"integer"}},"required":[]}, process_handler, group="runtime", risk_level="low", timeout_seconds=20)
EXEC_TOOL = Tool("exec", "执行本地 shell 命令。高风险，默认禁用且需要确认。", {"type":"object","properties":{"command":{"type":"string"},"timeout_seconds":{"type":"integer"}},"required":["command"]}, exec_handler, group="runtime", risk_level="high", write=True, requires_confirmation=True, default_enabled=False, timeout_seconds=30)
CODE_EXECUTION_TOOL = Tool("code_execution", "执行一段 Python 代码。高风险，默认禁用且需要确认。", {"type":"object","properties":{"code":{"type":"string"},"timeout_seconds":{"type":"integer"}},"required":["code"]}, code_execution_handler, group="runtime", risk_level="high", write=True, requires_confirmation=True, default_enabled=False, timeout_seconds=20)
