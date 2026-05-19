from __future__ import annotations

from typing import Any, Dict, List

from app.rag.chunker import chunk_text
from app.rag.evidence import compact_citations, enrich_evidence_objects
from app.rag.page_cache import get_page_cache, set_page_cache
from app.rag.ranker import format_evidence_for_prompt, rank_evidence_hybrid
from app.rag.web_search import web_search_many
from app.rag.webpage_fetcher import fetch_webpage
from app.rag.source_quality import source_kind, source_score
from app.search.query_rewrite import rank_search_results


def _snippet_page(item: Dict[str, Any], fetch_config: Dict[str, Any]) -> Dict[str, Any]:
    title = str(item.get("title") or "").strip()
    body = str(item.get("body") or item.get("snippet") or "").strip()
    text = "\n".join(x for x in [f"标题：{title}" if title else "", f"摘要：{body}" if body else ""] if x).strip()
    max_chars = int(fetch_config.get("max_text_chars", 24000) or 24000)
    return {
        "ok": bool(text),
        "url": item.get("href") or item.get("url") or "",
        "domain": item.get("domain") or "",
        "title": title,
        "text": text[:max_chars],
        "error": "page_fetch_failed_used_search_snippet",
        "from_search_snippet": True,
        "fetch_mode": "search_snippet",
    }


def build_evidence_pack(question: str, queries: List[str], api_key: str, rag_config: Dict[str, Any], debug_report: Dict[str, Any] | None = None) -> Dict[str, Any]:
    max_search_results = int(rag_config.get("max_search_results", 12))
    max_pages = int(rag_config.get("max_pages", 5))
    max_chunks = int(rag_config.get("max_chunks", 6))
    max_results_per_query = int(rag_config.get("max_results_per_query", 5))
    allow_snippet_fallback = bool(rag_config.get("allow_snippet_fallback", True))

    chunk_config = rag_config.get("chunk", {}) or {}
    fetch_config = rag_config.get("fetch", {}) or {}
    cache_config = rag_config.get("page_cache", {}) or {}
    min_text_chars = int(fetch_config.get("min_text_chars", 120))

    debug_report = debug_report if debug_report is not None else {}
    debug_report.setdefault("fetch", [])
    debug_report.setdefault("discarded_pages", [])
    debug_report.setdefault("evidence_quality", {})

    search_debug: Dict[str, Any] = {}
    search_results = web_search_many(
        queries=queries,
        max_results_per_query=max_results_per_query,
        total_limit=max_search_results,
        search_config=rag_config.get("search", {}) or {},
        original_query=question,
        debug_report=search_debug,
    )
    debug_report["search"] = search_debug
    search_results = rank_search_results(search_results, query=question)

    pages: List[Dict[str, Any]] = []
    for item in search_results[:max_pages]:
        url = item.get("href", "") or item.get("url", "")
        page: Dict[str, Any] | None = None

        if url:
            cached_page = get_page_cache(url, cache_config)
            if cached_page:
                page = {
                    "ok": True,
                    "url": cached_page.get("url", url),
                    "domain": cached_page.get("domain", ""),
                    "title": cached_page.get("title", ""),
                    "text": cached_page.get("text", ""),
                    "error": "",
                    "fetch_mode": cached_page.get("fetch_mode", "cache"),
                }
                debug_report["fetch"].append({"url": url, "ok": True, "mode": "cache", "chars": len(page.get("text", ""))})
            else:
                page = fetch_webpage(url, fetch_config)
                debug_report["fetch"].append({"url": url, "ok": bool(page.get("ok")), "mode": page.get("fetch_mode", "http"), "chars": len(page.get("text", "")), "error": page.get("error", "")})
                if page.get("ok") and len(page.get("text", "")) >= min_text_chars:
                    set_page_cache(url, page, cache_config)

        if not page or not page.get("ok") or len(page.get("text", "")) < min_text_chars:
            if allow_snippet_fallback:
                page = _snippet_page(item, fetch_config)
            else:
                page = page or {"ok": False, "error": "no_page"}

        if not page.get("ok") or len(page.get("text", "")) < int(chunk_config.get("min_chunk_chars", 45)):
            debug_report["discarded_pages"].append({"url": url, "reason": page.get("error") or "too_short", "chars": len(page.get("text", ""))})
            continue

        page["search_title"] = item.get("title", "")
        page["search_body"] = item.get("body", "")
        page["search_provider"] = item.get("provider", "")
        page["search_published"] = item.get("published", "")
        domain = page.get("domain") or item.get("domain", "")
        page["source_quality_meta"] = {
            "source_kind": source_kind(domain),
            "source_quality": round(source_score(domain), 4),
            "provider": item.get("provider", ""),
        }
        page["chunks"] = chunk_text(page["text"], chunk_config=chunk_config)
        pages.append(page)

    if not pages:
        evidence: List[Dict[str, Any]] = []
    else:
        evidence = rank_evidence_hybrid(question=question, pages=pages, api_key=api_key, rag_config=rag_config, top_k=max_chunks)
        evidence = enrich_evidence_objects(question, evidence, rag_config)

    debug_report["evidence_quality"] = {
        "evidence_count": len(evidence),
        "top_sources": [
            {
                "source_id": e.get("source_id"),
                "domain": e.get("domain"),
                "score": e.get("score"),
                "rank_confidence": e.get("rank_confidence"),
                "quality_score": e.get("quality_score"),
                "source_type": e.get("source_type"),
                "answer_candidates": e.get("answer_candidates", [])[:3],
            }
            for e in evidence[:8]
        ],
    }

    return {
        "question": question,
        "queries": queries,
        "search_results": search_results,
        "pages": pages,
        "evidence": evidence,
        "evidence_text": format_evidence_for_prompt(evidence),
        "citations": compact_citations(evidence),
        "debug_report": debug_report,
    }
