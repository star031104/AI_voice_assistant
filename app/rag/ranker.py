import re
from typing import Any, Dict, List
from urllib.parse import urlparse

import numpy as np
try:
    from rank_bm25 import BM25Okapi
except Exception:
    class BM25Okapi:  # lightweight fallback; install rank-bm25 for better scoring.
        def __init__(self, corpus):
            self.corpus = corpus or []
        def get_scores(self, query_tokens):
            q = set(query_tokens or [])
            scores = []
            for doc in self.corpus:
                d = set(doc or [])
                if not d or not q:
                    scores.append(0.0)
                else:
                    scores.append(len(q & d) / max(len(q), 1))
            return scores

from app.clients.embedding import embed_texts
from app.clients.reranker import rerank
from app.utils.logging import log_event, log_exception
from app.rag.source_quality import grade_evidence_item, source_score as graded_source_score

TRUSTED_DOMAINS = {
    "github.com": 0.25,
    "docs.github.com": 0.35,
    "python.org": 0.35,
    "pytorch.org": 0.3,
    "huggingface.co": 0.25,
    "wikipedia.org": 0.15,
    "imdb.com": 0.2,
    "mydramalist.com": 0.25,
    "themoviedb.org": 0.2,
    "naver.com": 0.2,
    "soompi.com": 0.2,
}


def normalize(text: str) -> str:
    return re.sub(r"\s+", " ", str(text).lower()).strip()


def tokenize(text: str) -> List[str]:
    return re.findall(r"[\u4e00-\u9fff]|[a-zA-Z0-9_.+-]+", normalize(text))


def get_domain(url: str) -> str:
    try:
        return urlparse(url).netloc.lower().replace("www.", "")
    except Exception:
        return ""


def source_trust_score(url: str) -> float:
    """Return a small additive trust score used by the legacy rank formula."""
    # Keep old behaviour but let the richer source_quality module cover more domains.
    domain = get_domain(url)
    for trusted, score in TRUSTED_DOMAINS.items():
        if domain.endswith(trusted):
            return score
    return max(0.0, graded_source_score(domain) - 0.5) * 0.5


def cosine_scores(query_emb, doc_embs) -> np.ndarray:
    query_emb = np.array(query_emb, dtype=np.float32)
    doc_embs = np.array(doc_embs, dtype=np.float32)
    query_norm = max(float(np.linalg.norm(query_emb)), 1e-8)
    doc_norms = np.maximum(np.linalg.norm(doc_embs, axis=1), 1e-8)
    return np.dot(doc_embs, query_emb) / (doc_norms * query_norm)




def normalize_score_vector(values) -> np.ndarray:
    """Normalize arbitrary reranker scores to 0..1 for combination.

    Local reranker services may return probabilities, logits, negative scores or
    unbounded relevance scores.  The absolute value is not reliable, so ranking
    uses a robust min-max normalization and falls back to sigmoid when there is
    only one value.
    """
    arr = np.array(values or [], dtype=float)
    if arr.size == 0:
        return arr
    if np.all((arr >= 0.0) & (arr <= 1.0)) and (float(arr.max()) - float(arr.min()) > 1e-6):
        return arr
    mn, mx = float(arr.min()), float(arr.max())
    if mx - mn > 1e-6:
        return (arr - mn) / (mx - mn)
    # Single-valued logits: convert to a neutral probability-like score.
    return 1.0 / (1.0 + np.exp(-np.clip(arr, -20, 20)))


def collect_candidate_chunks(pages: List[Dict[str, Any]], min_chunk_chars: int = 40) -> List[Dict[str, Any]]:
    candidates = []
    for page in pages:
        if not page.get("ok") or not page.get("chunks"):
            continue
        for idx, chunk in enumerate(page["chunks"]):
            if len(chunk.strip()) < min_chunk_chars:
                continue
            title = page.get("title", "") or page.get("search_title", "")
            search_body = str(page.get("search_body") or "").strip()
            # Put the search snippet next to the page chunk. It is useful for
            # latest/news pages whose body parser misses the lead paragraph.
            if search_body and search_body not in chunk:
                enriched_chunk = f"{chunk}\n搜索摘要：{search_body}"
            else:
                enriched_chunk = chunk
            candidates.append({
                "title": title,
                "url": page.get("url", ""),
                "domain": page.get("domain", get_domain(page.get("url", ""))),
                "chunk_index": idx,
                "chunk": enriched_chunk,
                "from_search_snippet": bool(page.get("from_search_snippet")),
                "published": page.get("published", "") or page.get("search_published", ""),
                "search_provider": page.get("search_provider", ""),
                "source_quality_meta": page.get("source_quality_meta", {}) or {},
            })
    return candidates


def _finalize(candidates: List[Dict[str, Any]], question: str, indices, scores, bm25_scores, dense_scores, rerank_scores, raw_rerank_scores, top_k: int) -> List[Dict[str, Any]]:
    final_items = []
    total = max(len(indices), 1)
    for local_idx, original_idx in enumerate(indices):
        c = candidates[int(original_idx)]
        trust = source_trust_score(c["url"])
        item = {
            "source_id": "",
            "title": c["title"],
            "url": c["url"],
            "domain": c["domain"],
            "chunk_index": c["chunk_index"],
            "chunk": c["chunk"],
            "score": round(float(scores[local_idx]), 4),
            "bm25": round(float(bm25_scores[original_idx]), 4),
            "dense": round(float(dense_scores[original_idx]), 4) if dense_scores is not None else 0.0,
            "rerank": round(float(rerank_scores[local_idx]), 4) if rerank_scores is not None else 0.0,
            "raw_rerank": round(float(raw_rerank_scores[local_idx]), 4) if raw_rerank_scores is not None else 0.0,
            "rank_percentile": round(float(1.0 - local_idx / total), 4),
            "trust": round(trust, 4),
            "from_search_snippet": bool(c.get("from_search_snippet")),
            "published": c.get("published", ""),
            "search_provider": c.get("search_provider", ""),
        }
        item.update(grade_evidence_item(question, item))
        final_items.append(item)
    final_items.sort(key=lambda x: x["score"], reverse=True)
    results = final_items[:top_k]
    for i, item in enumerate(results, 1):
        item["source_id"] = f"S{i}"
        item["rank"] = i
        item["rank_confidence"] = round(max(0.0, 1.0 - (i - 1) / max(len(results), 1)), 4)
    return results

def rank_evidence_hybrid(question: str, pages: List[Dict[str, Any]], api_key: str, rag_config: Dict[str, Any], top_k: int = 8) -> List[Dict[str, Any]]:
    embedding_config = rag_config.get("embedding", {})
    rerank_config = rag_config.get("rerank", {})
    ranking_config = rag_config.get("ranking", {})
    chunk_config = rag_config.get("chunk", {})

    candidates = collect_candidate_chunks(pages, int(chunk_config.get("min_chunk_chars", 40)))
    if not candidates:
        return []

    texts = [f"标题：{c['title']}\n正文：{c['chunk']}" for c in candidates]
    max_candidates = int(embedding_config.get("max_candidates", 80))
    if len(texts) > max_candidates:
        candidates = candidates[:max_candidates]
        texts = texts[:max_candidates]

    tokenized_docs = [tokenize(t) for t in texts]
    bm25 = BM25Okapi(tokenized_docs)
    bm25_scores = np.array(bm25.get_scores(tokenize(question)), dtype=float)
    if bm25_scores.max() > 0:
        bm25_scores = bm25_scores / bm25_scores.max()

    dense_scores = None
    hybrid_scores = bm25_scores.copy()
    try:
        query_embeddings = embed_texts([question], api_key=api_key, embedding_config=embedding_config, is_query=True)
        doc_embeddings = embed_texts(texts, api_key=api_key, embedding_config=embedding_config, is_query=False)
        if query_embeddings and len(doc_embeddings) == len(texts):
            q_emb = np.array(query_embeddings[0], dtype=np.float32)
            doc_embs = np.array(doc_embeddings, dtype=np.float32)
            dense_scores = np.array((cosine_scores(q_emb, doc_embs) + 1) / 2, dtype=float)
            bm25_w = float(ranking_config.get("bm25_weight", 0.35))
            dense_w = float(ranking_config.get("dense_weight", 0.65))
            hybrid_scores = bm25_w * bm25_scores + dense_w * dense_scores
    except Exception as exc:
        log_exception("rag", "embedding_failed_fallback_bm25", exc, extra={"question": question})
        dense_scores = np.zeros_like(bm25_scores)
        hybrid_scores = bm25_scores.copy()

    candidate_k = int(rag_config.get("candidate_k", 30))
    rerank_max_documents = int(rerank_config.get("max_documents", candidate_k))
    candidate_k = max(1, min(candidate_k, rerank_max_documents))
    candidate_indices = hybrid_scores.argsort()[::-1][:candidate_k]
    rerank_docs = [texts[i] for i in candidate_indices]

    rerank_scores = None
    raw_rerank_scores = None
    final_scores = []
    try:
        rerank_results = rerank(question, rerank_docs, api_key=api_key, rerank_config=rerank_config)
        raw_rerank_scores = [0.0] * len(rerank_docs)
        for local_idx, item in enumerate(rerank_results):
            idx = int(item.get("index", local_idx))
            if 0 <= idx < len(raw_rerank_scores):
                raw_rerank_scores[idx] = float(item.get("relevance_score", 0.0))
        rerank_scores = normalize_score_vector(raw_rerank_scores).tolist()
        rerank_w = float(ranking_config.get("rerank_weight", 0.62))
        hybrid_w = float(ranking_config.get("hybrid_weight", 0.25))
        trust_w = float(ranking_config.get("trust_weight", 0.05))
        quality_w = float(ranking_config.get("quality_weight", 0.08))
        for local_idx, original_idx in enumerate(candidate_indices):
            cand = candidates[int(original_idx)]
            trust = source_trust_score(cand["url"])
            quality = grade_evidence_item(question, {"url": cand["url"], "domain": cand.get("domain", ""), "title": cand.get("title", ""), "chunk": cand.get("chunk", ""), "published": cand.get("published", ""), "from_search_snippet": cand.get("from_search_snippet")}).get("quality_score", 0.5)
            snippet_penalty = float(ranking_config.get("snippet_penalty", 0.05)) if cand.get("from_search_snippet") else 0.0
            final_scores.append(max(0.0, rerank_scores[local_idx] * rerank_w + float(hybrid_scores[original_idx]) * hybrid_w + trust * trust_w + float(quality) * quality_w - snippet_penalty))
    except Exception as exc:
        log_exception("rag", "rerank_failed_fallback_hybrid", exc, extra={"question": question})
        raw_rerank_scores = [0.0] * len(rerank_docs)
        rerank_scores = [0.0] * len(rerank_docs)
        for original_idx in candidate_indices:
            cand = candidates[int(original_idx)]
            trust = source_trust_score(cand["url"])
            quality = grade_evidence_item(question, {"url": cand["url"], "domain": cand.get("domain", ""), "title": cand.get("title", ""), "chunk": cand.get("chunk", ""), "published": cand.get("published", ""), "from_search_snippet": cand.get("from_search_snippet")}).get("quality_score", 0.5)
            snippet_penalty = float(ranking_config.get("snippet_penalty", 0.05)) if cand.get("from_search_snippet") else 0.0
            final_scores.append(max(0.0, float(hybrid_scores[original_idx]) * 0.82 + trust * 0.08 + float(quality) * 0.10 - snippet_penalty))

    return _finalize(candidates, question, candidate_indices, final_scores, bm25_scores, dense_scores, rerank_scores, raw_rerank_scores, top_k)


def format_evidence_for_prompt(evidence: List[Dict[str, Any]]) -> str:
    if not evidence:
        return "暂无可靠证据。"
    return "\n".join(
        f"[{e['source_id']}]\n标题：{e['title']}\n来源：{e['url']}\n评分：{e['score']}｜来源质量：{e.get('source_quality', '')}｜内容相关：{e.get('content_quality', '')}｜时效：{e.get('freshness', '')}\n证据片段：{e['chunk']}\n"
        for e in evidence
    )
