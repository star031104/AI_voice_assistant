from __future__ import annotations

"""Generic source and evidence grading.

The source grader is intentionally broad.  It prefers primary/official-looking
sources, documentation, academic pages and reputable references without needing
hard-coded topic templates.
"""

from datetime import datetime, timezone
import re
from typing import Any, Dict, Iterable, List
from urllib.parse import urlparse

_TOKEN_RE = re.compile(r"[\u4e00-\u9fff]{2,}|[a-zA-Z0-9_.+-]+")

PRIMARY_DOMAIN_HINTS = [
    "official", "docs", "developer", "api", "support", "help", "download", "releases", "changelog",
]
DOC_DOMAINS = {"readthedocs.io", "docs.github.com", "developer.mozilla.org", "learn.microsoft.com", "docs.python.org"}
REFERENCE_DOMAINS = {"wikipedia.org", "wikimedia.org"}
ACADEMIC_DOMAINS = {"arxiv.org", "semanticscholar.org", "semantic-scholar.org", "scholar.google.com", "aclanthology.org", "doi.org"}
CODE_DOMAINS = {"github.com", "gitlab.com", "bitbucket.org"}
KNOWN_PRIMARY_DOMAINS = {
    "python.org", "github.com", "pytorch.org", "tensorflow.org", "huggingface.co", "openai.com",
    "anthropic.com", "microsoft.com", "google.com", "apple.com", "mozilla.org", "w3.org",
}
LOW_QUALITY_HINTS = ["baijiahao", "toutiao", "csdn", "jb51", "runoob", "copyprogramming", "blog.csdn"]


def domain_of(url: str) -> str:
    try:
        return urlparse(str(url or "")).netloc.lower().removeprefix("www.")
    except Exception:
        return ""


def _domain_matches(domain: str, candidates: Iterable[str]) -> bool:
    return any(domain == d or domain.endswith("." + d) for d in candidates)


def source_kind(domain: str) -> str:
    d = str(domain or "").lower().removeprefix("www.")
    if _domain_matches(d, DOC_DOMAINS) or any(h in d for h in ["docs.", "developer.", "api."]):
        return "docs"
    if _domain_matches(d, ACADEMIC_DOMAINS) or d.endswith(".edu"):
        return "academic"
    if _domain_matches(d, CODE_DOMAINS):
        return "code"
    if _domain_matches(d, REFERENCE_DOMAINS):
        return "reference"
    if _domain_matches(d, KNOWN_PRIMARY_DOMAINS) or d.endswith(".gov") or d.endswith(".org"):
        return "primary"
    if any(x in d for x in LOW_QUALITY_HINTS):
        return "weak"
    return "web"


def source_score(url_or_domain: str) -> float:
    domain = domain_of(url_or_domain) or str(url_or_domain or "").lower().removeprefix("www.")
    kind = source_kind(domain)
    return {
        "docs": 0.92,
        "academic": 0.86,
        "code": 0.82,
        "primary": 0.78,
        "reference": 0.68,
        "weak": 0.28,
        "web": 0.50,
    }.get(kind, 0.50)


def tokens(text: str) -> set[str]:
    return {t.lower() for t in _TOKEN_RE.findall(str(text or "").lower()) if len(t) >= 2}


def content_score(question: str, title: str, chunk: str) -> float:
    q_tokens = tokens(question)
    hay = f"{title}\n{chunk}".lower()
    h_tokens = tokens(hay)
    if not q_tokens or not h_tokens:
        return 0.0
    overlap = len(q_tokens & h_tokens) / max(1, min(len(q_tokens), 12))
    score = min(1.0, overlap)

    # Generic answerability signals: not a topic template; these terms indicate
    # a page contains an answer, date, result, source, docs, or update.
    q = str(question or "").lower()
    if re.search(r"(是谁|谁是|哪个|多少|什么时候|是否|结果|日期|版本|价格|latest|current|result|source|official|release)", q, re.I):
        if re.search(r"(official|source|result|date|updated|release|changelog|published|announced|according to|显示|来源|结果|日期|发布|更新|官方)", hay, re.I):
            score = min(1.0, score + 0.16)

    year_match = re.search(r"(20\d{2}|19\d{2})", q)
    if year_match:
        score += 0.16 if year_match.group(1) in hay else -0.18
    return max(0.0, min(1.0, score))


def freshness_score(question: str, published: str = "", url: str = "", title: str = "", chunk: str = "") -> float:
    q = str(question or "")
    need_fresh = bool(re.search(r"(今天|现在|最新|目前|当前|近期|实时|20\d{2}|价格|版本|结果|状态|release|latest|current|today|now|price|status)", q, re.I))
    if not need_fresh:
        return 0.5
    hay = " ".join([published, url, title, chunk[:400]])
    q_year = re.search(r"(20\d{2}|19\d{2})", q)
    if q_year:
        return 1.0 if q_year.group(1) in hay else 0.15
    m = re.search(r"(20\d{2})[-/年.](\d{1,2})", hay)
    if m:
        try:
            year = int(m.group(1))
            now = datetime.now(timezone.utc).year
            return 0.9 if year >= now - 1 else 0.35
        except Exception:
            pass
    return 0.45


def grade_evidence_item(question: str, item: Dict[str, Any]) -> Dict[str, Any]:
    url = str(item.get("url") or "")
    domain = str(item.get("domain") or domain_of(url))
    title = str(item.get("title") or "")
    chunk = str(item.get("chunk") or "")
    source = source_score(domain or url)
    content = content_score(question, title, chunk)
    fresh = freshness_score(question, str(item.get("published") or ""), url=url, title=title, chunk=chunk)
    snippet_penalty = 0.08 if item.get("from_search_snippet") else 0.0
    quality = max(0.0, min(1.0, 0.36 * source + 0.44 * content + 0.20 * fresh - snippet_penalty))
    return {
        "source_kind": source_kind(domain),
        "source_quality": round(source, 4),
        "content_quality": round(content, 4),
        "freshness": round(fresh, 4),
        "quality_score": round(quality, 4),
    }


def agreement_score(evidence: List[Dict[str, Any]]) -> float:
    domains = {str(e.get("domain") or "") for e in evidence if e.get("domain")}
    if len(evidence) <= 1:
        return 0.30
    if len(domains) >= 2:
        return min(1.0, 0.45 + 0.18 * min(len(domains), 4))
    return 0.42
