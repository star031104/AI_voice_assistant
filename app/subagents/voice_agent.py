from __future__ import annotations

import re
from typing import List


def split_for_voice(text: str, max_chars: int = 80) -> List[str]:
    text = re.sub(r"\s+", " ", str(text or "")).strip()
    if not text:
        return []
    parts = re.split(r"(?<=[。！？!?；;])", text)
    segments: List[str] = []
    current = ""
    for part in parts:
        part = part.strip()
        if not part:
            continue
        if len(current) + len(part) <= max_chars:
            current += part
        else:
            if current:
                segments.append(current)
            if len(part) > max_chars:
                for i in range(0, len(part), max_chars):
                    segments.append(part[i:i + max_chars])
                current = ""
            else:
                current = part
    if current:
        segments.append(current)
    return [s.strip() for s in segments if s.strip()]
