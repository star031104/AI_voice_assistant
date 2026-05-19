from __future__ import annotations

from typing import Any, Dict

from app.rag.webpage_fetcher import fetch_webpage
from app.tools.core.schema import Tool


def web_fetch_handler(args: Dict[str, Any], context: Dict[str, Any]) -> Dict[str, Any]:
    url = str(args.get("url") or "").strip()
    if not url:
        return {"ok": False, "tool": "web_fetch", "error": "缺少 url"}
    max_chars = int(args.get("max_chars") or 8000)
    rag_config = (context.get("rag_config") or (context.get("config") or {}).get("rag") or {}) if isinstance(context, dict) else {}
    fetch_config = dict((rag_config or {}).get("fetch", {}) or {})
    if args.get("timeout"):
        fetch_config["request_timeout"] = int(args.get("timeout"))
    page = fetch_webpage(url, fetch_config)
    text = str(page.get("text") or "")[:max_chars]
    return {
        "ok": bool(page.get("ok")),
        "tool": "web_fetch",
        "url": page.get("url") or url,
        "domain": page.get("domain", ""),
        "title": page.get("title", ""),
        "content": text,
        "fetch_mode": page.get("fetch_mode", "http"),
        "error": page.get("error", ""),
        "summary": (page.get("title") or url)[:120],
    }


WEB_FETCH_TOOL = Tool(
    name="web_fetch",
    version="2.0.0",
    group="web",
    description=(
        "轻量 HTTP 网页抓取工具。只执行普通 HTTP 请求和正文抽取，不启动浏览器、不执行 JavaScript。"
        "用户直接给 URL 时使用；普通联网问答优先使用 search。"
    ),
    parameters={
        "type": "object",
        "properties": {
            "url": {"type": "string", "description": "要抓取的网页 URL"},
            "max_chars": {"type": "integer", "description": "返回正文最大字符数，默认 8000"},
            "timeout": {"type": "integer", "description": "可选 HTTP 超时时间秒数"},
        },
        "required": ["url"],
    },
    handler=web_fetch_handler,
    timeout_seconds=60,
    result_max_chars=10000,
)
