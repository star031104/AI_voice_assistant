from __future__ import annotations

from typing import Any, Dict

from app.runtime.diagnostics import run_startup_diagnostics
from app.tools.core.schema import Tool


def healthcheck_handler(args: Dict[str, Any], context: Dict[str, Any]) -> Dict[str, Any]:
    network = bool(args.get("network", False))
    report = run_startup_diagnostics(context["config"], network=network)
    items = [item.__dict__ for item in report.items]
    level = "ERROR" if report.has_errors else ("WARN" if any(i["level"] == "WARN" for i in items) else "OK")
    return {"ok": not report.has_errors, "tool": "healthcheck", "level": level, "items": items, "summary": f"自检完成：{level}"}


HEALTHCHECK_TOOL = Tool("healthcheck", "运行项目启动自检，检查配置、TTS 服务、参考音频、工具权限、可选网络 API。", {"type":"object","properties":{"network":{"type":"boolean","description":"是否检查 LLM/Embedding/Rerank 网络接口"}},"required":[]}, healthcheck_handler, group="system", timeout_seconds=60)
