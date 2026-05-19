from __future__ import annotations

import re
from typing import Any, Dict

DEEP_HINTS = [
    "调研", "全面", "深度", "综述", "多个来源", "可靠来源", "交叉验证", "论文", "评估", "优缺点", "对比", "架构设计", "详细分析", "竞品", "方案选型",
]
TIME_SENSITIVE_HINTS = ["今天", "现在", "最新", "新闻", "天气", "气温", "价格", "版本", "当前", "目前", "近期", "今年", "本届"]
LIST_RESEARCH_HINTS = ["有哪些", "推荐", "排行", "框架", "工具", "方案", "趋势", "哪几个", "清单", "怎么选"]
SOURCE_HEAVY_HINTS = ["来源", "引用", "证据", "官方", "文档", "数据", "出处", "依据", "可靠吗"]


def _has_any(text: str, hints: list[str]) -> bool:
    return any(h.lower() in text for h in hints)


def choose_search_mode(query: str, requested_mode: str = "auto", config: Dict[str, Any] | None = None) -> str:
    """Choose rag/deep for the canonical search pipeline.

    `rag` means one-pass evidence search and summary.  `deep` means broader
    multi-query research.  There is intentionally no raw-snippet mode in the public
    search planner because raw snippets are not useful for a voice agent.
    """
    mode = str(requested_mode or "auto").lower().strip()
    if mode in {"rag", "deep"}:
        return mode

    raw = str(query or "").strip()
    text = raw.lower()

    if _has_any(text, DEEP_HINTS):
        return "deep"
    if _has_any(text, SOURCE_HEAVY_HINTS) and _has_any(text, ["对比", "分析", "调研", "多个", "全面", "验证"]):
        return "deep"
    if _has_any(text, TIME_SENSITIVE_HINTS) and _has_any(text, LIST_RESEARCH_HINTS):
        return "deep"
    if ("github" in text or "仓库" in text or "源码" in text or "repo" in text) and _has_any(text, ["架构", "结构", "runtime", "schema", "registry", "目录", "实现", "分析"]):
        return "deep"
    if len(raw) > 80 and _has_any(text, ["比较", "分析", "怎么实现", "为什么", "方案"]):
        return "deep"
    return "rag"
