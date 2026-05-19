from __future__ import annotations

"""Local search stack doctor.

Usage:
  python scripts/doctor.py
  python scripts/doctor.py --query "2026年羽毛球泰国公开赛男单冠军是谁"
  python scripts/doctor.py --warmup
"""

import argparse
import json
import sys
import time
from pathlib import Path
from typing import Any, Dict

import requests

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.config import load_config  # noqa: E402
from app.search.plan import build_search_plan  # noqa: E402
from app.rag.web_search import web_search_many  # noqa: E402
from app.rag.webpage_fetcher import fetch_webpage  # noqa: E402
from app.tools.defaults import build_default_registry  # noqa: E402


def ok(name: str, detail: str = "") -> Dict[str, Any]:
    print(f"[OK] {name}" + (f" - {detail}" if detail else ""))
    return {"ok": True, "detail": detail}


def fail(name: str, detail: str = "") -> Dict[str, Any]:
    print(f"[FAIL] {name}" + (f" - {detail}" if detail else ""))
    return {"ok": False, "detail": detail}


def check_http_json(name: str, url: str, timeout: float = 8.0) -> Dict[str, Any]:
    try:
        r = requests.get(url, timeout=timeout)
        if r.status_code >= 400:
            return fail(name, f"HTTP {r.status_code}: {url}")
        return ok(name, f"HTTP {r.status_code}")
    except Exception as exc:
        return fail(name, str(exc))


def check_openai_compatible(name: str, base_or_url: str, timeout: float = 5.0) -> Dict[str, Any]:
    base = str(base_or_url or "").strip()
    if not base:
        return fail(name, "missing url")
    if base.endswith("/v1/embeddings") or base.endswith("/v1/rerank"):
        base = base.rsplit("/v1/", 1)[0] + "/v1/models"
    elif base.endswith("/v1"):
        base = base + "/models"
    elif not base.endswith("/models"):
        base = base.rstrip("/") + "/v1/models"
    return check_http_json(name, base, timeout)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default="config.yaml")
    ap.add_argument("--query", default="2026年羽毛球泰国公开赛男单冠军是谁")
    ap.add_argument("--warmup", action="store_true", help="also check local model endpoints")
    ap.add_argument("--json", action="store_true", help="print machine-readable report")
    args = ap.parse_args()

    config = load_config(args.config)
    rag = config.get("rag", {}) or {}
    search_cfg = rag.get("search", {}) or {}
    report: Dict[str, Any] = {"checks": {}, "query": args.query}

    providers = search_cfg.get("providers") or []
    if providers == ["searxng", "ddgs"] or set(providers) == {"searxng", "ddgs"}:
        report["checks"]["providers"] = ok("providers", str(providers))
    else:
        report["checks"]["providers"] = fail("providers", f"expected only searxng/ddgs, got {providers}")

    registry = build_default_registry()
    search_tool = registry.get("search")
    if search_tool:
        policy = registry._tool_policy(search_tool, {"config": config, "user_text": args.query})
        report["tool_policy"] = {"search": policy}
        if int(policy.get("timeout_seconds", 0) or 0) >= 180:
            report["checks"]["search_tool_timeout"] = ok("search_tool_timeout", f"{policy.get('timeout_seconds')}s from {(policy.get('policy_sources') or {}).get('timeout_seconds')}")
        else:
            report["checks"]["search_tool_timeout"] = fail("search_tool_timeout", f"too low: {policy.get('timeout_seconds')}")

    searxng_url = str(search_cfg.get("searxng_url") or "http://127.0.0.1:8080").rstrip("/")
    report["checks"]["searxng"] = check_http_json("searxng", f"{searxng_url}/search?q=test&format=json", float(search_cfg.get("request_timeout", 20)))

    try:
        from ddgs import DDGS  # noqa: F401
        report["checks"]["ddgs_import"] = ok("ddgs_import", "ddgs installed")
    except Exception as exc:
        report["checks"]["ddgs_import"] = fail("ddgs_import", f"pip install -U ddgs ({exc})")

    plan = build_search_plan(args.query, mode="rag", rag_config=rag)
    report["plan"] = plan.to_dict()
    print("[PLAN]", json.dumps(report["plan"], ensure_ascii=False))

    search_debug: Dict[str, Any] = {}
    t0 = time.perf_counter()
    try:
        results = web_search_many(plan.first_queries, max_results_per_query=int(rag.get("max_results_per_query", 5)), total_limit=int(rag.get("max_search_results", 12)), search_config=search_cfg, original_query=args.query, debug_report=search_debug)
        report["search"] = {"ok": True, "elapsed_ms": round((time.perf_counter() - t0) * 1000, 1), "count": len(results), "top": results[:3], "debug": search_debug}
        ok("search", f"{len(results)} results")
        if results:
            page = fetch_webpage(results[0].get("url") or results[0].get("href"), rag.get("fetch", {}) or {})
            report["fetch_top1"] = {"ok": bool(page.get("ok")), "chars": len(page.get("text", "")), "url": page.get("url"), "error": page.get("error", "")}
            (ok if page.get("ok") else fail)("fetch_top1", f"chars={len(page.get('text', ''))} error={page.get('error', '')}")
    except Exception as exc:
        report["search"] = {"ok": False, "error": str(exc), "debug": search_debug}
        fail("search", str(exc))

    if args.warmup:
        llm = config.get("llm", {}) or {}
        emb = rag.get("embedding", {}) or {}
        rer = rag.get("rerank", {}) or {}
        report["checks"]["llm"] = check_openai_compatible("llm", llm.get("base_url", "http://127.0.0.1:8000/v1"), float(llm.get("health_timeout", 5)))
        report["checks"]["embedding"] = check_openai_compatible("embedding", emb.get("url", ""), float(emb.get("health_timeout", 10)))
        report["checks"]["reranker"] = check_openai_compatible("reranker", rer.get("url", ""), float(rer.get("health_timeout", 10)))

    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if all(x.get("ok") for x in report.get("checks", {}).values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
