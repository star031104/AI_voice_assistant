from __future__ import annotations

import time
from typing import Any, Dict, List

from app.search.models import SearchResult
from app.search.planner import choose_search_mode
from app.search.query_rewrite import rewrite_query_pack
from app.search.plan import build_search_plan

_ALLOWED_MODES = {"auto", "rag", "deep"}


def _normalise_mode(mode: str | None) -> str:
    """Canonicalise search mode.

    The project has one public search entrance now: search().  Historical
    raw-snippet entrances are no longer part of the model-visible API.  If old
    code passes an unknown mode, we safely use auto.
    """
    m = str(mode or "auto").strip().lower()
    return m if m in _ALLOWED_MODES else "auto"


def _ensure_context(context: Dict[str, Any] | None) -> Dict[str, Any]:
    ctx = dict(context or {})
    ctx.setdefault("config", {})
    ctx.setdefault("llm_config", (ctx.get("config") or {}).get("llm", {}) or {})
    ctx.setdefault("rag_config", (ctx.get("config") or {}).get("rag", {}) or {})
    return ctx


def run_rag_search(
    query: str,
    context: Dict[str, Any],
    category: str = "其他",
    entities: List[str] | None = None,
    queries: List[str] | None = None,
    deep: bool = False,
) -> SearchResult:
    """Run the evidence-backed search pipeline.

    Kept as an internal helper for deep_research and tests.  It is not a
    separate user/tool entrance anymore.
    """
    from app.subagents.search_agent import SearchAgent

    ctx = _ensure_context(context)
    data = SearchAgent().run(
        query=query,
        context=ctx,
        category=category,
        entities=entities or [],
        queries=queries,
    ).to_dict()
    mode = "deep" if deep else "rag"
    return SearchResult(
        ok=bool(data.get("ok")),
        mode=mode,
        query=query,
        results=data.get("search_results") or [],
        evidence=data.get("evidence") or [],
        pages=data.get("pages") or [],
        evidence_text=data.get("evidence_text") or "",
        grounded_answer=data.get("grounded_answer") or "",
        evidence_judge=data.get("evidence_judge") or {},
        second_search_used=bool(data.get("second_search_used") or data.get("second_search")),
        search_queries=data.get("queries") or data.get("search_queries") or queries or [query],
        error=data.get("error") or "",
        degraded=bool(data.get("degraded")),
        research_report={"search_plan": data.get("search_plan") or {}, "debug_report": data.get("debug_report") or {}, "activity_trace": data.get("activity_trace") or {}, "citations": data.get("citations") or []},
        elapsed_ms=float(data.get("elapsed_ms") or 0.0),
    )


def run_search(
    query: str,
    context: Dict[str, Any] | None,
    mode: str = "auto",
    category: str = "其他",
    entities: List[str] | None = None,
    queries: List[str] | None = None,
    max_results: int | None = None,
) -> SearchResult:
    """Canonical industrial search entrance.

    Public contract:
    - auto/rag/deep only;
    - always returns evidence-backed payloads intended for summarisation;
    - never returns a raw search-engine summary page as the final product.
    """
    start = time.perf_counter()
    ctx = _ensure_context(context)
    query = str(query or ctx.get("user_text") or "").strip()
    if not query:
        return SearchResult(ok=False, mode="auto", query="", error="缺少 query")

    requested_mode = _normalise_mode(mode)
    selected = choose_search_mode(query, requested_mode, ctx.get("config", {}))

    # max_results remains accepted for old callers, but it only controls the
    # discovery pool size inside this request; it never switches to raw snippets.
    if max_results:
        rag_cfg = dict(ctx.get("rag_config") or {})
        rag_cfg["max_search_results"] = int(max_results)
        ctx["rag_config"] = rag_cfg

    plan_obj = build_search_plan(query, category=category, mode=selected, rag_config=ctx.get("rag_config") or {}, override_queries=queries)
    search_plan = plan_obj.to_dict()
    ctx["search_plan"] = search_plan
    ctx["search_mode"] = selected
    search_queries = list(search_plan.get("first_queries") or queries or rewrite_query_pack(query, category=category, mode=selected)[:3])

    try:
        if selected == "deep":
            from app.search.deep_research import deep_research

            data = deep_research(
                query,
                ctx,
                time_range=str(((ctx.get("config") or {}).get("rag", {}) or {}).get("search", {}).get("time_range", "")),
            )
            return SearchResult(
                ok=bool(data.get("ok")),
                mode="deep",
                query=query,
                results=data.get("results") or [],
                evidence=data.get("evidence") or [],
                pages=data.get("pages") or [],
                evidence_text=data.get("evidence_text") or "",
                grounded_answer=data.get("grounded_answer") or "",
                evidence_judge=data.get("evidence_judge") or {},
                second_search_used=True,
                search_queries=data.get("queries") or search_queries,
                error="; ".join(data.get("errors") or []),
                degraded=False,
                research_report=data,
                elapsed_ms=round((time.perf_counter() - start) * 1000, 2),
            )

        result = run_rag_search(
            query=query,
            context=ctx,
            category=category,
            entities=entities or [],
            queries=search_queries,
            deep=False,
        )
        result.research_report = result.research_report or {}
        result.research_report.setdefault("search_plan", search_plan)
        result.elapsed_ms = result.elapsed_ms or round((time.perf_counter() - start) * 1000, 2)
        return result
    except Exception as exc:
        return SearchResult(
            ok=False,
            mode=selected,
            query=query,
            search_queries=search_queries,
            error=str(exc),
            elapsed_ms=round((time.perf_counter() - start) * 1000, 2),
        )
