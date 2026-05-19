from __future__ import annotations

"""Evidence object enrichment.

Ranking returns raw chunks.  This module upgrades them into structured evidence
objects with observable metadata that can be judged, traced and rendered.
"""

from datetime import datetime
from typing import Any, Dict, List

from app.rag.answer_extractor import extract_answer_candidates
from app.rag.source_quality import source_kind
from app.search.policy import infer_answer_type


def enrich_evidence_objects(question: str, evidence: List[Dict[str, Any]], rag_config: Dict[str, Any] | None = None) -> List[Dict[str, Any]]:
    rag_config = rag_config or {}
    answer_type = infer_answer_type(question)
    enriched: List[Dict[str, Any]] = []
    for rank, item in enumerate(evidence or [], 1):
        e = dict(item)
        e.setdefault("source_id", f"S{rank}")
        e["rank"] = rank
        e["answer_type"] = answer_type
        e["retrieved_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        e["source_type"] = e.get("source_kind") or source_kind(e.get("domain") or "")
        # Do not treat reranker score as absolute truth.  It is a rank signal.
        e["rank_confidence"] = round(max(0.0, min(1.0, 1.0 - (rank - 1) / max(len(evidence), 1))), 4)
        enriched.append(e)
    candidates = extract_answer_candidates(question, enriched, answer_type=answer_type, limit=int((rag_config.get("answer_extraction") or {}).get("max_candidates", 8) or 8))
    for e in enriched:
        e["answer_candidates"] = [c for c in candidates.get("candidates", []) if e.get("source_id") in (c.get("sources") or [])]
    return enriched


def compact_citations(evidence: List[Dict[str, Any]], limit: int = 8) -> List[Dict[str, Any]]:
    citations: List[Dict[str, Any]] = []
    seen = set()
    for e in evidence or []:
        url = e.get("url") or ""
        if not url or url in seen:
            continue
        seen.add(url)
        citations.append({
            "source_id": e.get("source_id"),
            "title": e.get("title") or e.get("domain") or url,
            "url": url,
            "domain": e.get("domain") or "",
            "source_type": e.get("source_type") or e.get("source_kind") or "web",
        })
        if len(citations) >= limit:
            break
    return citations
