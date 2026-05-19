from __future__ import annotations

"""Lightweight HTTP webpage fetcher.

No browser, no JavaScript rendering.  This is intentionally similar to
OpenClaw's web_fetch: plain HTTP request + readable main-content extraction.
When a site requires JS/login/bot verification, the caller should use the search
snippet fallback or another explicit browser tool outside the web-search path.
"""

import re
from typing import Any, Dict, Iterable
from urllib.parse import urlparse

import requests
from bs4 import BeautifulSoup

DEFAULT_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/124.0 Safari/537.36"
)


def get_domain(url: str) -> str:
    try:
        return urlparse(url).netloc.lower().removeprefix("www.")
    except Exception:
        return ""


def clean_text(text: str) -> str:
    text = str(text or "").replace("\u3000", " ")
    text = re.sub(r"[ \t\r\f\v]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _drop_noise(soup: BeautifulSoup) -> None:
    selectors = [
        "script", "style", "noscript", "svg", "canvas", "iframe", "form", "input", "button", "select",
        "header", "footer", "nav", "aside", "menu", "[aria-hidden='true']",
        ".cookie", ".cookies", ".advert", ".ads", ".ad", ".share", ".social", ".newsletter",
    ]
    for sel in selectors:
        for tag in soup.select(sel):
            tag.decompose()


def _candidate_roots(soup: BeautifulSoup) -> Iterable[Any]:
    for sel in ["article", "main", "[role='main']", ".content", ".article", ".post", ".entry-content", "#content", "body"]:
        for node in soup.select(sel):
            yield node


def _extract_from_root(root: Any) -> str:
    parts = []
    for node in root.find_all(["h1", "h2", "h3", "h4", "p", "li", "blockquote", "pre", "code", "td"], recursive=True):
        t = clean_text(node.get_text(" "))
        if len(t) < 18:
            continue
        # Avoid repeated menu/footer-like fragments.
        if len(set(t)) < 6 and len(t) > 50:
            continue
        parts.append(t)
    return clean_text("\n".join(parts))


def _extract_readable_text(html: str) -> tuple[str, str]:
    try:
        soup = BeautifulSoup(html, "lxml")
    except Exception:
        soup = BeautifulSoup(html, "html.parser")
    title = clean_text(soup.title.string) if soup.title and soup.title.string else ""
    _drop_noise(soup)

    best = ""
    for root in _candidate_roots(soup):
        text = _extract_from_root(root)
        if len(text) > len(best):
            best = text
    if len(best) < 200:
        body = soup.body or soup
        best = clean_text(body.get_text("\n"))
    return title, best


def fetch_webpage(url: str, fetch_config: Dict[str, Any] | None = None) -> Dict[str, Any]:
    fetch_config = fetch_config or {}
    timeout = int(fetch_config.get("request_timeout") or fetch_config.get("timeout") or 15)
    max_chars = int(fetch_config.get("max_text_chars") or 24000)
    max_response_bytes = int(fetch_config.get("max_response_bytes") or 2_000_000)
    headers = {
        "User-Agent": str(fetch_config.get("user_agent") or DEFAULT_UA),
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,text/plain;q=0.8,*/*;q=0.5",
        "Accept-Language": str(fetch_config.get("accept_language") or "zh-CN,zh;q=0.9,en;q=0.8"),
    }

    try:
        resp = requests.get(url, headers=headers, timeout=timeout, allow_redirects=True, stream=True)
        resp.raise_for_status()
        content_type = str(resp.headers.get("content-type") or "").lower()
        if content_type and not any(x in content_type for x in ["html", "xml", "text", "json"]):
            return {"ok": False, "url": resp.url or url, "domain": get_domain(resp.url or url), "title": "", "text": "", "error": f"unsupported_content_type:{content_type}", "fetch_mode": "http", "content_type": content_type}
        raw = resp.raw.read(max_response_bytes + 1, decode_content=True)
        truncated = len(raw) > max_response_bytes
        raw = raw[:max_response_bytes]
        if not raw:
            return {"ok": False, "url": url, "domain": get_domain(url), "title": "", "text": "", "error": "empty_response"}
        encoding = resp.encoding or resp.apparent_encoding or "utf-8"
        html = raw.decode(encoding, errors="replace")
        title, text = _extract_readable_text(html)
        text = clean_text(text)[:max_chars]
        if truncated:
            text += "\n\n[提示：响应体过大，已按配置截断后解析。]"
        return {
            "ok": bool(text),
            "url": resp.url or url,
            "domain": get_domain(resp.url or url),
            "title": title,
            "text": text,
            "error": "" if text else "no_readable_text",
            "fetch_mode": "http",
            "content_type": content_type,
        }
    except Exception as e:
        return {"ok": False, "url": url, "domain": get_domain(url), "title": "", "text": "", "error": str(e), "fetch_mode": "http"}
