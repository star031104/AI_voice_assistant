from __future__ import annotations

import re
from typing import Any, Dict, Iterable, List, Set
from urllib.parse import urlparse

_SEARCH_COMMAND_RE = re.compile(r"^(帮我|请|麻烦你|能不能|可以)?\s*(搜索一下|搜一下|查一下|查询一下|检索一下|搜索|查询|查找|帮我查一?下)\s*", re.I)
_TOKEN_RE = re.compile(r"[\u4e00-\u9fff]{2,}|[a-zA-Z0-9_.+-]+")

# Generic cross-lingual intent terms only.  No topic/event-specific templates.
_GENERIC_TERM_MAP = {
    "官方": "official",
    "官网": "official website",
    "文档": "documentation docs",
    "教程": "tutorial guide",
    "安装": "install",
    "部署": "deployment",
    "配置": "configuration",
    "报错": "error fix",
    "版本": "version release",
    "发布": "release",
    "更新": "update changelog",
    "结果": "result",
    "名单": "list",
    "日期": "date",
    "时间": "time",
    "价格": "price",
    "论文": "paper research",
    "对比": "comparison",
    "区别": "difference",
    "评测": "review",
    "来源": "source",
    "证据": "evidence",
}


def _dedupe(items: Iterable[str], limit: int = 6) -> List[str]:
    out: List[str] = []
    seen: Set[str] = set()
    for item in items:
        q = re.sub(r"\s+", " ", str(item or "").strip())
        if not q:
            continue
        key = q.lower()
        if key in seen:
            continue
        seen.add(key)
        out.append(q)
        if len(out) >= limit:
            break
    return out


def clean_search_query(text: str) -> str:
    raw = str(text or "").strip()
    raw = _SEARCH_COMMAND_RE.sub("", raw).strip()
    return raw or str(text or "").strip()


def _tokens(text: str) -> List[str]:
    return _TOKEN_RE.findall(str(text or ""))


def _year(text: str) -> str:
    m = re.search(r"(20[0-9]{2}|19[0-9]{2})", str(text or ""))
    return m.group(1) if m else ""


def _english_expansion(q: str) -> str:
    parts: List[str] = []
    year = _year(q)
    if year:
        parts.append(year)
    for zh, en in _GENERIC_TERM_MAP.items():
        if zh in q:
            parts.append(en)
    # Preserve obvious Latin entities, model names, repository names and product names.
    parts.extend([t for t in _tokens(q) if re.search(r"[A-Za-z]", t)])
    return " ".join(dict.fromkeys(parts))


def _important_phrase(q: str) -> str:
    phrase = re.sub(r"(是谁|谁是|多少|是什么|怎么样|怎么|如何|请问|帮我|查一下|搜索|查询|最新|当前|目前)", " ", q)
    phrase = re.sub(r"[？?。！!，,：:；;]", " ", phrase)
    phrase = re.sub(r"\s+", " ", phrase).strip()
    if len(phrase) >= 4:
        return f'"{phrase}"'
    return ""


def rewrite_query_pack(query: str, *, category: str = "其他", mode: str = "rag", max_queries: int = 6) -> List[str]:
    """Generic query rewrite for the web-search pipeline.

    It preserves the user entity exactly, adds small source/current variants, and
    avoids topic-specific templates.  SearchPlan decides how many variants to use.
    """
    q = clean_search_query(query)
    low = q.lower()
    queries: List[str] = [q]

    phrase = _important_phrase(q)
    if phrase:
        queries.append(phrase)

    current_or_fact = bool(re.search(r"(20[0-9]{2}|19[0-9]{2}|今天|现在|最新|目前|当前|近期|本届|本赛季|结果|是谁|谁是|哪个|哪位|什么时候|多少|价格|版本|发布|release|latest|current|today|now)", q, re.I))
    if current_or_fact:
        queries.extend([f"{q} latest", f"{q} official", f"{q} source"])

    if re.search(r"(官方|文档|docs?|api|配置|安装|部署|用法|教程|报错|版本|新特性|更新|release|changelog|what.?s new|new features)", low, re.I):
        queries.extend([f"{q} official documentation", f"{q} release notes", f"{q} troubleshooting"])

    if re.search(r"(github|仓库|repo|repository|源码|开源)", low, re.I):
        queries.extend([f"site:github.com {q}", f"{q} GitHub repository"])

    english = _english_expansion(q)
    if english and english.lower() != q.lower():
        queries.append(english)
        if current_or_fact:
            queries.append(f"{english} official source")

    if mode == "deep":
        queries.extend([f"{q} analysis", f"{q} review", f"{q} best practices"])

    return _dedupe(queries, limit=max_queries)


def _host(url: str) -> str:
    try:
        return urlparse(str(url or "")).netloc.lower().removeprefix("www.")
    except Exception:
        return ""


def _source_quality(host: str) -> int:
    official_like = [
        "python.org", "docs.python.org", "peps.python.org", "github.com", "readthedocs.io", "developer.mozilla.org",
        "learn.microsoft.com", "docs.microsoft.com", "huggingface.co", "pytorch.org", "tensorflow.org",
        "wikipedia.org", "arxiv.org", "semantic-scholar.org", "openai.com", "anthropic.com", "qwenlm.github.io",
    ]
    low_quality = ["csdn", "runoob", "jb51", "baijiahao", "zhihu.com/question"]
    score = 0
    if any(host == d or host.endswith("." + d) for d in official_like):
        score += 45
    if any(x in host for x in low_quality):
        score -= 10
    return score


def preferred_domain_score(item: Dict[str, Any], query: str = "") -> int:
    host = _host(item.get("href") or item.get("url") or "")
    title = str(item.get("title") or "").lower()
    body = str(item.get("body") or item.get("snippet") or item.get("description") or "").lower()
    hay = f"{title} {body} {host}"
    q = str(query or "").lower()
    score = _source_quality(host)

    q_tokens = set(_TOKEN_RE.findall(q))
    h_tokens = set(_TOKEN_RE.findall(hay))
    score += min(70, len(q_tokens & h_tokens) * 7)

    year = _year(q)
    if year:
        score += 18 if year in hay else -12
    for token in q_tokens:
        if len(token) >= 4 and token in hay:
            score += 3

    if any(w in q for w in ["官方", "文档", "api", "release", "版本", "source", "official"]):
        if any(w in hay for w in ["official", "documentation", "docs", "release", "changelog", "api", "source"]):
            score += 16
    if any(w in q for w in ["结果", "是谁", "谁是", "多少", "什么时候", "latest", "current"]):
        if any(w in hay for w in ["result", "results", "source", "official", "date", "list", "update"]):
            score += 12
    return score


def rank_search_results(results: List[Dict[str, Any]], query: str = "") -> List[Dict[str, Any]]:
    indexed = list(enumerate(results or []))
    indexed.sort(key=lambda pair: (preferred_domain_score(pair[1], query), -pair[0]), reverse=True)
    return [item for _, item in indexed]
