from __future__ import annotations

import re
from collections import Counter, defaultdict
from typing import Any, Dict, List
from urllib.parse import urlparse


def _domain(url: str) -> str:
    try:
        return urlparse(url).netloc.lower().replace("www.", "")
    except Exception:
        return ""


def source_grade(url: str, title: str = "") -> Dict[str, Any]:
    d = _domain(url)
    title_l = str(title or "").lower()
    score = 0.45
    label = "normal"
    reasons: List[str] = []
    if any(d.endswith(x) for x in ["github.com", "docs.github.com", "python.org", "pytorch.org", "huggingface.co", "openai.com", "anthropic.com"]):
        score += 0.35
        label = "authoritative"
        reasons.append("官方/源码/技术文档来源")
    if any(x in d for x in ["wikipedia.org", "readthedocs.io", "arxiv.org", "acm.org", "ieee.org"]):
        score += 0.25
        label = "reference"
        reasons.append("百科/论文/文档来源")
    if any(x in d for x in ["blog", "medium.com", "csdn", "zhihu"]):
        score -= 0.05
        reasons.append("社区/博客来源，需交叉验证")
    if any(x in title_l for x in ["广告", "推广", "sponsored"]):
        score -= 0.2
        reasons.append("可能含推广内容")
    score = max(0.0, min(1.0, score))
    return {"domain": d, "score": round(score, 3), "label": label, "reasons": reasons}


def build_research_queries(question: str, time_range: str = "") -> List[str]:
    q = str(question or "").strip()
    suffix = f" {time_range}" if time_range else ""
    candidates = [
        q,
        f"{q} 官方 文档 来源{suffix}",
        f"{q} 原理 解释 实现{suffix}",
        f"{q} 对比 优缺点 问题 争议{suffix}",
        f"{q} 最新 2026 资料{suffix}" if any(k in q for k in ["最新", "现在", "版本", "新闻"]) else f"{q} 可靠来源 交叉验证{suffix}",
    ]
    if any(k.lower() in q.lower() for k in ["github", "仓库", "源码", "openclaw", "tool 架构", "tools 架构"]):
        candidates.extend([
            f"{q} GitHub repository README source code",
            f"{q} tool registry schema runtime permissions",
            f"{q} skills tools workflow architecture docs",
        ])
    out: List[str] = []
    for item in candidates:
        item = re.sub(r"\s+", " ", item).strip()
        if item and item not in out:
            out.append(item)
    return out[:5]



def build_supplement_queries(question: str, evidence: List[Dict[str, Any]], source_layers: Dict[str, List[Dict[str, Any]]] | None = None) -> List[str]:
    """Build follow-up queries when first-pass evidence is weak."""
    q = str(question or "").strip()
    layers = source_layers or {}
    queries: List[str] = []
    if not layers.get("official"):
        queries.append(f"{q} official documentation source")
        queries.append(f"{q} 官方 文档 资料")
    if not layers.get("paper_reference") and any(k in q for k in ["论文", "研究", "算法", "评估", "对比"]):
        queries.append(f"{q} paper arxiv benchmark")
        queries.append(f"{q} 论文 实验 评测")
    if len(evidence) < 4:
        queries.append(f"{q} reliable source analysis")
        queries.append(f"{q} 可靠来源 交叉验证")
    # Preserve order and deduplicate.
    out: List[str] = []
    for item in queries:
        item = re.sub(r"\s+", " ", item).strip()
        if item and item not in out:
            out.append(item)
    return out[:4]


def conclusion_confidence(*, evidence_count: int, avg_source: float, domain_count: int, conflict: bool, fact_count: int) -> float:
    score = 0.25
    score += min(0.25, evidence_count * 0.035)
    score += min(0.25, domain_count * 0.06)
    score += min(0.2, avg_source * 0.2)
    score += min(0.1, fact_count * 0.02)
    if conflict:
        score -= 0.18
    return round(max(0.05, min(0.95, score)), 3)

def analyze_conflicts(evidence: List[Dict[str, Any]]) -> Dict[str, Any]:
    text = "\n".join(str(e.get("chunk") or e.get("snippet") or e.get("body") or "") for e in evidence[:12])
    conflict_markers = ["但是", "然而", "争议", "不一致", "相反", "不同", "否认", "无法确认", "不确定"]
    has_conflict = any(k in text for k in conflict_markers)
    domains = [_domain(e.get("url", "")) for e in evidence if e.get("url")]
    domain_counts = Counter([d for d in domains if d])
    return {
        "conflict": has_conflict,
        "reason": "证据中出现冲突/不确定性标记" if has_conflict else "未发现明显冲突标记",
        "domain_count": len(domain_counts),
        "top_domains": domain_counts.most_common(8),
    }


def build_citations(evidence: List[Dict[str, Any]], max_items: int = 8) -> List[Dict[str, Any]]:
    cites = []
    seen = set()
    for idx, e in enumerate(evidence, 1):
        url = e.get("url") or ""
        if not url or url in seen:
            continue
        seen.add(url)
        grade = source_grade(url, e.get("title", ""))
        cites.append({
            "id": f"R{len(cites)+1}",
            "title": e.get("title") or _domain(url),
            "url": url,
            "domain": grade["domain"],
            "source_score": grade["score"],
            "source_label": grade["label"],
            "snippet": (e.get("chunk") or e.get("body") or "")[:300],
        })
        if len(cites) >= max_items:
            break
    return cites


def build_fact_table(evidence: List[Dict[str, Any]], max_items: int = 8) -> List[Dict[str, Any]]:
    facts: List[Dict[str, Any]] = []
    seen = set()
    for e in evidence[:max_items * 2]:
        text = str(e.get("chunk") or e.get("body") or e.get("snippet") or "").strip()
        if not text:
            continue
        sentence = re.split(r"(?<=[。！？!?；;])", text)[0].strip()[:220]
        if not sentence or sentence in seen:
            continue
        seen.add(sentence)
        grade = e.get("source_grade") or source_grade(e.get("url", ""), e.get("title", ""))
        facts.append({
            "claim": sentence,
            "source": e.get("url"),
            "domain": grade.get("domain"),
            "source_label": grade.get("label"),
            "source_score": grade.get("score"),
        })
        if len(facts) >= max_items:
            break
    return facts


def build_viewpoint_contrast(evidence: List[Dict[str, Any]]) -> Dict[str, Any]:
    positive, caution, neutral = [], [], []
    caution_words = ["但是", "然而", "风险", "问题", "缺点", "限制", "不建议", "争议", "失败", "无法"]
    positive_words = ["优势", "推荐", "支持", "成功", "可以", "适合", "有效", "提升"]
    for e in evidence[:12]:
        text = str(e.get("chunk") or e.get("body") or e.get("snippet") or "")[:260]
        item = {"text": text, "url": e.get("url"), "domain": _domain(e.get("url", ""))}
        if any(w in text for w in caution_words):
            caution.append(item)
        elif any(w in text for w in positive_words):
            positive.append(item)
        else:
            neutral.append(item)
    return {"supporting": positive[:4], "cautionary": caution[:4], "neutral": neutral[:4]}


def classify_source_layers(evidence: List[Dict[str, Any]]) -> Dict[str, List[Dict[str, Any]]]:
    layers = {"official": [], "paper_reference": [], "community_blog": [], "other": []}
    for e in evidence[:20]:
        grade = e.get("source_grade") or source_grade(e.get("url", ""), e.get("title", ""))
        item = {"title": e.get("title"), "url": e.get("url"), "domain": grade.get("domain"), "score": grade.get("score")}
        label = grade.get("label")
        domain = grade.get("domain") or ""
        if label == "authoritative" or any(x in domain for x in ["github.com", "docs.", "openai.com", "anthropic.com", "python.org"]):
            layers["official"].append(item)
        elif label == "reference" or any(x in domain for x in ["arxiv.org", "ieee.org", "acm.org", "wikipedia.org"]):
            layers["paper_reference"].append(item)
        elif any(x in domain for x in ["blog", "medium.com", "csdn", "zhihu"]):
            layers["community_blog"].append(item)
        else:
            layers["other"].append(item)
    return {k: v[:6] for k, v in layers.items()}


def format_citation_text(citations: List[Dict[str, Any]]) -> str:
    lines = []
    for c in citations:
        lines.append(f"[{c.get('id')}] {c.get('title')} - {c.get('domain')} - {c.get('url')}")
    return "\n".join(lines)


def deep_research(question: str, context: Dict[str, Any], time_range: str = "") -> Dict[str, Any]:
    """Multi-query research on top of the existing SearchAgent/RAG stack."""
    from app.search.engine import run_rag_search

    queries = build_research_queries(question, time_range=time_range)
    all_evidence: List[Dict[str, Any]] = []
    all_results: List[Dict[str, Any]] = []
    all_pages: List[Dict[str, Any]] = []
    grounded_answers: List[str] = []
    judges: List[Dict[str, Any]] = []
    errors: List[str] = []

    for q in queries:
        try:
            res = run_rag_search(q, context, category="deep_research", queries=[q], deep=True)
            data = res.to_dict()
            all_results.extend(data.get("results") or [])
            all_pages.extend(data.get("pages") or [])
            all_evidence.extend(data.get("evidence") or [])
            if data.get("grounded_answer"):
                grounded_answers.append(data.get("grounded_answer"))
            if data.get("evidence_judge"):
                judges.append(data.get("evidence_judge"))
        except Exception as exc:
            errors.append(f"{q}: {exc}")

    # Deduplicate evidence by URL + chunk_index / text prefix.
    dedup: List[Dict[str, Any]] = []
    seen = set()
    for e in all_evidence:
        key = (e.get("url"), e.get("chunk_index"), str(e.get("chunk") or "")[:80])
        if key in seen:
            continue
        seen.add(key)
        e = dict(e)
        e["source_grade"] = source_grade(e.get("url", ""), e.get("title", ""))
        dedup.append(e)
    dedup.sort(key=lambda x: (float((x.get("source_grade") or {}).get("score", 0)), float(x.get("score", 0) or 0)), reverse=True)

    conflict = analyze_conflicts(dedup)
    citations = build_citations(dedup)
    avg_source = round(sum((e.get("source_grade") or {}).get("score", 0) for e in dedup[:10]) / max(1, min(10, len(dedup))), 3) if dedup else 0.0
    enough = len(dedup) >= 3 and conflict.get("domain_count", 0) >= 2
    uncertainty = []
    if len(dedup) < 3:
        uncertainty.append("有效证据数量较少")
    if conflict.get("conflict"):
        uncertainty.append("不同来源之间可能存在冲突")
    if avg_source < 0.5:
        uncertainty.append("来源权威性一般")
    source_layers = classify_source_layers(dedup)

    # Multi-round supplement: if first pass lacks evidence, official sources or domains,
    # run a small second pass with targeted queries. This keeps deep research bounded
    # while making it meaningfully stronger than plain multi-query RAG.
    research_rounds = [{"round": 1, "queries": queries, "evidence_count": len(dedup)}]
    supplement_enabled = bool(((context.get("config", {}) or {}).get("search", {}) or {}).get("deep_supplement", True))
    if supplement_enabled and (len(dedup) < 4 or conflict.get("domain_count", 0) < 2 or not source_layers.get("official")):
        extra_queries = build_supplement_queries(question, dedup, source_layers)
        extra_evidence: List[Dict[str, Any]] = []
        for q in extra_queries:
            try:
                res = run_rag_search(q, context, category="deep_research_supplement", queries=[q], deep=True)
                data = res.to_dict()
                all_results.extend(data.get("results") or [])
                all_pages.extend(data.get("pages") or [])
                extra_evidence.extend(data.get("evidence") or [])
                if data.get("grounded_answer"):
                    grounded_answers.append(data.get("grounded_answer"))
                if data.get("evidence_judge"):
                    judges.append(data.get("evidence_judge"))
            except Exception as exc:
                errors.append(f"supplement {q}: {exc}")
        for e in extra_evidence:
            key = (e.get("url"), e.get("chunk_index"), str(e.get("chunk") or "")[:80])
            if key in seen:
                continue
            seen.add(key)
            e = dict(e)
            e["source_grade"] = source_grade(e.get("url", ""), e.get("title", ""))
            dedup.append(e)
        dedup.sort(key=lambda x: (float((x.get("source_grade") or {}).get("score", 0)), float(x.get("score", 0) or 0)), reverse=True)
        conflict = analyze_conflicts(dedup)
        citations = build_citations(dedup)
        avg_source = round(sum((e.get("source_grade") or {}).get("score", 0) for e in dedup[:10]) / max(1, min(10, len(dedup))), 3) if dedup else 0.0
        source_layers = classify_source_layers(dedup)
        research_rounds.append({"round": 2, "queries": extra_queries, "evidence_count": len(dedup), "added_evidence": len(extra_evidence)})

    fact_table = build_fact_table(dedup)
    viewpoint_contrast = build_viewpoint_contrast(dedup)
    citation_text = format_citation_text(citations)
    confidence = conclusion_confidence(
        evidence_count=len(dedup),
        avg_source=avg_source,
        domain_count=int(conflict.get("domain_count", 0) or 0),
        conflict=bool(conflict.get("conflict")),
        fact_count=len(fact_table),
    )

    return {
        "ok": bool(dedup or all_results),
        "tool": "search",
        "mode": "deep",
        "query": question,
        "queries": queries,
        "results": all_results,
        "search_results": all_results,
        "pages": all_pages,
        "evidence": dedup[:12],
        "evidence_count": len(dedup),
        "grounded_answer": "\n\n".join(grounded_answers[:3]),
        "source_grading": {"average_top_source_score": avg_source, "citations": citations, "layers": source_layers},
        "source_layers": source_layers,
        "fact_table": fact_table,
        "viewpoint_contrast": viewpoint_contrast,
        "formatted_citations": citation_text,
        "conflict_analysis": conflict,
        "cross_check": {"domains": conflict.get("top_domains", []), "multi_source": conflict.get("domain_count", 0) >= 2, "fact_count": len(fact_table)},
        "evidence_judge": {
            "enough": enough,
            "confidence": confidence,
            "need_more_search": not enough,
            "conflict": conflict.get("conflict"),
            "reason": "；".join(uncertainty) if uncertainty else "多来源证据基本充分",
        },
        "uncertainty": uncertainty,
        "citations": citations,
        "research_rounds": research_rounds,
        "conclusion_confidence": confidence,
        "errors": errors,
        "summary": f"深度研究完成：查询 {len(queries)} 组，证据 {len(dedup)} 条，来源域名 {conflict.get('domain_count', 0)} 个。",
    }
