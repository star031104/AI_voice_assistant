from __future__ import annotations

import time
from typing import Any, Dict, List

from app.config import get_llm_api_key
from app.rag.answer_cache import get_answer_cache, set_answer_cache
from app.rag.answer_grounder import fallback_answer_from_evidence, ground_answer_from_evidence
from app.rag.evidence_engine import build_evidence_pack
from app.rag.evidence_judge import judge_evidence_quality
from app.search.activity_trace import ActivityTrace
from app.search.plan import build_search_plan
from app.search.query_rewrite import rewrite_query_pack
from app.subagents.base import BaseSubAgent, SubAgentResult
from app.utils.logging import log_event, log_exception


def _normalize_judge_for_evidence(judge: Dict[str, Any], evidence: List[Dict[str, Any]]) -> Dict[str, Any]:
    judge = dict(judge or {})
    if len(evidence or []) <= 0:
        judge.update({
            "enough": False,
            "confidence": 0.0,
            "need_more_search": True,
            "conflict": False,
            "reason": judge.get("reason") or "没有检索到可用证据。",
        })
    return judge


def _merge_evidence(first: List[Dict[str, Any]], second: List[Dict[str, Any]], max_chunks: int) -> List[Dict[str, Any]]:
    merged: List[Dict[str, Any]] = []
    seen = set()
    for e in [*(first or []), *(second or [])]:
        key = (e.get("url"), e.get("chunk_index"), str(e.get("chunk", ""))[:80])
        if key in seen:
            continue
        seen.add(key)
        merged.append(dict(e))
    merged.sort(key=lambda x: (
        float(x.get("rank_confidence", 0.0) or 0.0),
        float(x.get("quality_score", 0.0) or 0.0),
        float(x.get("score", 0.0) or 0.0),
    ), reverse=True)
    out = merged[:max_chunks]
    for i, e in enumerate(out, 1):
        e["source_id"] = f"S{i}"
        e["rank"] = i
        e["rank_confidence"] = round(max(0.0, 1.0 - (i - 1) / max(len(out), 1)), 4)
    return out


class SearchAgent(BaseSubAgent):
    name = "search_agent"
    description = "负责联网搜索、证据抽取、证据排序和来源核查。"

    def run(self, query: str, context: Dict[str, Any], category: str = "其他", entities: List[str] | None = None, queries: List[str] | None = None) -> SubAgentResult:
        start = time.perf_counter()
        query = str(query or "").strip()
        if not query:
            return SubAgentResult(False, error="缺少 query")

        config = context["config"]
        llm_config = context["llm_config"]
        rag_config = context["rag_config"]
        entities = entities or []
        trace = ActivityTrace()

        try:
            question = context.get("user_text") or query
            plan = context.get("search_plan")
            if not isinstance(plan, dict):
                plan_obj = build_search_plan(question, category=category, mode=str(context.get("search_mode") or "rag"), rag_config=rag_config, override_queries=queries)
                plan = plan_obj.to_dict()
            first_queries = queries or plan.get("first_queries") or rewrite_query_pack(query, category=category, mode="rag")[:3]
            all_queries = list(dict.fromkeys([*first_queries, *(plan.get("second_queries") or [])]))
            trace.add(
                "plan",
                "生成搜索计划",
                f"答案形态：{plan.get('answer_type') or plan.get('intent')}；首轮 {len(first_queries)} 个 query",
                plan=plan,
            )

            cache_cfg = rag_config.get("answer_cache", {}) or {}
            cache_hit = get_answer_cache(question, str(plan.get("mode") or "rag"), cache_cfg)
            if cache_hit:
                payload = dict(cache_hit)
                payload["from_answer_cache"] = True
                payload.setdefault("elapsed_ms", round((time.perf_counter() - start) * 1000, 2))
                payload.setdefault("activity_trace", trace.to_dict())
                return SubAgentResult(True, payload)

            debug_report: Dict[str, Any] = {"plan": plan, "rounds": [], "activity_trace": trace.to_dict()}
            round1_debug: Dict[str, Any] = {"round": 1, "queries": first_queries}
            evidence_pack = build_evidence_pack(
                question=question,
                queries=first_queries,
                api_key=get_llm_api_key(llm_config),
                rag_config=rag_config,
                debug_report=round1_debug,
            )
            debug_report["rounds"].append(round1_debug)
            top_sources = [
                {
                    "title": x.get("title"),
                    "domain": x.get("domain"),
                    "provider": x.get("provider"),
                    "url": x.get("url") or x.get("href"),
                }
                for x in (evidence_pack.get("search_results") or [])[:6]
                if isinstance(x, dict)
            ]
            trace.add(
                "search",
                "首轮搜索完成",
                f"候选结果 {len(evidence_pack.get('search_results') or [])} 条，抓取页面 {len(evidence_pack.get('pages') or [])} 个，证据 {len(evidence_pack.get('evidence') or [])} 条",
                search=evidence_pack.get("debug_report", {}).get("search", {}),
                sources=top_sources,
            )
            evidence_text = evidence_pack.get("evidence_text", "")
            evidence = evidence_pack.get("evidence", [])
            judge = judge_evidence_quality(
                question=question,
                evidence=evidence,
                evidence_text=evidence_text,
                llm_config=llm_config,
                rag_config=rag_config,
            )
            judge = _normalize_judge_for_evidence(judge, evidence)
            trace.add("judge", "首轮证据判断", judge.get("reason", ""), judge=judge, top_candidates=(judge.get("answer_candidates") or [])[:5])

            second_cfg = rag_config.get("second_search", {}) or {}
            second_used = False
            if second_cfg.get("enabled", True) and judge.get("need_more_search") and int(plan.get("max_rounds") or 2) >= 2:
                extra_queries = list(plan.get("second_queries") or [])
                if not extra_queries:
                    extra_queries = rewrite_query_pack(query, category=category, mode="deep")
                extra_queries = list(dict.fromkeys([x for x in extra_queries if str(x).strip()]))[: int(second_cfg.get("max_extra_queries", 3))]
                if extra_queries:
                    second_used = True
                    log_event("rag", "rag_second_search_started", {"query": query, "extra_queries": extra_queries, "first_judge": judge, "plan": plan}, config)
                    trace.add("repair", "证据不足，执行补充搜索", f"补充 {len(extra_queries)} 个 query", queries=extra_queries, first_judge=judge)
                    round2_debug: Dict[str, Any] = {"round": 2, "queries": extra_queries, "first_judge": judge}
                    second_pack = build_evidence_pack(
                        question=question,
                        queries=extra_queries,
                        api_key=get_llm_api_key(llm_config),
                        rag_config=rag_config,
                        debug_report=round2_debug,
                    )
                    debug_report["rounds"].append(round2_debug)
                    max_chunks = int(rag_config.get("max_chunks", 6))
                    evidence = _merge_evidence(evidence, second_pack.get("evidence", []), max_chunks=max_chunks)
                    from app.rag.ranker import format_evidence_for_prompt
                    evidence_text = format_evidence_for_prompt(evidence)
                    evidence_pack = second_pack | {"evidence": evidence, "evidence_text": evidence_text, "second_search_used": True, "debug_report": debug_report}
                    judge = judge_evidence_quality(
                        question=question,
                        evidence=evidence,
                        evidence_text=evidence_text,
                        llm_config=llm_config,
                        rag_config=rag_config,
                    )
                    judge = _normalize_judge_for_evidence(judge, evidence)
                    trace.add("judge", "补充搜索后证据判断", judge.get("reason", ""), judge=judge, top_candidates=(judge.get("answer_candidates") or [])[:5])

            grounded_answer = ""
            if evidence_text and "暂无可靠证据" not in evidence_text:
                try:
                    grounded_answer = ground_answer_from_evidence(
                        user_question=context.get("user_text") or query,
                        evidence_text=evidence_text,
                        llm_config=llm_config,
                        evidence=evidence,
                        evidence_judge=judge,
                    )
                    trace.add("synthesis", "基于证据生成回答", f"回答长度 {len(grounded_answer)}", confidence=judge.get("confidence"))
                except Exception as synth_exc:
                    grounded_answer = fallback_answer_from_evidence(
                        user_question=context.get("user_text") or query,
                        evidence_text=evidence_text,
                        evidence=evidence,
                        evidence_judge=judge,
                        error=str(synth_exc),
                    )
                    trace.add("synthesis", "本地总结模型超时，已使用证据兜底回答", str(synth_exc)[:240], confidence=judge.get("confidence"))

            debug_report["activity_trace"] = trace.to_dict()
            payload = {
                "query": query,
                "queries": all_queries,
                "search_plan": plan,
                "search_results": evidence_pack.get("search_results") or [],
                "pages": evidence_pack.get("pages") or [],
                "evidence": evidence,
                "evidence_count": len(evidence),
                "evidence_text": evidence_text,
                "grounded_answer": grounded_answer,
                "evidence_judge": judge,
                "second_search_used": second_used,
                "debug_report": evidence_pack.get("debug_report") or debug_report,
                "activity_trace": trace.to_dict(),
                "citations": evidence_pack.get("citations") or [],
                "elapsed_ms": round((time.perf_counter() - start) * 1000, 2),
            }
            if payload.get("grounded_answer") and judge.get("confidence", 0) >= float((rag_config.get("answer_cache") or {}).get("min_confidence_to_cache", 0.55)):
                set_answer_cache(question, str(plan.get("mode") or "rag"), payload, cache_cfg)
            log_event(
                "rag",
                "search_pipeline_finished",
                {
                    "query": query,
                    "queries": all_queries,
                    "search_plan": plan,
                    "evidence_count": len(evidence),
                    "judge": judge,
                    "elapsed_ms": round((time.perf_counter() - start) * 1000, 2),
                },
                config,
            )
            return SubAgentResult(True, payload)
        except Exception as exc:
            log_exception("rag", "search_pipeline_failed", exc, config=config, extra={"query": query, "queries": queries or []})
            return SubAgentResult(False, error=str(exc))
