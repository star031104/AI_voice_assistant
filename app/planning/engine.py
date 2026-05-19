from __future__ import annotations

import json
import re
import time
from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional

from app.clients.llm import chat_with_llm
from app.memory.action_memory import retrieve_action_memory
from app.utils.json_utils import extract_json

PLAN_STATUSES = {"pending", "running", "done", "failed", "skipped"}


@dataclass
class DynamicPlanStep:
    step: int
    goal: str
    action: str
    tool: str = ""
    status: str = "pending"
    depends_on: List[int] = field(default_factory=list)
    success_criteria: str = ""
    input_data: Dict[str, Any] = field(default_factory=dict)
    output: Dict[str, Any] = field(default_factory=dict)
    failure_reason: str = ""
    next_steps: List[int] = field(default_factory=list)
    retry_count: int = 0
    started_at: str = ""
    finished_at: str = ""

    def mark_running(self, input_data: Dict[str, Any] | None = None) -> None:
        self.status = "running"
        self.started_at = time.strftime("%Y-%m-%d %H:%M:%S")
        if input_data:
            self.input_data = input_data

    def mark_done(self, output: Dict[str, Any] | None = None) -> None:
        self.status = "done"
        self.finished_at = time.strftime("%Y-%m-%d %H:%M:%S")
        if output:
            self.output = _compact(output)
        self.failure_reason = ""

    def mark_failed(self, reason: str = "", output: Dict[str, Any] | None = None) -> None:
        self.status = "failed"
        self.finished_at = time.strftime("%Y-%m-%d %H:%M:%S")
        self.failure_reason = reason or "步骤失败"
        if output:
            self.output = _compact(output)

    def mark_skipped(self, reason: str = "") -> None:
        self.status = "skipped"
        self.finished_at = time.strftime("%Y-%m-%d %H:%M:%S")
        self.failure_reason = reason or "已跳过"


@dataclass
class DynamicPlan:
    enabled: bool = False
    reason: str = ""
    strategy: str = "direct"
    steps: List[DynamicPlanStep] = field(default_factory=list)
    suggested_skills: List[str] = field(default_factory=list)
    suggested_tools: List[str] = field(default_factory=list)
    replan_count: int = 0
    execution_id: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "enabled": self.enabled,
            "reason": self.reason,
            "strategy": self.strategy,
            "suggested_skills": self.suggested_skills,
            "suggested_tools": self.suggested_tools,
            "replan_count": self.replan_count,
            "execution_id": self.execution_id,
            "steps": [asdict(s) for s in self.steps],
        }

    def to_prompt(self) -> str:
        if not self.enabled or not self.steps:
            return "本轮没有显式计划。"
        lines = [f"计划策略：{self.strategy}", f"计划原因：{self.reason}"]
        if self.suggested_skills:
            lines.append("建议 Skill：" + ", ".join(self.suggested_skills))
        if self.suggested_tools:
            lines.append("建议 Tool：" + ", ".join(self.suggested_tools))
        for s in self.steps:
            deps = f"；依赖：{s.depends_on}" if s.depends_on else ""
            nexts = f"；下一步：{s.next_steps}" if s.next_steps else ""
            criteria = f"；完成标准：{s.success_criteria}" if s.success_criteria else ""
            fail = f"；失败原因：{s.failure_reason}" if s.failure_reason else ""
            lines.append(f"{s.step}. [{s.status}] 目标：{s.goal}；动作：{s.action}；工具：{s.tool or '无'}{deps}{nexts}{criteria}{fail}")
        if self.replan_count:
            lines.append(f"重规划次数：{self.replan_count}")
        return "\n".join(lines)


@dataclass
class PlanExecutionState:
    plan: DynamicPlan
    history: List[Dict[str, Any]] = field(default_factory=list)

    def _find_step_for_tool(self, tool_name: str) -> Optional[DynamicPlanStep]:
        # Prefer a pending/running step that explicitly names the tool.
        for status in ["running", "pending"]:
            for step in self.plan.steps:
                if step.status == status and step.tool and _same_tool(step.tool, tool_name):
                    return step
        # Otherwise choose the first pending step with no tool but likely matching an action.
        for step in self.plan.steps:
            if step.status == "pending" and not step.tool:
                return step
        return None

    def mark_tool_started(self, tool_name: str, args: Dict[str, Any] | None = None) -> None:
        step = self._find_step_for_tool(tool_name)
        if not step:
            return
        step.mark_running({"tool": tool_name, "args": args or {}})
        self.history.append({"event": "step_started", "step": step.step, "tool": tool_name, "at": time.strftime("%Y-%m-%d %H:%M:%S")})

    def mark_tool_result(self, tool_name: str, result: Dict[str, Any]) -> None:
        step = self._find_step_for_tool(tool_name)
        if not step:
            return
        if result.get("ok"):
            step.mark_done(result)
            event = "step_done"
        else:
            step.retry_count += 1
            step.mark_failed(str(result.get("error") or result.get("summary") or "工具失败"), result)
            event = "step_failed"
        self.history.append({"event": event, "step": step.step, "tool": tool_name, "at": time.strftime("%Y-%m-%d %H:%M:%S"), "summary": result.get("summary"), "error": result.get("error")})

    def skip_blocked_steps(self) -> None:
        done = {s.step for s in self.plan.steps if s.status == "done"}
        failed = {s.step for s in self.plan.steps if s.status == "failed"}
        for step in self.plan.steps:
            if step.status != "pending":
                continue
            if any(dep in failed for dep in step.depends_on):
                step.mark_skipped("依赖步骤失败")
            elif step.depends_on and not all(dep in done for dep in step.depends_on):
                continue

    def next_ready_steps(self) -> List[DynamicPlanStep]:
        done = {s.step for s in self.plan.steps if s.status == "done"}
        return [s for s in self.plan.steps if s.status == "pending" and all(dep in done for dep in s.depends_on)]

    def to_prompt(self) -> str:
        ready = self.next_ready_steps()
        ready_text = ", ".join(str(s.step) for s in ready) or "无"
        return self.plan.to_prompt() + f"\n当前可执行步骤：{ready_text}"

    def to_dict(self) -> Dict[str, Any]:
        data = self.plan.to_dict()
        data["history"] = self.history[-20:]
        data["ready_steps"] = [s.step for s in self.next_ready_steps()]
        return data


def _compact(data: Dict[str, Any], max_chars: int = 1200) -> Dict[str, Any]:
    keep = {"ok", "tool", "summary", "error", "mode", "evidence_count", "evidence_judge", "grounded_answer", "content"}
    out = {k: v for k, v in (data or {}).items() if k in keep and v not in [None, "", []]}
    text = json.dumps(out, ensure_ascii=False)
    if len(text) > max_chars:
        out = {"summary": str(data.get("summary") or "")[:500], "truncated": True}
    return out


def _same_tool(a: str, b: str) -> bool:
    aliases = {
        
        "web_fetch": "search",
        "get_location": "geolocation",
        "current_location": "geolocation",
    }
    return aliases.get(a, a) == aliases.get(b, b)


def looks_complex_task(text: str) -> bool:
    text = str(text or "").strip()
    if len(text) >= 80:
        return True
    keywords = [
        "详细分析", "完整分析", "一步步", "规划", "方案", "优化", "重构", "部署", "实现", "修复", "检查", "对比",
        "写一篇", "生成一份", "整理", "总结一下", "项目", "代码", "论文", "博客", "github", "调研", "报告", "教程",
    ]
    return any(k.lower() in text.lower() for k in keywords)


def _action_memory_tools(config: Dict[str, Any], user_text: str) -> List[str]:
    tools: List[str] = []
    try:
        for item in retrieve_action_memory(config, user_text, limit=2):
            if item.get("success"):
                for tool in item.get("tools") or []:
                    if tool and tool not in tools:
                        tools.append(tool)
    except Exception:
        pass
    return tools[:5]


def _template_plan(user_text: str, config: Dict[str, Any] | None = None) -> DynamicPlan:
    config = config or {}
    text = str(user_text or "")
    lower = text.lower()
    if not looks_complex_task(text):
        return DynamicPlan(enabled=False, reason="简单任务，无需显式规划。")

    learned_tools = _action_memory_tools(config, text)
    def merge_tools(base: List[str]) -> List[str]:
        out = []
        for item in learned_tools + base:
            if item and item not in out:
                out.append(item)
        return out

    if any(k in lower for k in ["github", "代码", "项目", "重构", "源码"]):
        steps = [
            DynamicPlanStep(1, "明确项目对象和用户目标", "inspect_context", "session_search", success_criteria="知道要分析的项目或代码范围", next_steps=[2]),
            DynamicPlanStep(2, "获取项目资料、README 或源码线索", "retrieve_sources", "search", depends_on=[1], success_criteria="获得 README/文档/仓库链接或相关证据", next_steps=[3]),
            DynamicPlanStep(3, "分析架构、入口、关键模块和依赖关系", "analyze", "workspace_read", depends_on=[2], success_criteria="形成项目结构和关键链路判断", next_steps=[4]),
            DynamicPlanStep(4, "汇总问题、改进建议和下一步", "finalize", "", depends_on=[3], success_criteria="给出可执行结论"),
        ]
        return DynamicPlan(True, "检测到项目/代码类复杂任务，使用状态化动态计划。", "codebase_analysis", steps, ["project_refactor", "summarize"], merge_tools(["search", "workspace_read", "session_search"]))

    if any(k in text for k in ["调研", "对比", "综述", "多个来源", "可靠", "论文", "评估"]):
        steps = [
            DynamicPlanStep(1, "拆分调研问题和评价维度", "plan_queries", "", success_criteria="形成多角度查询", next_steps=[2]),
            DynamicPlanStep(2, "收集多来源证据", "deep_research", "search", depends_on=[1], success_criteria="获得多个来源的证据", next_steps=[3]),
            DynamicPlanStep(3, "交叉验证、识别冲突和不确定性", "cross_check", "", depends_on=[2], success_criteria="明确一致点、冲突点和不确定性", next_steps=[4]),
            DynamicPlanStep(4, "输出结构化结论和置信度", "finalize", "", depends_on=[3], success_criteria="包含来源、置信度和建议"),
        ]
        return DynamicPlan(True, "检测到研究/对比类复杂任务。", "deep_research", steps, ["search", "summarize"], merge_tools(["search"]))

    if any(k in text for k in ["博客", "文档", "教程", "PPT", "演示", "论文"]):
        steps = [
            DynamicPlanStep(1, "明确目标读者、输出形式和结构", "clarify_format", "", success_criteria="知道输出格式和重点", next_steps=[2]),
            DynamicPlanStep(2, "收集上下文和必要资料", "retrieve", "search", depends_on=[1], success_criteria="资料足够", next_steps=[3]),
            DynamicPlanStep(3, "生成大纲、章节和任务产物", "draft", "task_plan", depends_on=[2], success_criteria="形成初稿或任务产物", next_steps=[4]),
            DynamicPlanStep(4, "润色、补全并输出", "revise", "", depends_on=[3], success_criteria="内容完整可用"),
        ]
        return DynamicPlan(True, "检测到写作/文档类复杂任务。", "writing_workflow", steps, ["blog_writer", "paper_assistant", "summarize"], merge_tools(["search", "task_plan"]))

    return DynamicPlan(True, "检测到复杂请求，使用通用动态计划。", "general", [
        DynamicPlanStep(1, "明确用户目标", "inspect_context", "session_search", next_steps=[2]),
        DynamicPlanStep(2, "补充必要信息", "retrieve", "search", depends_on=[1], next_steps=[3]),
        DynamicPlanStep(3, "整合并回答", "finalize", "", depends_on=[2]),
    ], ["summarize"], merge_tools(["search", "session_search"]))


class DynamicPlanningEngine:
    def __init__(self, llm_config: Dict[str, Any] | None = None, config: Dict[str, Any] | None = None) -> None:
        self.llm_config = llm_config or {}
        self.config = config or {}

    def create_plan(self, user_text: str, observations: List[str] | None = None, tool_results: List[Dict[str, Any]] | None = None) -> DynamicPlan:
        planning_cfg = ((self.config.get("agent", {}) or {}).get("planning", {}) or {})
        if planning_cfg.get("enabled", True) is False:
            return DynamicPlan(False, "配置关闭规划。")
        use_llm = bool(planning_cfg.get("use_llm", False))
        if not use_llm:
            return _template_plan(user_text, self.config)

        system = """
你是动态任务规划器。请根据用户目标、已有观察、工具结果和历史行动经验，输出 JSON 计划。
只输出 JSON，不要 Markdown。
每个 step 必须包含完成标准、推荐工具、依赖关系和失败时的下一步建议。
格式：
{
  "enabled": true,
  "reason": "为什么需要计划",
  "strategy": "codebase_analysis|deep_research|writing_workflow|general|direct",
  "suggested_skills": ["..."],
  "suggested_tools": ["search"],
  "steps": [
    {"step": 1, "goal": "...", "action": "...", "tool": "search", "depends_on": [], "success_criteria": "...", "next_steps": [2]}
  ]
}
""".strip()
        try:
            payload = {
                "user_text": user_text,
                "observations": observations or [],
                "tool_results": tool_results or [],
                "action_memory": retrieve_action_memory(self.config, user_text, limit=3),
            }
            content = chat_with_llm(
                messages=[{"role": "system", "content": system}, {"role": "user", "content": json.dumps(payload, ensure_ascii=False)}],
                llm_config=self.llm_config,
                temperature=0.1,
                max_tokens=int(planning_cfg.get("max_tokens", 900)),
                timeout=int(self.llm_config.get("timeout", 120)),
            )
            data = extract_json(content) or {}
            steps: List[DynamicPlanStep] = []
            for idx, item in enumerate(data.get("steps") or [], 1):
                if not isinstance(item, dict):
                    continue
                steps.append(DynamicPlanStep(
                    step=int(item.get("step") or idx),
                    goal=str(item.get("goal") or ""),
                    action=str(item.get("action") or ""),
                    tool=str(item.get("tool") or ""),
                    depends_on=[int(x) for x in (item.get("depends_on") or []) if str(x).isdigit()],
                    success_criteria=str(item.get("success_criteria") or ""),
                    next_steps=[int(x) for x in (item.get("next_steps") or []) if str(x).isdigit()],
                    input_data=item.get("input_data") if isinstance(item.get("input_data"), dict) else {},
                ))
            if not steps:
                return _template_plan(user_text, self.config)
            return DynamicPlan(
                enabled=bool(data.get("enabled", True)),
                reason=str(data.get("reason") or ""),
                strategy=str(data.get("strategy") or "general"),
                steps=steps,
                suggested_skills=[str(x) for x in data.get("suggested_skills") or []],
                suggested_tools=[str(x) for x in data.get("suggested_tools") or []],
            )
        except Exception:
            return _template_plan(user_text, self.config)

    def create_execution_state(self, plan: DynamicPlan) -> PlanExecutionState:
        if plan.enabled and not plan.execution_id:
            plan.execution_id = f"plan_{int(time.time() * 1000)}"
        return PlanExecutionState(plan=plan)

    def replan(self, user_text: str, previous_plan: DynamicPlan, observations: List[str], tool_results: List[Dict[str, Any]]) -> DynamicPlan:
        new_plan = self.create_plan(user_text, observations=observations, tool_results=tool_results)
        new_plan.replan_count = int(previous_plan.replan_count or 0) + 1
        if not new_plan.reason:
            new_plan.reason = "根据工具结果和观察进行重规划。"
        return new_plan
