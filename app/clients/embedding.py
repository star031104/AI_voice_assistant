from __future__ import annotations

from typing import Any, Dict, Iterable, List

import requests


def _provider(config: Dict[str, Any]) -> str:
    return str(config.get("provider") or config.get("type") or "openai_compatible").lower().strip()


def _api_key(config: Dict[str, Any], fallback: str = "") -> str:
    return str(config.get("api_key") or fallback or "").strip()


def _embedding_from_response(data: Dict[str, Any]) -> List[List[float]]:
    rows = data.get("data")
    if isinstance(rows, list):
        vectors = []
        for item in rows:
            if isinstance(item, dict) and isinstance(item.get("embedding"), list):
                vectors.append(item["embedding"])
            elif isinstance(item, list):
                vectors.append(item)
        return vectors
    # Some local servers return {"embedding": [...]} for a single input.
    if isinstance(data.get("embedding"), list):
        emb = data["embedding"]
        return [emb] if (not emb or not isinstance(emb[0], list)) else emb
    if isinstance(data.get("embeddings"), list):
        return data["embeddings"]
    return []


def embed_texts(
    texts: Iterable[str],
    api_key: str = "",
    embedding_config: Dict[str, Any] | None = None,
    *,
    is_query: bool = False,
) -> List[List[float]]:
    """Embed text with either a local Qwen3 model or an OpenAI-compatible API.

    The recommended local setup for this project is llama-server:
      embedding.bat -> http://127.0.0.1:8010/v1/embeddings
    """
    embedding_config = embedding_config or {}
    texts = list(texts or [])
    if not texts:
        return []

    provider = _provider(embedding_config)
    if provider in {"local", "local_transformers", "qwen3", "qwen3_local"}:
        from app.clients.local_qwen_models import get_embedding_backend

        return get_embedding_backend(embedding_config).encode(texts, is_query=is_query)

    model = embedding_config.get("model", "qwen3-embedding-4b")
    url = embedding_config.get("url", "http://127.0.0.1:8010/v1/embeddings")
    batch_size = int(embedding_config.get("batch_size", 16))
    max_chars = int(embedding_config.get("max_chars_per_text", 1200))
    timeout = int(embedding_config.get("request_timeout", 120))

    cleaned_texts = [str(t)[:max_chars] for t in texts if str(t).strip()]
    if not cleaned_texts:
        return []

    headers = {"Content-Type": "application/json"}
    key = _api_key(embedding_config, api_key)
    if key:
        headers["Authorization"] = f"Bearer {key}"

    all_embeddings: List[List[float]] = []

    for i in range(0, len(cleaned_texts), batch_size):
        batch = cleaned_texts[i:i + batch_size]
        payload: Dict[str, Any] = {"model": model, "input": batch}
        if embedding_config.get("encoding_format"):
            payload["encoding_format"] = embedding_config.get("encoding_format")

        response = requests.post(url, json=payload, headers=headers, timeout=timeout)
        response.raise_for_status()
        vectors = _embedding_from_response(response.json())
        all_embeddings.extend(vectors)

    return all_embeddings
