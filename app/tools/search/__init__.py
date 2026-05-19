from __future__ import annotations

from typing import Any, Dict, List

from app.search import run_search
from app.tools.core.schema import Tool


def search_handler(args: Dict[str, Any], context: Dict[str, Any]) -> Dict[str, Any]:
    query = str(args.get("query") or args.get("q") or context.get("user_text") or "").strip()
    mode = str(args.get("mode") or "auto")
    category = str(args.get("category") or "其他")
    entities: List[str] = args.get("entities") or []
    queries = args.get("queries") if isinstance(args.get("queries"), list) else None
    max_results = args.get("max_results")
    return run_search(query=query, context=context, mode=mode, category=category, entities=entities, queries=queries, max_results=max_results).to_dict()


SEARCH_TOOL = Tool(
    name="search",
    version="2.3.0",
    group="web",
    description=(
        "统一联网搜索工具。先做 SearchPlan，再用 SearXNG+DDGS 发现网页、HTTP 抓取、正文切块、"
        "BM25+Embedding 粗排、Reranker 精排、证据质量评分、必要时二次搜索，最后生成基于证据的总结。"
        "只支持 auto/rag/deep；没有 raw snippet 出口。普通查证用 rag，复杂调研用 deep。"
    ),
    parameters={
        "type": "object",
        "properties": {
            "query": {"type": "string", "description": "搜索问题或关键词"},
            "mode": {"type": "string", "enum": ["auto", "rag", "deep"], "description": "搜索模式，默认 auto；可选 rag 或 deep"},
            "category": {"type": "string", "description": "问题类别，例如 技术、天气、影视动漫、新闻、其他"},
            "entities": {"type": "array", "description": "核心实体列表"},
            "queries": {"type": "array", "description": "可选，已经改写好的搜索关键词列表"},
            "max_results": {"type": "integer", "description": "最多搜索候选结果数"},
        },
        "required": ["query"],
    },
    handler=search_handler,
    timeout_seconds=240,
    max_retries=0,
    result_max_chars=18000,
)
