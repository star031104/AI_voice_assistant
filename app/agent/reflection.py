from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Dict, List

from app.agent.observation import Observation
from app.clients.llm import chat_with_llm
from app.utils.json_utils import extract_json
from app.utils.logging import log_exception


def _looks_complex_for_reflection(text: str) -> bool:
    return any(k in str(text or "") for k in ["详细", "分析", "调研", "对比", "项目", "代码", "论文", "研究", "报告", "复杂", "为什么", "怎么实现"])


@dataclass
class ReflectionDecision:
    goal_completed: bool
    should_continue: bool
    should_retry: bool = False
    should_replan: bool = False
    next_tool_hint: str = ""
    reason: str = ""
    final_hint: str = ""

    def to_prompt(self) -> str:
        return (
            f"反思结果：goal_completed={self.goal_completed}\n"
            f"是否继续：{self.should_continue}\n"
            f"是否重试：{self.should_retry}\n"
            f"是否重规划：{self.should_replan}\n"
            f"建议工具：{self.next_tool_hint or '无'}\n"
            f"原因：{self.reason}\n"
            f"最终回复提示：{self.final_hint or '无'}"
        )


def _result_missing_key_fields(tool_name: str, result: Dict[str, Any]) -> str:
    """Return a human-readable missing-field reason for partially useful results."""
    tool_name = str(tool_name or "")
    if tool_name in {"geolocation", "current_location", "get_location"}:
        content = result.get("content") or {}
        if result.get("ok") and not any(content.get(k) for k in ["city", "latitude", "longitude"]):
            return "定位工具成功但缺少城市或坐标字段"
    if tool_name == "search":
        if result.get("ok") and int(result.get("evidence_count", 0) or 0) <= 0 and not result.get("results"):
            return "搜索工具成功但没有可用搜索结果或证据"
        judge = result.get("evidence_judge") or {}
        if judge and not judge.get("enough", True):
            return "搜索证据不足，需要补充搜索或换关键词"
    if tool_name.startswith("memory"):
        if result.get("ok") and not (result.get("memories") or result.get("content") or result.get("summary")):
            return "记忆工具成功但没有返回有效记忆"
    return ""


def _rule_reflect(user_text: str, tool_name: str, result: Dict[str, Any], observation: Observation) -> ReflectionDecision:
    if result.get("requires_confirmation"):
        return ReflectionDecision(False, False, False, False, reason="工具需要用户确认", final_hint="向用户请求确认")

    missing = _result_missing_key_fields(tool_name, result)
    if missing:
        next_tool = "search" if tool_name == "search" else observation.next_hint
        return ReflectionDecision(False, True, False, True, reason=missing, next_tool_hint=next_tool)

    if not result.get("ok"):
        retry = bool(observation.retryable)
        # same tool failure should normally trigger replan rather than endless retry
        return ReflectionDecision(False, retry, retry, True, reason=observation.summary, next_tool_hint=observation.next_hint)

    if observation.goal_completed:
        return ReflectionDecision(True, False, False, False, reason=observation.summary, final_hint=observation.next_hint)

    # Successful but not complete: continue. If the observation does not have a tool hint, prefer search for information gaps.
    hint = observation.next_hint or ("search" if any(k in user_text for k in ["为什么", "怎么", "天气", "最新", "资料", "分析"]) else "")
    return ReflectionDecision(False, True, False, False, reason=observation.summary or "工具成功但用户目标未完成", next_tool_hint=hint)


def reflect_on_tool_result(
    *,
    user_text: str,
    tool_name: str,
    result: Dict[str, Any],
    observation: Observation,
    llm_config: Dict[str, Any],
    config: Dict[str, Any],
    recent_context: List[Dict[str, str]] | None = None,
) -> ReflectionDecision:
    """Reflect on whether a tool result completed the user's goal.

    Uses deterministic rules for common low-risk cases, and optional LLM reflection
    for ambiguous failures or partially relevant results.
    """
    refl_cfg = ((config.get("agent", {}) or {}).get("reflection", {}) or {})
    rule = _rule_reflect(user_text, tool_name, result, observation)
    # 稳定优先：默认规则反思；复杂任务 / deep search / 明显歧义时可自动启用轻量 LLM 反思。
    ambiguous = (
        not result.get("ok")
        or (tool_name == "search" and not observation.goal_completed)
        or (not observation.goal_completed and tool_name not in {"geolocation", "current_time"})
        or bool((result.get("evidence_judge") or {}).get("conflict"))
        or str(result.get("mode") or "") == "deep"
    )
    auto_complex = bool(refl_cfg.get("auto_for_complex", True)) and _looks_complex_for_reflection(user_text) and ambiguous
    auto_deep = bool(refl_cfg.get("auto_for_deep_research", True)) and (str(result.get("mode") or "") == "deep" or "deep" in str(result.get("category") or "")) and ambiguous
    use_llm_reflection = bool(refl_cfg.get("use_llm", False)) or auto_complex or auto_deep
    if not use_llm_reflection:
        return rule

    if not ambiguous:
        return rule

    system = """
你是 Agent 的工具结果反思器。判断当前工具结果是否完成用户目标，以及下一步应该做什么。
只输出 JSON，不要 Markdown。
格式：
{
  "goal_completed": false,
  "should_continue": true,
  "should_retry": false,
  "should_replan": false,
  "next_tool_hint": "search",
  "reason": "...",
  "final_hint": "..."
}
""".strip()
    payload = {
        "user_text": user_text,
        "tool_name": tool_name,
        "tool_result": result,
        "rule_observation": observation.to_prompt(),
        "recent_context": recent_context or [],
    }
    try:
        content = chat_with_llm(
            messages=[{"role": "system", "content": system}, {"role": "user", "content": json.dumps(payload, ensure_ascii=False)}],
            llm_config=llm_config,
            temperature=0.1,
            max_tokens=int(refl_cfg.get("max_tokens", 500)),
            timeout=int(llm_config.get("timeout", 120)),
        )
        data = extract_json(content) or {}
        return ReflectionDecision(
            goal_completed=bool(data.get("goal_completed", rule.goal_completed)),
            should_continue=bool(data.get("should_continue", rule.should_continue)),
            should_retry=bool(data.get("should_retry", rule.should_retry)),
            should_replan=bool(data.get("should_replan", rule.should_replan)),
            next_tool_hint=str(data.get("next_tool_hint") or rule.next_tool_hint),
            reason=str(data.get("reason") or rule.reason),
            final_hint=str(data.get("final_hint") or rule.final_hint),
        )
    except Exception as exc:
        log_exception("agent", "reflection_llm_failed", exc, config=config, extra={"tool": tool_name})
        return rule
