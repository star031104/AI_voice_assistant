from __future__ import annotations

"""OpenClaw-style lightweight web search provider layer.

This module only discovers candidate URLs.  It does not fetch pages, execute
JavaScript, render a browser, or ask the LLM to answer.  The downstream RAG
pipeline is responsible for HTTP fetching, chunking, hybrid ranking and final
answer generation.

Design goals:
- only two project providers: SearXNG and DDGS;
- cache each provider/query result for 15 minutes by default;
- use circuit breaking so a broken SearXNG engine does not stall every query;
- keep request parameters minimal and generic for better SearXNG compatibility;
- return normalised title/url/snippet/domain/provider records.
"""

import hashlib
import re
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any, Dict, Iterable, List, Set, Tuple
from urllib.parse import urlparse, urlunparse, parse_qsl, urlencode

import requests

try:
    from ddgs import DDGS
except Exception:  # ddgs is optional if SearXNG is always available.
    DDGS = None  # type: ignore[assignment]

_TOKEN_RE = re.compile(r"[\u4e00-\u9fff]{2,}|[a-zA-Z0-9_.+-]+")
_ALLOWED_PROVIDERS = {"searxng", "ddgs"}
_SEARCH_CACHE: Dict[str, Tuple[float, List[Dict[str, Any]]]] = {}
_PROVIDER_BLOCK_UNTIL: Dict[str, float] = {}
_PROVIDER_FAILS: Dict[str, int] = {}


class ProviderTemporarilyDisabled(RuntimeError):
    pass


def clear_search_runtime_state() -> None:
    """Clear in-memory caches and provider breaker state, mainly for tests."""
    _SEARCH_CACHE.clear()
    _PROVIDER_BLOCK_UNTIL.clear()
    _PROVIDER_FAILS.clear()


def _now() -> float:
    return time.time()


def _compact(text: str, limit: int = 500) -> str:
    text = re.sub(r"\s+", " ", str(text or "")).strip()
    return text[:limit]


def _domain(url: str) -> str:
    try:
        return urlparse(url).netloc.lower().removeprefix("www.")
    except Exception:
        return ""


def _clean_url(url: str) -> str:
    raw = str(url or "").strip()
    if not raw:
        return ""
    try:
        p = urlparse(raw)
        if p.scheme not in {"http", "https"} or not p.netloc:
            return raw
        # Drop common tracking params but preserve functional query params.
        drop_prefixes = ("utm_",)
        drop_names = {"fbclid", "gclid", "mc_cid", "mc_eid", "spm", "from", "ref"}
        query = [(k, v) for k, v in parse_qsl(p.query, keep_blank_values=True) if not k.lower().startswith(drop_prefixes) and k.lower() not in drop_names]
        return urlunparse((p.scheme, p.netloc.lower(), p.path or "/", "", urlencode(query, doseq=True), ""))
    except Exception:
        return raw


def _tokens(text: str) -> Set[str]:
    return {t.lower() for t in _TOKEN_RE.findall(str(text or "").lower()) if len(t) >= 2}


def _year(text: str) -> str:
    m = re.search(r"(20[0-9]{2}|19[0-9]{2})", str(text or ""))
    return m.group(1) if m else ""


def _enabled_providers(search_config: Dict[str, Any]) -> List[str]:
    providers = search_config.get("providers") or search_config.get("provider") or ["searxng", "ddgs"]
    if isinstance(providers, str):
        providers = [x.strip() for x in providers.split(",") if x.strip()]
    out: List[str] = []
    for p in providers:
        name = str(p or "").lower().strip()
        # Hard gate: the project-level provider layer only supports SearXNG and DDGS.
        if name in {"searx", "searxng"}:
            name = "searxng"
        elif name in {"ddgs", "duckduckgo", "duckduckgo_search"}:
            name = "ddgs"
        else:
            continue
        if name not in out:
            out.append(name)
    return out or ["searxng", "ddgs"]


def _cache_key(provider: str, query: str, max_results: int, search_config: Dict[str, Any]) -> str:
    stable = {
        "provider": provider,
        "q": query,
        "n": max_results,
        "searxng_url": search_config.get("searxng_url") or search_config.get("url") or "",
        "language": search_config.get("language") or "",
        "region": search_config.get("ddgs_region") or search_config.get("region") or "",
        "time_range": search_config.get("time_range") or search_config.get("timelimit") or "",
        "backend": search_config.get("ddgs_backend") or search_config.get("backend") or "",
        "categories": search_config.get("categories") or "",
    }
    raw = repr(sorted(stable.items())).encode("utf-8")
    return hashlib.sha1(raw).hexdigest()


def _from_cache(provider: str, query: str, max_results: int, search_config: Dict[str, Any]) -> List[Dict[str, Any]] | None:
    ttl = int(search_config.get("cache_ttl_seconds") or search_config.get("cache_ttl") or 900)
    if ttl <= 0:
        return None
    key = _cache_key(provider, query, max_results, search_config)
    hit = _SEARCH_CACHE.get(key)
    if not hit:
        return None
    created, payload = hit
    if _now() - created > ttl:
        _SEARCH_CACHE.pop(key, None)
        return None
    return [dict(x) for x in payload]


def _save_cache(provider: str, query: str, max_results: int, search_config: Dict[str, Any], payload: List[Dict[str, Any]]) -> None:
    ttl = int(search_config.get("cache_ttl_seconds") or search_config.get("cache_ttl") or 900)
    if ttl <= 0:
        return
    key = _cache_key(provider, query, max_results, search_config)
    _SEARCH_CACHE[key] = (_now(), [dict(x) for x in payload])
    # Very small LRU-ish cleanup to avoid unbounded growth in always-on mode.
    max_entries = int(search_config.get("cache_max_entries") or 256)
    if len(_SEARCH_CACHE) > max_entries:
        oldest = sorted(_SEARCH_CACHE.items(), key=lambda kv: kv[1][0])[: max(1, len(_SEARCH_CACHE) - max_entries)]
        for k, _ in oldest:
            _SEARCH_CACHE.pop(k, None)


def _provider_blocked(provider: str) -> bool:
    until = _PROVIDER_BLOCK_UNTIL.get(provider, 0)
    return until > _now()


def _record_provider_success(provider: str) -> None:
    _PROVIDER_FAILS[provider] = 0
    _PROVIDER_BLOCK_UNTIL.pop(provider, None)


def _record_provider_failure(provider: str, search_config: Dict[str, Any]) -> None:
    threshold = int(search_config.get("provider_failure_threshold") or 1)
    cooldown = int(search_config.get("provider_cooldown_seconds") or 90)
    _PROVIDER_FAILS[provider] = _PROVIDER_FAILS.get(provider, 0) + 1
    if _PROVIDER_FAILS[provider] >= threshold:
        _PROVIDER_BLOCK_UNTIL[provider] = _now() + cooldown


def _normalise_result(item: Dict[str, Any], query: str, provider: str) -> Dict[str, str]:
    href = _clean_url(item.get("href") or item.get("url") or item.get("link") or item.get("content") or "")
    title = str(item.get("title") or item.get("name") or "").strip()
    body = str(item.get("body") or item.get("snippet") or item.get("content") or item.get("description") or "").strip()
    # DDGS news uses url; text uses href.  SearXNG often includes engine/source.
    engine = str(item.get("engine") or item.get("source") or item.get("provider") or provider or "").strip()
    published = str(item.get("publishedDate") or item.get("published_date") or item.get("date") or item.get("published") or "").strip()
    return {
        "query": query,
        "title": _compact(title, 240),
        "href": href,
        "url": href,
        "body": _compact(body, 700),
        "snippet": _compact(body, 700),
        "domain": _domain(href),
        "provider": provider,
        "engine": engine,
        "published": published,
    }


def _ddgs_safesearch(value: Any) -> str:
    if str(value).lower() in {"0", "off", "false", "none"}:
        return "off"
    if str(value).lower() in {"1", "moderate", "medium"}:
        return "moderate"
    return "on" if str(value).lower() in {"2", "on", "strict", "true"} else "off"


def _search_ddgs(query: str, max_results: int, search_config: Dict[str, Any]) -> List[Dict[str, Any]]:
    if DDGS is None:
        raise RuntimeError("ddgs 未安装；请执行 pip install -U ddgs，或仅使用 SearXNG provider。")
    timeout = int(search_config.get("request_timeout") or search_config.get("timeout") or 15)
    region = str(search_config.get("ddgs_region") or search_config.get("region") or "cn-zh")
    backend = str(search_config.get("ddgs_backend") or search_config.get("backend") or "auto")
    timelimit = search_config.get("time_range") or search_config.get("timelimit") or None
    safesearch = _ddgs_safesearch(search_config.get("safesearch", 0))
    proxy = search_config.get("proxy") or None

    kwargs: Dict[str, Any] = {"timeout": timeout}
    if proxy:
        kwargs["proxy"] = proxy
    try:
        manager = DDGS(**kwargs)
    except TypeError:
        manager = DDGS()

    with manager as ddgs:
        try:
            return list(ddgs.text(query, region=region, safesearch=safesearch, timelimit=timelimit, max_results=max_results, backend=backend) or [])
        except TypeError:
            # Compatibility with older duckduckgo-search/ddgs variants.
            return list(ddgs.text(query, max_results=max_results) or [])


def _searxng_params(query: str, search_config: Dict[str, Any], *, minimal: bool = False) -> Dict[str, Any]:
    params: Dict[str, Any] = {"q": query, "format": "json"}
    if minimal:
        return params
    language = str(search_config.get("language") or "auto").strip()
    # Omitting language/categories is often more compatible across SearXNG instances.
    if language and language.lower() not in {"auto", "default", "none"}:
        params["language"] = language
    safesearch = search_config.get("safesearch", None)
    if safesearch not in {None, ""}:
        params["safesearch"] = int(safesearch)
    categories = str(search_config.get("categories") or "").strip()
    if categories:
        params["categories"] = categories
    time_range = str(search_config.get("time_range") or "").strip()
    if time_range:
        params["time_range"] = time_range
    return params


def _search_searxng(query: str, max_results: int, search_config: Dict[str, Any]) -> List[Dict[str, Any]]:
    base_url = str(search_config.get("searxng_url") or search_config.get("url") or "http://127.0.0.1:8080").rstrip("/")
    timeout = int(search_config.get("request_timeout") or search_config.get("timeout") or 15)
    headers = {
        "User-Agent": str(search_config.get("user_agent") or "QianmengAI-Search/3.0 (+local-agent)"),
        "Accept": "application/json,text/plain,*/*",
    }

    params = _searxng_params(query, search_config, minimal=False)
    try:
        resp = requests.get(f"{base_url}/search", params=params, headers=headers, timeout=timeout)
        resp.raise_for_status()
    except Exception:
        # A second minimal request handles instances that 500 on language/category.
        if not bool(search_config.get("searxng_retry_minimal", True)) or params == _searxng_params(query, search_config, minimal=True):
            raise
        resp = requests.get(f"{base_url}/search", params=_searxng_params(query, search_config, minimal=True), headers=headers, timeout=timeout)
        resp.raise_for_status()
    data = resp.json()
    return list((data or {}).get("results") or [])[:max_results]


def _provider_results(provider: str, query: str, max_results: int, search_config: Dict[str, Any]) -> List[Dict[str, Any]]:
    if provider not in _ALLOWED_PROVIDERS:
        raise RuntimeError(f"未知搜索 provider：{provider}；当前只支持 searxng 和 ddgs。")
    if _provider_blocked(provider):
        raise ProviderTemporarilyDisabled(f"{provider} 熔断冷却中")
    cached = _from_cache(provider, query, max_results, search_config)
    if cached is not None:
        return cached
    if provider == "searxng":
        payload = _search_searxng(query, max_results, search_config)
    else:
        payload = _search_ddgs(query, max_results, search_config)
    _save_cache(provider, query, max_results, search_config, payload)
    return payload


def _blocked(url: str, blocked_domains: Iterable[str]) -> bool:
    d = _domain(url)
    blocked = [str(x).lower().removeprefix("www.") for x in blocked_domains]
    return any(d == b or d.endswith("." + b) for b in blocked)


def _source_quality(domain: str) -> float:
    trusted = [
        "github.com", "docs.github.com", "python.org", "docs.python.org", "pytorch.org", "huggingface.co",
        "developer.mozilla.org", "learn.microsoft.com", "wikipedia.org", "arxiv.org", "openai.com",
        "anthropic.com", "qwenlm.github.io", "docs.searxng.org", "bwfworldtour.bwfbadminton.com",
        "bwfbadminton.com", "olympics.com", "fifa.com", "nba.com", "atptour.com", "wtatennis.com",
    ]
    weak = ["csdn", "jb51", "runoob", "baijiahao", "toutiao", "sohu.com", "163.com"]
    score = 0.0
    if any(domain == t or domain.endswith("." + t) for t in trusted):
        score += 1.8
    if any(w in domain for w in weak):
        score -= 0.5
    return score


def _result_relevance(item: Dict[str, str], original_query: str) -> float:
    hay = " ".join([item.get("title", ""), item.get("body", ""), item.get("domain", ""), item.get("published", "")]).lower()
    q = str(original_query or "").lower()
    qt = _tokens(q)
    ht = _tokens(hay)
    score = float(len(qt & ht))

    year = _year(q)
    if year:
        score += 2.0 if year in hay else -1.0
    for token in qt:
        if len(token) >= 4 and token in hay:
            score += 0.25

    if any(x in q for x in ["官方", "文档", "api", "release", "版本", "下载", "安装"]):
        if any(x in hay for x in ["official", "docs", "documentation", "api", "release", "changelog", "download", "install"]):
            score += 1.5
    # Generic answer/result signal.  Do not encode topic-specific words here;
    # SearchPlan/query_rewrite keeps the user's entity and generic terms such as
    # latest/result/source, while reranker/evidence objects decide support.
    if any(x in q for x in ["结果", "source", "official", "latest", "current", "date", "list", "result"]):
        if any(x in hay for x in ["result", "results", "source", "official", "latest", "updated", "date", "list"]):
            score += 1.2

    if item.get("url"):
        score += 0.2
    if item.get("body"):
        score += 0.2
    score += _source_quality(item.get("domain", ""))
    return score


def _dedupe_queries(queries: Iterable[str], limit: int) -> List[str]:
    out: List[str] = []
    seen: Set[str] = set()
    for q in queries:
        s = re.sub(r"\s+", " ", str(q or "").strip())
        if not s:
            continue
        key = s.lower()
        if key in seen:
            continue
        seen.add(key)
        out.append(s)
        if len(out) >= limit:
            break
    return out


def _safe_provider_call(provider: str, query: str, max_results: int, search_config: Dict[str, Any]) -> Dict[str, Any]:
    t0 = time.perf_counter()
    try:
        raw_items = _provider_results(provider, query, max_results, search_config)
        _record_provider_success(provider)
        return {
            "provider": provider,
            "query": query,
            "ok": True,
            "items": raw_items,
            "error": "",
            "elapsed_ms": round((time.perf_counter() - t0) * 1000, 1),
        }
    except ProviderTemporarilyDisabled as exc:
        return {
            "provider": provider,
            "query": query,
            "ok": False,
            "items": [],
            "error": str(exc),
            "elapsed_ms": round((time.perf_counter() - t0) * 1000, 1),
            "disabled": True,
        }
    except Exception as exc:
        _record_provider_failure(provider, search_config)
        return {
            "provider": provider,
            "query": query,
            "ok": False,
            "items": [],
            "error": str(exc),
            "elapsed_ms": round((time.perf_counter() - t0) * 1000, 1),
        }


def _add_results(
    *,
    raw_items: List[Dict[str, Any]],
    provider: str,
    query: str,
    original_query: str,
    seen: Set[str],
    blocked_domains: Iterable[str],
    results: List[Dict[str, str]],
    elapsed_ms: float,
) -> int:
    added = 0
    for raw in raw_items:
        item = _normalise_result(raw, query, provider)
        href = item.get("href", "")
        title = item.get("title", "")
        key = href or f"{title}|{item.get('body', '')[:120]}"
        if not key or key in seen or (href and _blocked(href, blocked_domains)):
            continue
        seen.add(key)
        item["relevance"] = f"{_result_relevance(item, original_query):.3f}"
        item["elapsed_ms"] = f"{elapsed_ms:.1f}"
        results.append(item)
        added += 1
    return added


def web_search_many(
    queries: List[str],
    max_results_per_query: int = 4,
    total_limit: int = 10,
    search_config: Dict[str, Any] | None = None,
    *,
    original_query: str | None = None,
    debug_report: Dict[str, Any] | None = None,
) -> List[Dict[str, str]]:
    """Discover candidate pages through SearXNG/DDGS with caching, breaker and supplement.

    Unlike a raw search result page, this layer only discovers candidate URLs.
    With `parallel_providers=true` it asks SearXNG and DDGS together; if one is
    broken or sparse, the other still contributes.  This is closer to an agent
    provider abstraction than to a single search-engine dependency.
    """
    search_config = search_config or {}
    providers = _enabled_providers(search_config)
    blocked_domains = search_config.get("blocked_domains") or []
    min_before_fallback = int(search_config.get("min_results_before_fallback", 3) or 0)
    stop_after_enough = bool(search_config.get("stop_after_enough_results", True))
    quiet_errors = bool(search_config.get("quiet_provider_errors", True))
    query_budget = int(search_config.get("max_queries", 4) or 4)
    parallel = bool(search_config.get("parallel_providers", True)) and len(providers) > 1
    supplement_threshold = int(search_config.get("supplement_when_less_than", min_before_fallback or 4) or 4)

    results: List[Dict[str, str]] = []
    seen: Set[str] = set()
    original_query = original_query or (queries[0] if queries else "")
    query_list = _dedupe_queries(queries, query_budget)

    if debug_report is not None:
        debug_report.setdefault("provider_events", [])
        debug_report.setdefault("queries", [])
        debug_report["provider_strategy"] = "parallel" if parallel else "sequential_with_supplement"

    for q in query_list:
        query_debug = {"query": q, "providers": [], "added": 0}
        before_query = len(results)

        if parallel:
            max_workers = max(1, min(len(providers), int(search_config.get("parallel_workers", len(providers)) or len(providers))))
            call_results: Dict[str, Dict[str, Any]] = {}
            with ThreadPoolExecutor(max_workers=max_workers) as executor:
                futures = {executor.submit(_safe_provider_call, provider, q, max_results_per_query, search_config): provider for provider in providers}
                for fut in as_completed(futures):
                    item = fut.result()
                    call_results[item["provider"]] = item
            # Preserve configured provider order when merging results.
            for provider in providers:
                call = call_results.get(provider) or {"provider": provider, "ok": False, "items": [], "error": "no_result", "elapsed_ms": 0.0}
                added = _add_results(
                    raw_items=call.get("items") or [],
                    provider=provider,
                    query=q,
                    original_query=original_query,
                    seen=seen,
                    blocked_domains=blocked_domains,
                    results=results,
                    elapsed_ms=float(call.get("elapsed_ms") or 0.0),
                )
                query_debug["providers"].append({
                    "provider": provider,
                    "ok": bool(call.get("ok")),
                    "returned": len(call.get("items") or []),
                    "added": added,
                    "elapsed_ms": call.get("elapsed_ms", 0.0),
                    "error": call.get("error", ""),
                })
                if call.get("error") and not quiet_errors and not call.get("disabled"):
                    print(f"搜索 provider 失败：provider={provider} query={q} reason={call.get('error')}")
        else:
            for idx, provider in enumerate(providers):
                call = _safe_provider_call(provider, q, max_results_per_query, search_config)
                added = _add_results(
                    raw_items=call.get("items") or [],
                    provider=provider,
                    query=q,
                    original_query=original_query,
                    seen=seen,
                    blocked_domains=blocked_domains,
                    results=results,
                    elapsed_ms=float(call.get("elapsed_ms") or 0.0),
                )
                query_debug["providers"].append({
                    "provider": provider,
                    "ok": bool(call.get("ok")),
                    "returned": len(call.get("items") or []),
                    "added": added,
                    "elapsed_ms": call.get("elapsed_ms", 0.0),
                    "error": call.get("error", ""),
                })
                if call.get("error") and not quiet_errors and not call.get("disabled"):
                    print(f"搜索 provider 失败：provider={provider} query={q} reason={call.get('error')}")
                # Sequential mode still supplements sparse SearXNG with DDGS; it only
                # stops early when this query already yielded enough high-level results.
                if added >= supplement_threshold and len(results) >= before_query + supplement_threshold:
                    break

        query_debug["added"] = len(results) - before_query
        if debug_report is not None:
            debug_report["queries"].append(query_debug)

        # Stop when the pool is already sufficiently diverse.  The caller will
        # still fetch/rank pages and can launch a second search round if evidence
        # quality is insufficient.
        if stop_after_enough and len(results) >= total_limit:
            break
        if len(results) >= total_limit * 2:
            break

    results.sort(key=lambda x: float(x.get("relevance") or 0.0), reverse=True)
    trimmed = results[:total_limit]
    if debug_report is not None:
        debug_report["result_count"] = len(trimmed)
        debug_report["candidate_count_before_trim"] = len(results)
        debug_report["provider_breaker"] = {k: round(v - _now(), 1) for k, v in _PROVIDER_BLOCK_UNTIL.items() if v > _now()}
    return trimmed
