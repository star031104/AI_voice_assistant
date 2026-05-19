from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict


@dataclass
class SubAgentResult:
    ok: bool
    data: Dict[str, Any] = field(default_factory=dict)
    error: str = ""

    def to_dict(self) -> Dict[str, Any]:
        result = {"ok": self.ok, **self.data}
        if self.error:
            result["error"] = self.error
        return result


class BaseSubAgent:
    name = "base"
    description = "基础子 Agent"

    def run(self, *args, **kwargs) -> SubAgentResult:  # pragma: no cover
        raise NotImplementedError
