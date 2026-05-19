import re
from typing import Any, Dict, List, Optional


def split_sentences(text: str) -> List[str]:
    if not text:
        return []
    text = re.sub(r"\s+", " ", str(text)).strip()
    parts = re.split(r"(?<=[。！？!?；;：:\n])", text)
    return [p.strip() for p in parts if p.strip()]


def chunk_text(text: str, chunk_config: Optional[Dict[str, Any]] = None, chunk_size: int | None = None, overlap: int | None = None) -> List[str]:
    chunk_config = chunk_config or {}
    chunk_size = int(chunk_size or chunk_config.get("chunk_size", 500))
    overlap = int(overlap if overlap is not None else chunk_config.get("overlap", 80))

    if not text or chunk_size <= 0:
        return []

    sentences = split_sentences(text)
    chunks, current = [], ""

    for sent in sentences:
        if len(sent) > chunk_size:
            if current:
                chunks.append(current.strip())
                current = ""
            for i in range(0, len(sent), chunk_size):
                sub = sent[i:i + chunk_size].strip()
                if sub:
                    chunks.append(sub)
            continue

        if len(current) + len(sent) <= chunk_size:
            current += sent
        else:
            if current:
                chunks.append(current.strip())
            if overlap > 0 and chunks:
                tail_len = min(overlap, len(chunks[-1]))
                current = chunks[-1][-tail_len:] + sent
            else:
                current = sent

    if current.strip():
        chunks.append(current.strip())

    return [c for c in chunks if c.strip()]
