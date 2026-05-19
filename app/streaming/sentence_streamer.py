from __future__ import annotations

import re
from typing import Iterable, Iterator

_SENT_END = re.compile(r"(?<=[。！？!?；;\n])")


def split_sentences(text: str, max_chars: int = 90) -> list[str]:
    """按句子切分，同时限制单段最大长度。"""
    text = re.sub(r"\s+", " ", str(text or "")).strip()
    if not text:
        return []
    raw_parts = [p.strip() for p in _SENT_END.split(text) if p.strip()]
    parts: list[str] = []
    for item in raw_parts:
        if len(item) <= max_chars:
            parts.append(item)
        else:
            for i in range(0, len(item), max_chars):
                seg = item[i:i + max_chars].strip()
                if seg:
                    parts.append(seg)
    return parts


def sentence_stream(tokens: Iterable[str], max_chars: int = 90) -> Iterator[str]:
    """供未来 LLM token streaming 使用：累计到句末或超长就 yield。"""
    buf = ""
    for token in tokens:
        buf += str(token)
        if len(buf) >= max_chars or re.search(r"[。！？!?；;]\s*$", buf):
            text = buf.strip()
            if text:
                yield text
            buf = ""
    if buf.strip():
        yield buf.strip()
