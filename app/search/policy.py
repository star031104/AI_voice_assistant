from __future__ import annotations

"""Generic web-search policy.

This module intentionally avoids domain-specific templates.  It answers two
questions only:
1. does the user need external/current information?
2. what answer shape should the search pipeline verify?
"""

import re
from dataclasses import dataclass, field
from typing import Any, Dict, List


@dataclass
class SearchPolicyDecision:
    need_search: bool
    reason: str
    answer_type: str = "summary"
    freshness_required: bool = False
    preferred_source_types: List[str] = field(default_factory=list)
    complexity: str = "normal"

    def to_dict(self) -> Dict[str, Any]:
        return {
            "need_search": self.need_search,
            "reason": self.reason,
            "answer_type": self.answer_type,
            "freshness_required": self.freshness_required,
            "preferred_source_types": self.preferred_source_types,
            "complexity": self.complexity,
        }


_CURRENT_HINT_RE = re.compile(
    r"(今天|现在|当前|目前|最新|近期|刚刚|本周|今年|本届|实时|新闻|价格|版本|release|changelog|status|current|latest|today|now)",
    re.I,
)
_SEARCH_COMMAND_RE = re.compile(r"(查一下|搜一下|搜索|检索|查询|帮我查|联网|上网|看看网上|latest|search|look up)", re.I)
_SOURCE_HINT_RE = re.compile(r"(来源|引用|证据|出处|官方|文档|官网|数据|报告|论文|github|repo|api|docs)", re.I)
_COMPARISON_RE = re.compile(r"(对比|比较|区别|优缺点|哪个好|怎么选|方案|排行|推荐|review|compare|versus|vs\b|best)", re.I)


def infer_answer_type(question: str) -> str:
    """Infer a domain-neutral answer shape.

    The returned types are generic and reusable: entity/date/number/yes_no/list/
    steps/comparison/definition/summary/diagnosis.
    """
    q = str(question or "").strip()
    low = q.lower()
    if re.search(r"(是不是|是否|有没有|能不能|可不可以|对吗|吗[？?]?$|is it|can i|does it|has .* yet|whether)", q, re.I):
        return "yes_no"
    if re.search(r"(是谁|谁是|哪位|哪个人|哪个公司|哪个组织|哪一个|what is the name|who is|which one)", q, re.I):
        return "entity"
    if re.search(r"(什么时候|哪天|日期|时间|几点|多久|when|date|time)", q, re.I):
        return "date"
    if re.search(r"(多少|几[个项条位名]|价格|费用|成本|分数|比例|尺寸|参数|number|price|cost|score|how many|how much)", q, re.I):
        return "number"
    if re.search(r"(有哪些|列出|清单|名单|列表|top\s*\d+|list|which .* are)", q, re.I):
        return "list"
    if re.search(r"(怎么|如何|步骤|教程|安装|部署|配置|解决|how to|guide|tutorial|install|deploy|fix)", q, re.I):
        return "steps"
    if _COMPARISON_RE.search(q):
        return "comparison"
    if re.search(r"(是什么|什么意思|定义|概念|原理|what is|define|meaning)", q, re.I):
        return "definition"
    if re.search(r"(为什么|原因|报错|失败|问题|bug|异常|diagnose|why|error)", q, re.I):
        return "diagnosis"
    return "summary"


def preferred_source_types(question: str, answer_type: str) -> List[str]:
    q = str(question or "").lower()
    sources: List[str] = []
    if re.search(r"(官方|官网|文档|api|docs?|release|changelog|版本|下载|安装|部署)", q, re.I):
        sources.extend(["official", "documentation"])
    if re.search(r"(github|repo|repository|源码|开源|issue|pull request)", q, re.I):
        sources.append("code_repository")
    if re.search(r"(论文|研究|doi|arxiv|paper|学术|数据集|benchmark)", q, re.I):
        sources.extend(["academic", "official"])
    if re.search(r"(新闻|最新|今天|当前|目前|近期|实时)", q, re.I):
        sources.extend(["official", "news"])
    if answer_type in {"entity", "date", "number", "yes_no"}:
        sources.extend(["official", "reference"])
    if answer_type in {"comparison", "diagnosis"}:
        sources.extend(["official", "documentation", "community"])
    out: List[str] = []
    for s in sources:
        if s not in out:
            out.append(s)
    return out or ["reliable_web"]


def decide_search_policy(question: str, context: Dict[str, Any] | None = None) -> SearchPolicyDecision:
    q = str(question or "").strip()
    answer_type = infer_answer_type(q)
    freshness = bool(_CURRENT_HINT_RE.search(q) or re.search(r"20\d{2}", q))
    explicit = bool(_SEARCH_COMMAND_RE.search(q))
    source_requested = bool(_SOURCE_HINT_RE.search(q))
    complex_research = bool(_COMPARISON_RE.search(q) or len(q) > 80)

    need_search = explicit or freshness or source_requested
    if answer_type in {"entity", "date", "number", "yes_no"} and re.search(r"20\d{2}|当前|现在|目前|最新", q):
        need_search = True
    if answer_type in {"steps", "diagnosis"} and source_requested:
        need_search = True

    reason_parts: List[str] = []
    if explicit:
        reason_parts.append("用户显式要求搜索")
    if freshness:
        reason_parts.append("问题可能依赖最新信息")
    if source_requested:
        reason_parts.append("用户需要来源或证据")
    if not reason_parts:
        reason_parts.append("可先由本地模型回答，必要时再搜索")

    return SearchPolicyDecision(
        need_search=need_search,
        reason="；".join(reason_parts),
        answer_type=answer_type,
        freshness_required=freshness,
        preferred_source_types=preferred_source_types(q, answer_type),
        complexity="deep" if complex_research else "normal",
    )
