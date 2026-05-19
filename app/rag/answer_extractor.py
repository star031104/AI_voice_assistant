from __future__ import annotations

"""Generic candidate-answer extraction from evidence.

The extractor is deliberately domain-neutral.  It does not know about sports,
prices, releases, papers, etc.  It only tries to surface answer-shaped spans
(entity/date/number/yes_no/list/summary) from the top evidence so the final LLM
can verify candidates instead of freely inventing an answer.
"""

import re
from collections import Counter
from typing import Any, Dict, Iterable, List

from app.search.policy import infer_answer_type

_STOP_ENTITIES = {
    "http", "https", "www", "com", "html", "wiki", "wikipedia", "github", "title", "source",
    "search", "result", "official", "news", "open", "api", "docs", "pdf",
    "the", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec", "jan", "feb", "mar", "apr",
}

_DATE_RE = re.compile(r"(\d{4}[年/-]\d{1,2}[月/-]\d{1,2}日?|\d{1,2}[月/-]\d{1,2}日?|\b(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?\s+\d{1,2},?\s+\d{4}\b|\b\d{4}-\d{1,2}-\d{1,2}\b)", re.I)
_NUMBER_RE = re.compile(r"(?<![\w.])(?:\d+(?:\.\d+)?\s*(?:%|分|元|美元|人民币|GB|MB|KB|秒|分钟|小时|天|年|万|亿|km|m|kg|℃|度|points?|score|USD|RMB)?)(?![\w.])", re.I)
_CAP_ENTITY_RE = re.compile(r"\b[A-Z][A-Za-zÀ-ÖØ-öø-ÿ'’.-]+(?:\s+[A-Z][A-Za-zÀ-ÖØ-öø-ÿ'’.-]+){0,4}\b")
_ZH_ENTITY_RE = re.compile(r"[\u4e00-\u9fff]{2,12}(?:公司|大学|学院|研究院|协会|委员会|基金会|平台|模型|系统|工具|框架|项目|版本|公开赛|锦标赛|赛事|组织|团队|选手|作者)?")

def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip()


def _evidence_texts(evidence: Iterable[Dict[str, Any]], limit: int = 8) -> List[str]:
    texts: List[str] = []
    for e in list(evidence or [])[:limit]:
        title = _clean(e.get("title") or "")
        chunk = _clean(e.get("chunk") or "")
        if title or chunk:
            texts.append(f"{title}\n{chunk}"[:3000])
    return texts


def _score_span(span: str, evidence: List[Dict[str, Any]]) -> float:
    s = _clean(span)
    if not s or len(s) < 2:
        return 0.0
    low = s.lower()
    freq = 0
    weighted = 0.0
    domains = set()
    for e in evidence or []:
        hay = f"{e.get('title','')} {e.get('chunk','')}".lower()
        if low in hay:
            freq += 1
            weighted += float(e.get("quality_score", e.get("score", 0.5)) or 0.5)
            if e.get("domain"):
                domains.add(str(e.get("domain")))
    return freq * 0.35 + weighted * 0.35 + min(len(domains), 3) * 0.15


def _collect_entities(texts: List[str]) -> List[str]:
    spans: List[str] = []
    for text in texts:
        for m in _CAP_ENTITY_RE.findall(text):
            item = _clean(m).strip("-—:：,，.。()[]{}")
            if not item:
                continue
            if item.lower() in _STOP_ENTITIES:
                continue
            if re.fullmatch(r"\d+", item):
                continue
            spans.append(item)
        # Chinese entity extraction is intentionally conservative: it keeps
        # medium-length noun-like spans and filters obvious sentence fragments.
        for m in _ZH_ENTITY_RE.findall(text):
            item = _clean(m).strip("-—:：,，.。()[]{}")
            if 2 <= len(item) <= 14 and not re.search(r"(的是|这个|如果|因为|但是|然后|可以|需要|没有|已经)", item):
                spans.append(item)
    return spans


def _collect_dates(texts: List[str]) -> List[str]:
    out: List[str] = []
    for text in texts:
        out.extend([_clean(x) for x in _DATE_RE.findall(text)])
    return out


def _collect_numbers(texts: List[str]) -> List[str]:
    out: List[str] = []
    for text in texts:
        out.extend([_clean(x) for x in _NUMBER_RE.findall(text)])
    return out


def _top_candidates(raw: Iterable[str], evidence: List[Dict[str, Any]], limit: int = 8) -> List[Dict[str, Any]]:
    counts = Counter(_clean(x) for x in raw if _clean(x))
    items: List[Dict[str, Any]] = []
    for value, count in counts.items():
        if len(value) > 120:
            continue
        score = _score_span(value, evidence) + min(count, 4) * 0.08
        if score <= 0:
            continue
        source_ids = []
        domains = []
        for e in evidence or []:
            hay = f"{e.get('title','')} {e.get('chunk','')}".lower()
            if value.lower() in hay:
                if e.get("source_id"):
                    source_ids.append(e.get("source_id"))
                if e.get("domain"):
                    domains.append(e.get("domain"))
        items.append({
            "value": value,
            "score": round(score, 4),
            "mentions": count,
            "sources": list(dict.fromkeys(source_ids))[:5],
            "domains": list(dict.fromkeys(domains))[:5],
        })
    items.sort(key=lambda x: (float(x["score"]), int(x["mentions"])), reverse=True)
    return items[:limit]


def extract_answer_candidates(question: str, evidence: List[Dict[str, Any]], answer_type: str | None = None, limit: int = 8) -> Dict[str, Any]:
    atype = answer_type or infer_answer_type(question)
    texts = _evidence_texts(evidence)
    if not texts:
        return {"answer_type": atype, "candidates": [], "notes": ["no_evidence_text"]}

    raw: List[str] = []
    if atype == "date":
        raw = _collect_dates(texts)
    elif atype == "number":
        raw = _collect_numbers(texts)
    elif atype == "yes_no":
        # Yes/no cannot be safely extracted by regex. Provide the most relevant
        # sentences as candidates for the synthesizer to verify.
        sentences = re.split(r"(?<=[。！？.!?])\s+|[\n\r]+", "\n".join(texts))
        raw = [s for s in map(_clean, sentences) if 15 <= len(s) <= 240][:20]
    elif atype in {"list", "steps", "comparison", "summary", "definition", "diagnosis"}:
        sentences = re.split(r"(?<=[。！？.!?])\s+|[\n\r]+", "\n".join(texts))
        raw = [s for s in map(_clean, sentences) if 20 <= len(s) <= 260][:30]
    else:
        raw = _collect_entities(texts)
        if not raw:
            sentences = re.split(r"(?<=[。！？.!?])\s+|[\n\r]+", "\n".join(texts))
            raw = [s for s in map(_clean, sentences) if 10 <= len(s) <= 180][:15]

    candidates = _top_candidates(raw, evidence, limit=limit)
    return {
        "answer_type": atype,
        "candidates": candidates,
        "candidate_count": len(candidates),
    }
