from __future__ import annotations

"""Generic search planning for the canonical agent search tool.

The planner outputs answer shape and source preference rather than topic-specific
rules.  It keeps the first round small and uses a repair round only when evidence
is weak.
"""

from dataclasses import dataclass, field
import re
from typing import Any, Dict, Iterable, List

from app.search.policy import decide_search_policy
from app.search.query_rewrite import clean_search_query, rewrite_query_pack


@dataclass
class SearchPlan:
    original_query: str
    cleaned_query: str
    mode: str = "rag"
    intent: str = "general"
    answer_type: str = "summary"
    need_freshness: bool = False
    preferred_sources: List[str] = field(default_factory=list)
    first_queries: List[str] = field(default_factory=list)
    second_queries: List[str] = field(default_factory=list)
    max_rounds: int = 1
    max_results: int | None = None
    max_pages: int | None = None
    notes: List[str] = field(default_factory=list)

    @property
    def all_queries(self) -> List[str]:
        return _dedupe([*self.first_queries, *self.second_queries], limit=32)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "original_query": self.original_query,
            "cleaned_query": self.cleaned_query,
            "mode": self.mode,
            "intent": self.intent,
            "answer_type": self.answer_type,
            "need_freshness": self.need_freshness,
            "preferred_sources": self.preferred_sources,
            "first_queries": self.first_queries,
            "second_queries": self.second_queries,
            "max_rounds": self.max_rounds,
            "max_results": self.max_results,
            "max_pages": self.max_pages,
            "notes": self.notes,
        }


def _dedupe(items: Iterable[str], limit: int = 8) -> List[str]:
    out: List[str] = []
    seen: set[str] = set()
    for item in items:
        text = re.sub(r"\s+", " ", str(item or "").strip())
        if not text:
            continue
        key = text.lower()
        if key in seen:
            continue
        seen.add(key)
        out.append(text)
        if len(out) >= limit:
            break
    return out


def infer_search_intent(query: str, category: str = "其他") -> str:
    decision = decide_search_policy(query)
    atype = decision.answer_type
    q = str(query or "").lower()
    if atype in {"entity", "date", "number", "yes_no"}:
        return "fact"
    if atype in {"steps", "diagnosis"}:
        if re.search(r"(api|docs?|github|代码|源码|安装|部署|配置|报错|error|exception|release)", q, re.I):
            return "technical"
        return "howto"
    if atype == "comparison":
        return "compare"
    if re.search(r"(论文|arxiv|doi|paper|academic|研究|数据集|benchmark)", q, re.I):
        return "academic"
    return "general"


def _source_queries(base: str, preferred_sources: List[str]) -> List[str]:
    """Generic source-directed query variants.

    These are source classes, not topic templates.  They work for software,
    events, products, policies, papers and general facts.
    """
    qs: List[str] = []
    if "official" in preferred_sources or "documentation" in preferred_sources:
        qs.extend([f"{base} official", f"{base} 官方", f"{base} source"])
    if "code_repository" in preferred_sources:
        qs.extend([f"site:github.com {base}", f"{base} GitHub"])
    if "academic" in preferred_sources:
        qs.extend([f"{base} arxiv", f"{base} paper", f"{base} doi"])
    if "news" in preferred_sources:
        qs.extend([f"{base} latest", f"{base} news"])
    if "reference" in preferred_sources:
        qs.extend([f"{base} reference", f"{base} wiki"])
    return qs


def build_search_plan(
    query: str,
    *,
    category: str = "其他",
    mode: str = "rag",
    rag_config: Dict[str, Any] | None = None,
    override_queries: List[str] | None = None,
) -> SearchPlan:
    rag_config = rag_config or {}
    planning_cfg = rag_config.get("planning", {}) or {}
    cleaned = clean_search_query(query)
    policy = decide_search_policy(cleaned)
    intent = infer_search_intent(cleaned, category=category)
    answer_type = policy.answer_type
    preferred_sources = policy.preferred_source_types

    first_limit = int(planning_cfg.get("first_round_queries", 3) or 3)
    second_limit = int(planning_cfg.get("second_round_queries", 3) or 3)
    max_rewrite_queries = max(first_limit + second_limit + 2, 6)

    if override_queries:
        candidates = _dedupe(override_queries, limit=max_rewrite_queries)
    else:
        candidates = rewrite_query_pack(cleaned, category=category, mode=mode, max_queries=max_rewrite_queries)

    source_candidates = _source_queries(cleaned, preferred_sources)
    # Always keep exact user wording first; then add one source-directed query;
    # more source/current variants are reserved for repair round.
    candidates = _dedupe([cleaned, *source_candidates[:1], *candidates, *source_candidates[1:]], limit=max_rewrite_queries + 4)

    first = _dedupe(candidates, limit=first_limit)
    second = _dedupe([q for q in candidates if q not in first], limit=second_limit)

    deep = str(mode or "rag").lower() == "deep" or policy.complexity == "deep"
    max_rounds = int(planning_cfg.get("max_rounds_deep" if deep else "max_rounds", 2) or 2)

    plan = SearchPlan(
        original_query=query,
        cleaned_query=cleaned,
        mode="deep" if deep else "rag",
        intent=intent,
        answer_type=answer_type,
        need_freshness=policy.freshness_required,
        preferred_sources=preferred_sources,
        first_queries=first,
        second_queries=second,
        max_rounds=max_rounds,
        max_results=int(rag_config.get("max_search_results", 12) or 12),
        max_pages=int(rag_config.get("max_pages", 5) or 5),
    )
    plan.notes.extend([policy.reason, f"answer_type:{answer_type}"])
    if len(first) <= 3:
        plan.notes.append("first_round_limited_for_speed")
    if policy.freshness_required:
        plan.notes.append("freshness_sensitive")
    return plan
