from __future__ import annotations

"""Tool-call activity trace for search diagnostics.

This is not hidden chain-of-thought.  It records observable tool actions and
engineering metrics: plan, queries, providers, pages, evidence and warnings.
"""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict, List


@dataclass
class ActivityEvent:
    type: str
    title: str
    summary: str = ""
    data: Dict[str, Any] = field(default_factory=dict)
    ts: str = field(default_factory=lambda: datetime.now().strftime("%H:%M:%S"))

    def to_dict(self) -> Dict[str, Any]:
        return {
            "type": self.type,
            "title": self.title,
            "summary": self.summary,
            "data": self.data,
            "ts": self.ts,
        }


class ActivityTrace:
    def __init__(self) -> None:
        self.events: List[ActivityEvent] = []
        self.warnings: List[str] = []

    def add(self, type: str, title: str, summary: str = "", **data: Any) -> None:
        self.events.append(ActivityEvent(type=type, title=title, summary=summary, data={k: v for k, v in data.items() if v not in [None, "", []]}))

    def warn(self, message: str, **data: Any) -> None:
        self.warnings.append(str(message))
        self.add("warning", "提醒", str(message), **data)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "events": [e.to_dict() for e in self.events],
            "warnings": self.warnings,
            "summary": self.summary(),
        }

    def summary(self) -> str:
        parts = []
        for e in self.events[-6:]:
            text = e.title
            if e.summary:
                text += f"：{e.summary}"
            parts.append(text)
        return "；".join(parts)
