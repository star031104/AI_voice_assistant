from __future__ import annotations

"""Self-check for the local industrial search stack.

默认检查配置、依赖、端口、工具注册和 deterministic 搜索路由，不强制请求在线服务。
需要真实调用 embedding/reranker 时加 --warmup。
需要真实请求 SearXNG 时加 --check-search。
"""

import argparse
import socket
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.config import load_config, resolve_path
from app.config_schema import validate_config
from app.search.planner import choose_search_mode
from app.search.query_rewrite import rewrite_query_pack, rank_search_results
from app.tools.defaults import build_default_registry


def _path_status(raw: str) -> str:
    if not raw:
        return "HTTP 服务模式：无需填写模型路径"
    p = Path(raw)
    candidates = [p]
    if not p.is_absolute() and not (len(raw) >= 2 and raw[1] == ":"):
        candidates.append(resolve_path(raw))
    for c in candidates:
        if c.exists():
            return f"存在：{c}"
    return f"未找到：{raw}"


def _tcp_open(host: str, port: int, timeout: float = 1.0) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except Exception:
        return False


def _host_port(url: str) -> tuple[str, int] | None:
    from urllib.parse import urlparse
    try:
        parsed = urlparse(url)
        if not parsed.hostname:
            return None
        return parsed.hostname, int(parsed.port or (443 if parsed.scheme == "https" else 80))
    except Exception:
        return None


def _print_port(name: str, url: str) -> None:
    hp = _host_port(url)
    if not hp:
        print(f"[WARN] {name}: 无法解析 URL {url}")
        return
    host, port = hp
    ok = _tcp_open(host, port)
    print(f"[{ 'OK' if ok else 'WARN' }] {name}: {host}:{port} {'可连接' if ok else '当前未连接，确认 bat/服务是否已启动'}")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", default=None)
    parser.add_argument("--warmup", action="store_true", help="真实请求 embedding/reranker 并跑一次最小推理")
    parser.add_argument("--check-search", action="store_true", help="真实请求 SearXNG/DDGS 搜索")
    args = parser.parse_args()

    config = load_config(args.config)
    result = validate_config(config)
    print("【配置检查】")
    for line in result.to_lines():
        print(line)

    rag = config.get("rag", {}) or {}
    emb = rag.get("embedding", {}) or {}
    rr = rag.get("rerank", {}) or {}
    search = rag.get("search", {}) or {}
    print("\n【搜索配置】")
    print("providers:", search.get("providers") or search.get("provider") or ["searxng", "ddgs"])
    print("searxng_url:", search.get("searxng_url") or search.get("url") or "http://127.0.0.1:8080")
    print("max_pages:", rag.get("max_pages"), "candidate_k:", rag.get("candidate_k"), "max_chunks:", rag.get("max_chunks"))
    assert set([str(x).lower() for x in (search.get("providers") or [])]).issubset({"searxng", "ddgs"}), "搜索 provider 必须只包含 searxng/ddgs"

    print("\n【工具入口检查】")
    registry = build_default_registry()
    registered = sorted(registry._tools.keys())
    print("registered_web_tools:", [x for x in registered if x in {"search", "web_fetch", "web_search", "rag_search"}])
    visible = [x["name"] for x in registry.list_tools(config=config, user_text="帮我查一下 Python 3.13 新特性")]
    print("visible_web_tools:", [x for x in visible if x in {"search", "web_fetch", "web_search", "rag_search"}])
    assert "search" in registered, "search 未注册"
    assert "web_search" not in registered and "rag_search" not in registered, "旧搜索入口仍被注册"
    assert "web_fetch" in registered, "web_fetch 应保留为 URL 轻量抓取工具"

    print("\n【模型服务配置】")
    print("LLM      :", (config.get("llm") or {}).get("base_url"), (config.get("llm") or {}).get("model"))
    print("Embedding:", emb.get("provider"), emb.get("model"), emb.get("url"), _path_status(emb.get("model_path", "")))
    print("Reranker :", rr.get("provider"), rr.get("model"), rr.get("url"), _path_status(rr.get("model_path", "")))

    print("\n【端口检查】")
    _print_port("LLM", (config.get("llm") or {}).get("base_url", "http://127.0.0.1:8000/v1"))
    _print_port("SearXNG", search.get("searxng_url") or "http://127.0.0.1:8080")
    _print_port("Embedding", emb.get("url") or "http://127.0.0.1:8010/v1/embeddings")
    _print_port("Reranker", rr.get("url") or "http://127.0.0.1:8011/v1/rerank")

    print("\n【依赖检查】")
    optional = {"ddgs": "SearXNG 可用时 ddgs 只是兜底 provider", "rank_bm25": "代码内置了轻量 fallback，但建议安装以获得更好 BM25"}
    for mod in ["requests", "ddgs", "bs4", "rank_bm25", "numpy", "yaml"]:
        try:
            __import__(mod)
            print(f"[OK] {mod}")
        except Exception as exc:
            level = "WARN" if mod in optional else "ERROR"
            note = f"；{optional[mod]}" if mod in optional else ""
            print(f"[{level}] {mod}: {exc}{note}")

    print("\n【路由/改写检查】")
    test_queries = [
        "2026年羽毛球泰国公开赛男单冠军是谁",
        "Python 3.13 有哪些新特性",
        "帮我调研一下 Claude Code 和 OpenClaw 的搜索实现差异",
    ]
    for q in test_queries:
        mode = choose_search_mode(q, "auto", config)
        queries = rewrite_query_pack(q, category="事实查询", mode=mode)
        print("query:", q)
        print("mode:", mode)
        print("queries:", queries)

    sample_results = [
        {"title": "Python 3.12 release notes", "body": "older release", "url": "https://docs.python.org/3.12/whatsnew/"},
        {"title": "Python 3.13 What's New", "body": "official documentation release notes", "url": "https://docs.python.org/3.13/whatsnew/3.13.html"},
    ]
    ranked = rank_search_results(sample_results, query="Python 3.13 有哪些新特性")
    print("ranked_first:", ranked[0]["title"] if ranked else "")
    assert ranked and "3.13" in ranked[0]["title"], "搜索结果排序没有优先保留年份/版本相关结果"


    print("\n【搜索链路清理检查】")
    forbidden_refs = []
    for rel in ["app/rag/evidence_engine.py", "app/tools/web/web_fetch.py", "configs/rag.yaml", "requirements.txt"]:
        text = (PROJECT_ROOT / rel).read_text(encoding="utf-8", errors="ignore")
        if "webpage_fetcher_browser" in text or "playwright" in text or "use_browser" in text:
            forbidden_refs.append(rel)
    print("browser_js_refs:", forbidden_refs or "无")
    assert not forbidden_refs, "搜索链路仍存在浏览器/JS 渲染相关引用"

    if args.check_search:
        print("\n【真实搜索检查】")
        from app.rag.web_search import web_search_many
        q = "Python 3.13 有哪些新特性"
        queries = rewrite_query_pack(q, category="技术", mode="rag")
        results = web_search_many(queries, max_results_per_query=3, total_limit=5, search_config=search, original_query=q)
        for i, item in enumerate(results, 1):
            print(i, item.get("title"), item.get("url"))

    if args.warmup:
        print("\n【模型 warmup】")
        from app.clients.embedding import embed_texts
        from app.clients.reranker import rerank

        vecs = embed_texts(["测试查询"], api_key="", embedding_config=emb, is_query=True)
        print("Embedding vectors:", len(vecs), "dim:", len(vecs[0]) if vecs else 0)
        scores = rerank("测试查询", ["这是一段测试文档", "完全无关的内容"], api_key="", rerank_config=rr)
        print("Reranker results:", scores)


if __name__ == "__main__":
    main()
