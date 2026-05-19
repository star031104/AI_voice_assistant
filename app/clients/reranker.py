from __future__ import annotations

from typing import Any, Dict, List
from urllib.parse import urlparse

import requests


def _provider(config: Dict[str, Any]) -> str:
    return str(config.get("provider") or config.get("type") or "openai_compatible").lower().strip()


def _api_key(config: Dict[str, Any], fallback: str = "") -> str:
    return str(config.get("api_key") or fallback or "").strip()


def _candidate_urls(url: str) -> List[str]:
    url = str(url or "").rstrip("/") or "http://127.0.0.1:8011/v1/rerank"
    urls = [url]
    # llama.cpp builds have used /v1/rerank and /rerank in different versions.
    # Try both without requiring users to edit code.
    try:
        parsed = urlparse(url)
        base = f"{parsed.scheme}://{parsed.netloc}"
        for suffix in ["/v1/rerank", "/rerank", "/v1/reranking", "/reranking"]:
            cand = base + suffix
            if cand not in urls:
                urls.append(cand)
    except Exception:
        pass
    return urls


def _normalize_rerank_response(data: Dict[str, Any], documents: List[str], top_n: int) -> List[Dict[str, Any]]:
    rows = data.get("results") or data.get("data") or data.get("rankings") or data.get("scores") or []
    normalized: List[Dict[str, Any]] = []
    if isinstance(rows, list):
        for local_idx, item in enumerate(rows):
            if isinstance(item, dict):
                idx = int(item.get("index", item.get("document_index", item.get("id", local_idx))) or local_idx)
                score = item.get("relevance_score", item.get("score", item.get("logit", item.get("rank_score", 0.0))))
            elif isinstance(item, (int, float)):
                idx = local_idx
                score = float(item)
            else:
                continue
            if 0 <= idx < len(documents):
                normalized.append({"index": idx, "relevance_score": float(score), "document": documents[idx]})
    normalized.sort(key=lambda x: float(x.get("relevance_score", 0.0)), reverse=True)
    return normalized[:top_n]


def rerank(query: str, documents: List[str], api_key: str = "", rerank_config: Dict[str, Any] | None = None) -> List[Dict[str, Any]]:
    """Rerank documents with local Qwen3-Reranker or an HTTP rerank API.

    Recommended local setup:
      reranker.bat -> http://127.0.0.1:8011/v1/rerank
    """
    rerank_config = rerank_config or {}
    if not documents:
        return []

    provider = _provider(rerank_config)
    top_n = int(rerank_config.get("top_n", min(5, len(documents))))

    if provider in {"local", "local_transformers", "qwen3", "qwen3_local"}:
        from app.clients.local_qwen_models import get_reranker_backend

        scored = get_reranker_backend(rerank_config).score(query, documents)
        scored.sort(key=lambda item: item[1], reverse=True)
        return [
            {"index": int(idx), "relevance_score": float(score), "document": documents[int(idx)]}
            for idx, score in scored[:top_n]
        ]

    model = rerank_config.get("model", "qwen3-reranker-4b")
    timeout = int(rerank_config.get("request_timeout", 120))
    max_docs = int(rerank_config.get("max_documents", len(documents)) or len(documents))
    docs = [str(d or "")[: int(rerank_config.get("max_chars_per_doc", 1400))] for d in documents[:max_docs]]

    payload = {
        "model": model,
        "query": query,
        "documents": docs,
        "top_n": min(top_n, len(docs)),
    }

    headers = {"Content-Type": "application/json"}
    key = _api_key(rerank_config, api_key)
    if key:
        headers["Authorization"] = f"Bearer {key}"

    errors = []
    for url in _candidate_urls(str(rerank_config.get("url") or "")):
        try:
            response = requests.post(url, json=payload, headers=headers, timeout=timeout)
            if response.status_code in {404, 405}:
                errors.append(f"{url}: {response.status_code}")
                continue
            response.raise_for_status()
            return _normalize_rerank_response(response.json(), docs, min(top_n, len(docs)))
        except Exception as exc:
            errors.append(f"{url}: {exc}")
            continue
    raise RuntimeError("Reranker API 调用失败：" + "; ".join(errors[-4:]))
