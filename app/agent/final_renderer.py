from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Tuple


@dataclass
class RenderedReply:
    """Three-layer final output for Agent Runtime.

    reply:
        The complete user-facing text. It can contain a short caution/warning.
    tts_reply:
        The speech-safe text. It should not include debug, evidence scores,
        internal tool metadata, URLs, JSON, or source statistics.
    debug_reply:
        Developer-facing diagnostic information. WebUI/CLI debug panels can show
        this, but it should never be sent to TTS.
    warnings:
        Human-readable warnings separated from the main answer.
    meta:
        Structured evidence/debug metadata for WebUI.
    """

    reply: str
    tts_reply: str
    debug_reply: str = ""
    warnings: List[str] = field(default_factory=list)
    meta: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "reply": self.reply,
            "tts_reply": self.tts_reply,
            "debug_reply": self.debug_reply,
            "warnings": self.warnings,
            "meta": self.meta,
        }


_METADATA_SECTION_PATTERNS = [
    r"\n{1,3}补充说明：.*$",
    r"\n{1,3}证据说明：.*$",
    r"\n{1,3}调试信息：.*$",
    r"\n{1,3}Debug:.*$",
    r"\n{1,3}Reflection:.*$",
]


def strip_non_speech_sections(text: str) -> str:
    """Remove metadata/debug sections that are useful on screen but bad for TTS."""
    cleaned = str(text or "").strip()
    for pattern in _METADATA_SECTION_PATTERNS:
        cleaned = re.sub(pattern, "", cleaned, flags=re.IGNORECASE | re.DOTALL).strip()
    # Also remove standalone evidence-stat sentences if they leaked into the body.
    cleaned = re.sub(r"证据数\s*[：:]\s*\d+[^。\n]*[。\n]?", "", cleaned)
    cleaned = re.sub(r"来源数\s*[：:]\s*\d+[^。\n]*[。\n]?", "", cleaned)
    cleaned = re.sub(r"最高分\s*[：:]\s*[0-9.]+[^。\n]*[。\n]?", "", cleaned)
    cleaned = re.sub(r"confidence\s*[：:]\s*[0-9.]+[^。\n]*[。\n]?", "", cleaned, flags=re.IGNORECASE)
    return cleaned.strip()


def _latest_search_result(tool_results: List[Dict[str, Any]]) -> Dict[str, Any] | None:
    search_items = [
        x for x in tool_results or []
        if x.get("tool") == "search" or "evidence_judge" in x
    ]
    return search_items[-1] if search_items else None


def _extract_evidence_meta(tool_results: List[Dict[str, Any]]) -> Tuple[Dict[str, Any], str]:
    item = _latest_search_result(tool_results)
    if not item:
        return {}, ""

    judge = item.get("evidence_judge") or {}
    evidence_count = int(item.get("evidence_count", 0) or 0)
    source_count = item.get("source_count")
    if source_count is None:
        pages = item.get("pages") or []
        results = item.get("results") or item.get("search_results") or []
        if isinstance(pages, list) and pages:
            source_count = len({p.get("url") or p.get("domain") or str(i) for i, p in enumerate(pages) if isinstance(p, dict)})
        elif isinstance(results, list):
            source_count = len(results)
        else:
            source_count = 0

    enough = bool(judge.get("enough", False)) if judge else evidence_count > 0
    confidence = judge.get("confidence")
    max_score = item.get("max_score") or item.get("top_score")
    reason = judge.get("reason") or ""
    need_more = bool(judge.get("need_more_search", False)) if judge else False
    conflict = bool(judge.get("conflict", False)) if judge else False

    meta = {
        "tool": item.get("tool"),
        "mode": item.get("mode"),
        "evidence_count": evidence_count,
        "source_count": source_count,
        "enough": enough,
        "confidence": confidence,
        "max_score": max_score,
        "need_more_search": need_more,
        "conflict": conflict,
        "reason": reason,
    }

    warning = ""
    # Hard rule: no evidence is never enough for evidence-backed claims.
    if evidence_count <= 0:
        warning = "这次检索没有找到足够可用的证据，相关结论需要保留不确定性。"
        meta["enough"] = False
        meta["confidence"] = 0.0
    elif not enough:
        warning = f"这次检索的证据还不够充分，{reason or '证据质量不足'}，所以以上结论需要保留一定不确定性。"

    return meta, warning


def _has_caution(text: str) -> bool:
    markers = ["补充说明：", "证据不足", "不确定", "无法确认", "需要进一步"]
    return any(m in str(text or "") for m in markers)


def render_final_outputs(answer: str, tool_results: List[Dict[str, Any]] | None = None) -> RenderedReply:
    """Build user-visible, TTS-safe and debug-facing replies.

    This is the canonical renderer for final assistant output. It deliberately
    separates product-facing reply from voice-facing content.
    """
    base_answer = str(answer or "").strip()
    tool_results = tool_results or []

    evidence_meta, evidence_warning = _extract_evidence_meta(tool_results)
    warnings: List[str] = []
    if evidence_warning:
        warnings.append(evidence_warning)

    # If a previous layer already appended a 补充说明, preserve it for the
    # visible reply, but do not send it to TTS.
    reply = base_answer
    if evidence_warning and not _has_caution(reply):
        reply = reply + "\n\n补充说明：" + evidence_warning

    tts_reply = strip_non_speech_sections(reply)
    if not tts_reply:
        tts_reply = strip_non_speech_sections(base_answer) or "我已经把结果整理在屏幕上了，你可以查看详细内容。"

    debug_parts: List[str] = []
    if warnings:
        debug_parts.append("【Warnings】\n" + "\n".join(f"- {w}" for w in warnings))
    if evidence_meta:
        debug_parts.append("【Evidence Meta】\n" + json.dumps(evidence_meta, ensure_ascii=False, indent=2))
    # Add compact latest search raw metadata for WebUI debugging, but keep it short.
    latest = _latest_search_result(tool_results)
    if latest:
        compact = {
            "tool": latest.get("tool"),
            "mode": latest.get("mode"),
            "queries": latest.get("queries") or latest.get("search_queries") or latest.get("query"),
            "summary": latest.get("summary"),
            "degraded": latest.get("degraded"),
            "elapsed_ms": latest.get("elapsed_ms"),
            "effective_policy": latest.get("effective_policy"),
        }
        trace = latest.get("activity_trace") or (latest.get("research_report") or {}).get("activity_trace") or {}
        if trace:
            compact["activity_summary"] = trace.get("summary")
            compact["activity_events"] = [
                {"type": e.get("type"), "title": e.get("title"), "summary": e.get("summary")}
                for e in (trace.get("events") or [])[:12]
                if isinstance(e, dict)
            ]
        debug_parts.append("【Search Debug】\n" + json.dumps({k: v for k, v in compact.items() if v not in [None, "", []]}, ensure_ascii=False, indent=2))

    return RenderedReply(
        reply=reply.strip(),
        tts_reply=tts_reply.strip(),
        debug_reply="\n\n".join(debug_parts).strip(),
        warnings=warnings,
        meta={"evidence": evidence_meta} if evidence_meta else {},
    )
