from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Dict


@dataclass
class Observation:
    success: bool
    summary: str
    retryable: bool = False
    next_hint: str = ""
    goal_completed: bool = False
    direct_answer_allowed: bool = False

    def to_prompt(self) -> str:
        return (
            f"观察结果：success={self.success}\n"
            f"摘要：{self.summary}\n"
            f"目标是否完成：{self.goal_completed}\n"
            f"是否允许直接回答：{self.direct_answer_allowed}\n"
            f"是否建议重试：{self.retryable}\n"
            f"下一步建议：{self.next_hint or '如果目标完成，请 final；否则继续调用合适工具。'}"
        )


def _is_location_only_goal(text: str) -> bool:
    text = str(text or "")
    asks_location = bool(re.search(r"(我)?(现在)?(在)?哪(里|儿)?|当前位置|当前地点|地理位置|我在哪", text))
    # 如果用户目标需要位置以外的信息，geolocation 只是中间步骤。
    needs_more = bool(re.search(r"天气|气温|温度|下雨|降雨|湿度|风速|附近|路线|导航|怎么去|距离|外卖|酒店|餐厅|景点|适合", text))
    return asks_location and not needs_more


def _is_time_only_goal(text: str) -> bool:
    text = str(text or "")
    asks_time = bool(re.search(r"现在几点|几点了|当前时间|今天日期|今天星期|现在时间", text))
    needs_more = bool(re.search(r"安排|提醒|日程|天气|适合|计划", text))
    return asks_time and not needs_more


def _is_system_info_only_goal(text: str) -> bool:
    text = str(text or "")
    asks_info = bool(re.search(r"电脑配置|本机配置|系统信息|显卡信息|CPU|GPU|内存", text, re.I))
    needs_more = bool(re.search(r"能跑|能部署|可以部署|部署什么|跑什么|大模型|本地模型|推荐|建议|为什么|报错|优化|参数|怎么(部署|配置|解决|调整|调|安装|运行|修复)", text, re.I))
    return asks_info and not needs_more


def observe_tool_result(tool_name: str, result: Dict[str, Any], user_text: str = "") -> Observation:
    if not result:
        return Observation(False, f"工具 {tool_name} 没有返回结果。", True, "可以换一个查询词重试，或直接说明不确定。")

    canonical = str(result.get("tool") or tool_name or "")

    if result.get("requires_confirmation"):
        return Observation(
            False,
            result.get("message") or f"工具 {canonical} 需要用户确认。",
            False,
            "请向用户询问确认，不要假装已经执行。",
            goal_completed=False,
            direct_answer_allowed=False,
        )

    if not result.get("ok"):
        error = result.get("error") or result.get("details") or "未知错误"
        validation_failed = "参数校验" in str(error)
        return Observation(
            False,
            f"工具 {canonical} 执行失败：{error}",
            not validation_failed,
            "如果参数错了，请修正后重试；如果工具不是必须，直接自然说明。",
            goal_completed=False,
            direct_answer_allowed=False,
        )

    if canonical == "search" or "evidence_judge" in result:
        mode = result.get("mode") or "auto"
        count = int(result.get("evidence_count", 0) or 0)
        judge = result.get("evidence_judge") or {}
        if count <= 0:
            return Observation(False, "搜索没有拿到可靠证据。", True, "可以换更具体的关键词重试，或诚实说明没有找到可靠依据。")
        if judge and not judge.get("enough", True):
            return Observation(
                False,
                f"搜索获得 {count} 条证据，但证据质量不足：{judge.get('reason')}",
                bool(judge.get("need_more_search", True)),
                "可以换关键词或用 mode=deep 再搜一次；若没有必要，回答时标注不确定。",
                goal_completed=False,
                direct_answer_allowed=False,
            )
        answer = str(result.get("grounded_answer") or "").strip()
        return Observation(True, f"搜索获得 {count} 条证据，质量评估：{judge.get('reason', '通过')}；核查答案长度：{len(answer)}。", False, "优先基于 grounded_answer 和 evidence_text 给出简洁自然回复。", goal_completed=True, direct_answer_allowed=False)

    if canonical == "geolocation":
        if _is_location_only_goal(user_text):
            return Observation(True, "已获得当前位置，且用户目标就是询问位置。", False, "可以直接用定位结果自然回复。", goal_completed=True, direct_answer_allowed=True)
        return Observation(True, "已获得位置上下文，但用户目标可能还需要后续工具。", False, "不要把位置当作最终答案。请结合用户目标继续调用合适工具，例如 search、session_search、workspace_read 等。", goal_completed=False, direct_answer_allowed=False)

    if canonical == "current_time":
        if _is_time_only_goal(user_text):
            return Observation(True, "已获得当前时间，且用户目标就是询问时间。", False, "可以直接用时间结果自然回复。", goal_completed=True, direct_answer_allowed=True)
        return Observation(True, "已获得时间上下文，但用户目标可能还需要后续推理。", False, "请结合时间继续完成用户目标。", goal_completed=False, direct_answer_allowed=False)

    if canonical == "system_info":
        if _is_system_info_only_goal(user_text):
            return Observation(True, "已获得本机系统信息，且用户目标只是查看配置。", False, "可以直接总结电脑配置。", goal_completed=True, direct_answer_allowed=True)
        return Observation(True, "已获得本机系统信息，但用户目标可能需要分析或建议。", False, "请结合相关 Skill 继续分析，不要只罗列工具结果。", goal_completed=False, direct_answer_allowed=False)

    if canonical in {"memory_retrieve", "memory_search"}:
        memories = result.get("memories") or []
        return Observation(True, f"召回长期记忆 {len(memories)} 条。", False, "如相关，结合记忆回答；不相关则忽略。", goal_completed=False, direct_answer_allowed=False)

    if canonical in {"session_context", "session_search", "session_status"}:
        msgs = result.get("recent_messages") or result.get("results") or []
        return Observation(True, f"读取会话信息 {len(msgs) if isinstance(msgs, list) else 1} 条。", False, "用于解决上下文指代，不要重复搜索已知事实。", goal_completed=False, direct_answer_allowed=False)

    if canonical.startswith("workspace_"):
        return Observation(True, f"工作区工具 {canonical} 已执行。", False, "结合工作区内容，用自然语言回复，不要输出工具 JSON。", goal_completed=True, direct_answer_allowed=False)

    if canonical == "healthcheck":
        return Observation(True, "项目自检已完成。", False, "可以直接总结健康检查结果。", goal_completed=True, direct_answer_allowed=True)

    return Observation(True, f"工具 {canonical} 执行成功。", False, "请判断用户目标是否完成；如果没有，请继续调用合适工具。", goal_completed=False, direct_answer_allowed=False)
