from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Dict
import json
import time


@dataclass
class VoiceEvent:
    type: str
    text: str = ""
    reason: str = ""
    score: float | None = None
    extra: Dict[str, Any] = field(default_factory=dict)
    ts: float = field(default_factory=time.time)

    def to_dict(self) -> Dict[str, Any]:
        data = asdict(self)
        data["ts"] = float(data.get("ts") or time.time())
        return data

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False)


def emit_json(event: VoiceEvent) -> None:
    print(event.to_json(), flush=True)
