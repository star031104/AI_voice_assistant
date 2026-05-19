from __future__ import annotations

from typing import Any, Dict, List

from app.clients.llm import chat_with_llm
from app.rag.answer_extractor import extract_answer_candidates
from app.rag.source_quality import agreement_score
from app.search.policy import infer_answer_type
from app.utils.json_utils import extract_json
from app.utils.logging import log_event


def _avg(values: List[float]) -> float:
    return sum(values) / max(len(values), 1)


def _clamp(v: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return max(lo, min(hi, float(v)))


def _direct_support_score(e: Dict[str, Any]) -> float:
    """Domain-neutral support score for one evidence item.

    This avoids using raw reranker logits as a threshold.  It combines source
    quality, content quality, rank confidence and extracted answer candidates.
    """
    quality = float(e.get("quality_score", 0.0) or 0.0)
    content = float(e.get("content_quality", 0.0) or 0.0)
    source = float(e.get("source_quality", 0.0) or 0.0)
    freshness = float(e.get("freshness", 0.5) or 0.5)
    rank_conf = float(e.get("rank_confidence", 0.0) or 0.0)
    candidate_bonus = 0.08 if e.get("answer_candidates") else 0.0
    snippet_penalty = 0.08 if e.get("from_search_snippet") else 0.0
    return _clamp(0.30 * quality + 0.25 * content + 0.18 * source + 0.12 * freshness + 0.15 * rank_conf + candidate_bonus - snippet_penalty)


def detect_conflict_from_candidates(candidates: Dict[str, Any]) -> Dict[str, Any]:
    vals = [str(c.get("value") or "").strip().lower() for c in candidates.get("candidates", [])]
    vals = [v for v in vals if v]
    if len(vals) <= 1:
        return {"conflict": False, "details": []}
    top = candidates.get("candidates", [])[:4]
    # Generic weak conflict signal.  Do not mark conflict when all candidates
    # come from the same source/domain; a single paragraph can mention many
    # entities but that is not evidence conflict.
    all_domains = set()
    all_sources = set()
    for c in top:
        all_domains.update(c.get("domains") or [])
        all_sources.update(c.get("sources") or [])
    if len(all_domains) < 2 and len(all_sources) < 2:
        return {"conflict": False, "details": []}
    if len(top) >= 2:
        s1 = float(top[0].get("score", 0.0) or 0.0)
        s2 = float(top[1].get("score", 0.0) or 0.0)
        if s1 > 0 and s2 / s1 >= 0.88 and str(top[0].get("value")).lower() != str(top[1].get("value")).lower():
            return {
                "conflict": True,
                "details": [
                    {"value": c.get("value"), "score": c.get("score"), "sources": c.get("sources"), "domains": c.get("domains")} for c in top[:4]
                ],
            }
    return {"conflict": False, "details": []}


def heuristic_evidence_judge(question: str, evidence: List[Dict[str, Any]], rag_config: Dict[str, Any]) -> Dict[str, Any]:
    judge_config = rag_config.get("evidence_judge", {}) or {}
    answer_type = infer_answer_type(question)

    if not evidence:
        return {
            "enough": False,
            "confidence": 0.0,
            "need_more_search": True,
            "conflict": False,
            "reason": "没有检索到可用证据。",
            "answer_type": answer_type,
            "metrics": {},
        }

    domains = {str(e.get("domain") or "") for e in evidence if e.get("domain")}
    direct_scores = [_direct_support_score(e) for e in evidence]
    quality_scores = [float(e.get("quality_score", 0.0) or 0.0) for e in evidence]
    content_scores = [float(e.get("content_quality", 0.0) or 0.0) for e in evidence]
    source_scores = [float(e.get("source_quality", 0.0) or 0.0) for e in evidence]
    rank_scores = [float(e.get("rank_confidence", 0.0) or 0.0) for e in evidence]
    scores = [float(e.get("score", 0.0) or 0.0) for e in evidence]

    top_direct = max(direct_scores) if direct_scores else 0.0
    avg_direct = _avg(direct_scores)
    avg_quality = _avg(quality_scores)
    avg_content = _avg(content_scores)
    avg_source = _avg(source_scores)
    avg_rank = _avg(rank_scores)
    top_score = max(scores) if scores else 0.0
    agree = agreement_score(evidence)
    candidates = extract_answer_candidates(question, evidence, answer_type=answer_type, limit=int((rag_config.get("answer_extraction") or {}).get("max_candidates", 8) or 8))
    conflict_info = detect_conflict_from_candidates(candidates)

    # Generic sufficiency logic.  A single high-quality/direct source can be
    # enough for narrow facts; broad/comparison answers need a little more spread.
    narrow = answer_type in {"entity", "date", "number", "yes_no", "definition"}
    min_direct = float(judge_config.get("min_direct_support", 0.50 if narrow else 0.56))
    min_avg_direct = float(judge_config.get("min_avg_direct_support", 0.38))
    min_domains_for_broad = int(judge_config.get("min_distinct_domains_for_broad", 2))
    min_candidates = int(judge_config.get("min_answer_candidates", 1 if narrow else 0))

    has_candidate = int(candidates.get("candidate_count") or 0) >= min_candidates
    single_strong = narrow and top_direct >= min_direct and avg_content >= 0.45 and (avg_source >= 0.45 or len(domains) >= 1)
    multi_support = len(evidence) >= 2 and avg_direct >= min_avg_direct and avg_quality >= 0.42 and avg_content >= 0.35
    broad_support = (not narrow) and len(domains) >= min_domains_for_broad and multi_support
    enough = bool((single_strong or multi_support or broad_support) and not conflict_info.get("conflict") and has_candidate)

    # Confidence is deliberately based on multiple normalized signals, not raw
    # reranker score.  Raw reranker is reported as diagnostics only.
    confidence = _clamp(
        0.24 * top_direct
        + 0.18 * avg_direct
        + 0.16 * avg_quality
        + 0.13 * avg_content
        + 0.10 * avg_source
        + 0.08 * avg_rank
        + 0.07 * agree
        + 0.04 * min(len(domains), 3) / 3
    )
    if conflict_info.get("conflict"):
        confidence *= 0.72
    if not enough and confidence > 0.68:
        confidence = 0.68

    reason = (
        f"答案形态 {answer_type}；证据数 {len(evidence)}，来源数 {len(domains)}，"
        f"最高直接支持 {top_direct:.3f}，平均直接支持 {avg_direct:.3f}，"
        f"平均质量 {avg_quality:.3f}，候选答案 {int(candidates.get('candidate_count') or 0)} 个。"
        + ("证据足以生成带来源回答。" if enough else "证据仍需谨慎或需要补充检索。")
    )

    return {
        "enough": bool(enough),
        "confidence": round(float(confidence), 3),
        "need_more_search": not enough and not conflict_info.get("conflict"),
        "conflict": bool(conflict_info.get("conflict")),
        "conflict_details": conflict_info.get("details") or [],
        "reason": reason,
        "answer_type": answer_type,
        "answer_candidates": candidates.get("candidates", []),
        "metrics": {
            "top_score_raw": round(top_score, 4),
            "top_direct_support": round(top_direct, 4),
            "avg_direct_support": round(avg_direct, 4),
            "avg_quality": round(avg_quality, 4),
            "avg_content": round(avg_content, 4),
            "avg_source": round(avg_source, 4),
            "avg_rank_confidence": round(avg_rank, 4),
            "agreement": round(agree, 4),
            "distinct_domains": len(domains),
            "candidate_count": int(candidates.get("candidate_count") or 0),
        },
    }


def judge_evidence_quality(question: str, evidence: List[Dict[str, Any]], evidence_text: str, llm_config: Dict[str, Any], rag_config: Dict[str, Any]) -> Dict[str, Any]:
    """Evaluate whether RAG evidence is sufficient for an answer.

    默认使用启发式判断。启发式判断只基于通用证据信号，不写死具体领域。
    如果开启 use_llm，会把启发式结果作为参考交给本地 LLM 复核。
    """
    config = rag_config.get("evidence_judge", {}) or {}
    heuristic = heuristic_evidence_judge(question, evidence, rag_config)

    if not config.get("use_llm", False) or not evidence:
        return heuristic

    system_prompt = """
你是 RAG 证据质量评估器。请判断给定证据是否足够回答用户问题。
只输出 JSON，不要解释。
格式：
{
  "enough": true,
  "confidence": 0.82,
  "need_more_search": false,
  "conflict": false,
  "reason": "..."
}
判断标准：证据是否直接回答问题、来源是否可靠、是否存在冲突、是否需要最新信息、是否缺少关键信息。
不要把 reranker 原始分数当作绝对可信度，只把它当排序信号。
""".strip()
    user_prompt = f"用户问题：\n{question}\n\n启发式判断：\n{heuristic}\n\n证据：\n{evidence_text[:7000]}"
    try:
        content = chat_with_llm(
            messages=[{"role": "system", "content": system_prompt}, {"role": "user", "content": user_prompt}],
            llm_config=llm_config,
            temperature=0.0,
            max_tokens=int(config.get("max_tokens", 300)),
            timeout=int(config.get("request_timeout", 60)),
        )
        data = extract_json(content) or {}
        if not isinstance(data, dict):
            return heuristic
        result = dict(heuristic)
        result.update({
            "enough": bool(data.get("enough", heuristic["enough"])),
            "confidence": float(data.get("confidence", heuristic["confidence"])),
            "need_more_search": bool(data.get("need_more_search", not heuristic["enough"])),
            "conflict": bool(data.get("conflict", heuristic.get("conflict", False))),
            "reason": str(data.get("reason") or heuristic["reason"]),
        })
        log_event("rag", "evidence_judged", {"question": question, "judge": result}, None)
        return result
    except Exception:
        return heuristic
