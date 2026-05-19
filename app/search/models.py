from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List


@dataclass
class SearchResult:
    ok: bool
    mode: str
    query: str
    results: List[Dict[str, Any]] = field(default_factory=list)
    evidence: List[Dict[str, Any]] = field(default_factory=list)
    pages: List[Dict[str, Any]] = field(default_factory=list)
    evidence_text: str = ""
    grounded_answer: str = ""
    evidence_judge: Dict[str, Any] = field(default_factory=dict)
    second_search_used: bool = False
    search_queries: List[str] = field(default_factory=list)
    error: str = ""
    degraded: bool = False
    research_report: Dict[str, Any] = field(default_factory=dict)
    elapsed_ms: float = 0.0

    def _normalized_judge(self) -> Dict[str, Any]:
        judge = dict(self.evidence_judge or {})
        if len(self.evidence) <= 0:
            judge.update({
                "enough": False,
                "confidence": 0.0,
                "need_more_search": True,
                "conflict": False,
                "reason": judge.get("reason") or "没有检索到可用证据。",
            })
        return judge

    def to_dict(self) -> Dict[str, Any]:
        normalized_judge = self._normalized_judge()
        report = self.research_report if isinstance(self.research_report, dict) else {}
        return {
            "ok": self.ok,
            "tool": "search",
            "mode": self.mode,
            "query": self.query,
            "results": self.results,
            "search_results": self.results,
            "evidence": self.evidence,
            "pages": self.pages,
            "evidence_count": len(self.evidence),
            "evidence_text": self.evidence_text,
            "grounded_answer": self.grounded_answer,
            "evidence_judge": normalized_judge,
            "second_search_used": self.second_search_used,
            "queries": self.search_queries,
            "search_queries": self.search_queries,
            "error": self.error,
            "degraded": self.degraded,
            "elapsed_ms": self.elapsed_ms,
            "research_report": report,
            "debug_report": report.get("debug_report", {}),
            "activity_trace": report.get("activity_trace", {}),
            "search_plan": report.get("search_plan", {}),
            "source_grading": report.get("source_grading", {}),
            "conflict_analysis": report.get("conflict_analysis", {}),
            "citations": report.get("citations", []),
            "uncertainty": report.get("uncertainty", []),
            "summary": self.summary(),
        }

    def summary(self) -> str:
        if not self.ok:
            return f"搜索失败：{self.error or '未知错误'}"
        if self.mode == "deep":
            return f"深度搜索完成，证据数：{len(self.evidence)}，二次搜索：{self.second_search_used}。"
        return f"联网搜索完成，证据数：{len(self.evidence)}，二次搜索：{self.second_search_used}。"
