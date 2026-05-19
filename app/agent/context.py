from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any, Dict, List

from app.core.prompt_builder import build_system_prompt
from app.session.manager import format_session_state_for_prompt, get_recent_messages
from app.tools.core.registry import ToolRegistry
from app.workspace.loader import build_workspace_prompt
from app.workspace.memory import build_workspace_memory_prompt, read_workspace_file
from app.workspace.intelligence import select_workspace_files
from app.agent.planner import Plan
from app.memory.action_memory import action_memory_prompt
from app.skills.selector import select_relevant_skills


@dataclass
class RuntimeContext:
    config: Dict[str, Any]
    llm_config: Dict[str, Any]
    rag_config: Dict[str, Any]
    role_config: Dict[str, Any]
    user_text: str
    topic: str = "日常闲聊"
    related_memories: List[Dict[str, Any]] = field(default_factory=list)
    tool_results: List[Dict[str, Any]] = field(default_factory=list)
    plan: Plan | None = None

    def to_tool_context(self) -> Dict[str, Any]:
        return {
            "config": self.config,
            "llm_config": self.llm_config,
            "rag_config": self.rag_config,
            "role_config": self.role_config,
            "user_text": self.user_text,
            "topic": self.topic,
            "related_memories": self.related_memories,
            "tool_results": self.tool_results,
            "plan": self.plan,
        }


class ContextEngine:
    """动态构造 Agent 上下文。

    重点：不是把所有 Workspace/Skill/Memory 一次性塞进 Prompt，
    而是按当前输入和已调用工具动态选择。
    """

    def __init__(self, config: Dict[str, Any], registry: ToolRegistry) -> None:
        self.config = config
        self.registry = registry
        self.agent_config = config.get("agent", {})
        self.context_config = config.get("context", {})

    def infer_context_profile(self, ctx: RuntimeContext) -> Dict[str, Any]:
        text = str(ctx.user_text or "").strip()
        lowered = text.lower()
        has_tool_results = bool(ctx.tool_results)
        has_rag_result = any(r.get("tool") == "search" or "evidence_judge" in r for r in ctx.tool_results)

        simple_chat_patterns = ["你好", "嗨", "在吗", "谢谢", "哈哈", "晚安", "早上好", "中午好", "晚上好"]
        is_simple_chat = len(text) <= 12 and any(p in text for p in simple_chat_patterns)

        needs_search = bool(re.search(r"最新|新闻|今天|现在|官网|资料|查一下|搜索|价格|版本|发布时间|是谁|哪里|什么时候", text))
        technical = bool(re.search(r"代码|项目|部署|报错|配置|python|api|github|模型|重构|优化|agent|rag|tts|gpt|sovits", lowered))
        memory_related = bool(re.search(r"记得|记住|我的|偏好|常住|QQ|微信|手机|联系方式|以后|从现在开始", text))
        workspace_related = bool(re.search(r"工作区|项目背景|任务|知识库|笔记|保存|记录到", text))
        env_related = bool(re.search(r"电脑配置|本机配置|显卡|GPU|CPU|内存|能部署什么|当前时间|现在几点|今天日期|天气|气温|下雨|地理位置|我在哪", text, re.I))
        model_deployment_related = bool(re.search(r"能部署什么|跑什么.*模型|本地.*模型|大模型部署|llama\.cpp|量化|Q4|Q5|显存.*模型", text, re.I))
        delete_memory = bool(re.search(r"忘记|删除.*记忆|不要再记住|清除.*记忆", text, re.I))

        files = ["SOUL.md", "USER.md"]
        skills: List[str] = ["tts"]

        if not is_simple_chat:
            files.append("AGENTS.md")
        if technical:
            files.extend(["PROJECT.md", "TOOLS.md"])
        if memory_related:
            files.append("KNOWLEDGE.md")
            skills.append("memory")
        if workspace_related:
            files.extend(["PROJECT.md", "TASKS.md", "KNOWLEDGE.md"])
            skills.append("workspace")
        if needs_search or has_rag_result:
            skills.append("search")
        if env_related:
            files.append("TOOLS.md")
            if re.search(r"天气|气温|下雨|温度|风速|湿度|我这里|当地|本地", text, re.I):
                skills.append("weather")
            if re.search(r"时间|几点|日期", text, re.I):
                skills.append("time")
        if model_deployment_related:
            files.extend(["PROJECT.md", "TOOLS.md"])
            skills.append("model_deployment")
        if delete_memory:
            skills.append("memory")

        if re.search(r"skill|技能|OpenClaw|Claude Code|安装.*能力|下载.*能力|写.*能力", text, re.I):
            skills.append("skill_creator")

        if re.search(r"vlr\.gg|\bvlr\b|无畏契约|瓦罗兰特|瓦洛兰特|valorant|VCT", text, re.I):
            skills.append("valorant_vlr")

        if ctx.plan and ctx.plan.enabled:
            files.append("TASKS.md")
            skills.append("planning")

        # 工具结果出现后，只加载与结果相关的技能，避免 Prompt 膨胀。
        if has_tool_results:
            skills = list(set(skills + ["search" if has_rag_result else "memory"]))

        # Workspace Intelligence：在规则选择基础上再做一次主动选择。
        files = select_workspace_files(text, files)
        # 去重并保持顺序
        files = list(dict.fromkeys(files))
        skills = list(dict.fromkeys(skills))
        return {
            "is_simple_chat": is_simple_chat,
            "needs_search": needs_search,
            "technical": technical,
            "memory_related": memory_related,
            "workspace_related": workspace_related,
            "env_related": env_related,
            "model_deployment_related": model_deployment_related,
            "delete_memory": delete_memory,
            "files": files,
            "skills": skills,
        }

    def _tool_specs_text(self, profile: Dict[str, Any], user_text: str = "") -> str:
        # 只暴露少而精的默认工具；高级/底层工具在用户明确点名时才暴露。
        # 对稳定通用知识/教学解释类问题，临时隐藏 search，避免模型不必要地联网导致慢和泛答。
        max_chars = int(self.context_config.get("max_tool_specs_chars", 6000))
        specs = self.registry.list_tools(config=self.config, user_text=user_text, include_hidden=False)
        text_raw = str(user_text or "")
        explicit_search = bool(re.search(r"最新|新闻|今天|现在|官网|资料|查一下|搜索|价格|版本|发布时间|来源|引用|调研|对比|多个来源|可靠|天气|气温|下雨", text_raw, re.I))
        stable_explain = bool(re.search(r"介绍|解释|是什么|概念|定义|入门|基础|原理|讲一下|说一下", text_raw, re.I))
        if stable_explain and not explicit_search:
            specs = [s for s in specs if s.get("name") != "search"]
        text = json.dumps(specs, ensure_ascii=False, indent=2)
        return text if len(text) <= max_chars else text[:max_chars] + "\n...（工具定义过长，已截断）"

    def _tool_results_text(self, tool_results: List[Dict[str, Any]], max_chars: int | None = None) -> str:
        if not tool_results:
            return "暂无工具结果。"
        max_chars = max_chars or int(self.context_config.get("max_tool_results_chars", 4500))
        compact_results = []
        for item in tool_results[-int(self.context_config.get("max_tool_results", 4)):]:
            compact_results.append({
                "tool": item.get("tool"),
                "ok": item.get("ok"),
                "summary": item.get("summary"),
                "error": item.get("error"),
                "evidence_judge": item.get("evidence_judge"),
                "grounded_answer": item.get("grounded_answer"),
                "evidence_text": item.get("evidence_text"),
                "memories": item.get("memories"),
                "content": item.get("content"),
            })
        text = json.dumps(compact_results, ensure_ascii=False, indent=2)
        return text if len(text) <= max_chars else text[:max_chars] + "\n...（工具结果过长，已截断）"

    def _workspace_memory_prompt(self, profile: Dict[str, Any]) -> str:
        # 简单闲聊不塞完整 workspace memory；只保留 USER/SOUL 已经在 workspace prompt 里。
        if profile.get("is_simple_chat") and not profile.get("memory_related"):
            return ""
        return build_workspace_memory_prompt(self.config)

    def build_system_message(self, ctx: RuntimeContext, skill_names: List[str] | None = None) -> str:
        profile = self.infer_context_profile(ctx)
        selected_skills = list(skill_names or profile.get("skills") or self.agent_config.get("preload_skills", []))
        try:
            skill_cfg = (self.config.get("skills", {}) or {}).get("selection", {}) or {}
            semantic_limit = int(skill_cfg.get("max_prompt_skills", 4) or 4)
            semantic = select_relevant_skills(ctx.user_text, self.config, limit=semantic_limit)
            selected_skills.extend([item.skill.name for item in semantic if item.score >= int(skill_cfg.get("min_score", 30) or 30)])
        except Exception:
            pass
        selected_skills = list(dict.fromkeys(selected_skills))
        session_summary = format_session_state_for_prompt(self.config, ctx.topic)
        workspace_prompt = build_workspace_prompt(
            self.config,
            skill_names=selected_skills,
            file_names=profile.get("files"),
        )
        workspace_memory = self._workspace_memory_prompt(profile)
        role_prompt = build_system_prompt(
            role_config=ctx.role_config,
            current_topic=ctx.topic,
            topic_summary=session_summary,
            related_memories=ctx.related_memories if profile.get("memory_related") or not profile.get("is_simple_chat") else [],
            web_knowledge="",
            grounded_answer="",
            context_answer_hint="",
        )
        plan_text = ctx.plan.to_prompt() if ctx.plan else "本轮没有显式计划。"
        tool_results = self._tool_results_text(ctx.tool_results)

        runtime_rules = f"""
# Agent Runtime Rules
你是一个工具型 Agent Runtime，工作方式参考 Claude Code / OpenClaw 的轻量本地版本。

# Skill Package 规则：
- Skill 是能力包，不等于单个 Tool；它可以包含 SKILL.md、workflow.yaml、scripts/、references/、assets/。
- SKILL.md 是给 Agent 看的能力说明书；description 用于判断什么时候加载。
- 如果某个 Skill 没有 workflow，仍然可以根据 SKILL.md 的说明调用现有工具完成任务。
- workflow.yaml 是本项目的确定性扩展；Runtime 会优先自动执行可信 workflow。
- 下载或安装 Skill 不会自动执行 scripts/；只有本地可信 Skill 在 workflow.yaml 中显式声明 action=skill_python 且 metadata.local_agent.allow_skill_python=true 时，Runtime 才会执行该 Skill 包内的 Python 入口。
- 需要执行系统命令时仍必须走 exec/code_execution 等高风险工具并等待确认。
- 用户要求创建、下载、安装、启用、禁用、卸载 Skill 时，优先使用 skill_create / skill_install / skill_enable / skill_uninstall / skill_validate 等 Skill 管理工具。

# 一级 Intent Router 规则：
- 系统在进入通用 Agent Loop 前会优先处理“记住/忘记/位置/时间/健康检查/电脑配置”等确定性意图。
- 如果这些意图已经被 Runtime 处理，不要再重复调用 workspace_note、task_plan 或 search。
- 普通“记住/保存/以后记得”由 Memory Extractor 保存，绝对不要调用 workspace_note。
- GitHub/源码/代码架构调研优先使用 github_research skill；不要只做泛泛搜索。
- 当用户说 Transformer 且没有电力/电气上下文时，默认指人工智能里的 Transformer 神经网络架构，不要解释成电力变压器。

本项目启用了 Skill Workflow Engine：
- Skill 不只是提示词，也可以定义结构化 workflow。
- Runtime 会在合适场景下先执行 workflow，例如 weather=geolocation+search，model_deployment=system_info+分析。
- 如果当前工具结果来自 skill_workflow，请把它当作已完成的上游步骤，不要重复调用同类工具，除非观察结果说明信息不足。

你必须严格输出 JSON，不要输出 Markdown，不要输出解释。

可选动作：
1. 调用工具：
{{"action":"tool","tool":"search","args":{{"query":"...","mode":"auto"}},"topic":"...","reason":"..."}}

2. 最终回复：
{{"action":"final","answer":"...","topic":"...","confidence":0.0,"memory_should_update":false,"reason":"..."}}

重要规则：
- 只有 action=final 的 answer 才会展示给用户和语音朗读。
- 工具 JSON 是内部动作，不能写进 answer。
- 普通问候、情绪陪伴、自然闲聊，直接 final。
- 需要最新事实、外部资料、网页信息、官方文档、影视资料、价格、新闻、规则或不确定事实时，调用 search。search 的 mode 可用 auto/rag/deep，默认 auto；联网问题默认抓网页、排序并总结，不要输出搜索摘要列表。
- 上下文指代明显时，可调用 session_context。
- 用户问长期偏好、长期项目、你还记得吗，可调用 memory_search。
- 需要读取长期工作区设定时，可调用 workspace_read。
- 用户只是说“记住/保存/以后记得/帮我记”某个新事实时，不要调用 memory_update，也不要调用 workspace_note；保存新记忆由系统的 Memory Gate + Memory Extractor 自动处理。
- memory_update 只用于用户明确要求“修改/更新/更正/替换某条已有记忆”，且必须有记忆 ID 或明确已有记忆对象。
- 用户个人信息、偏好、联系方式、常住地、设备配置，只能交给长期记忆系统处理，不要调用 workspace_note。
- 如果用户说“忘记/删除/不要再记住/清除/取消记住”某条记忆，调用 memory_delete；不要只口头答应。
- 如果用户要求查看你记住了什么，优先调用 memory_search；明确要求列出所有记忆时可调用 memory_list。
- 如果用户问“我的电脑配置可以部署什么大模型/本地模型部署/llama.cpp 参数/量化推荐”，调用 system_info 获取硬件信息，然后按照 model_deployment skill 的方法分析；不要调用专用 model_advisor 工具。
- 如果用户问当前时间，调用 current_time。
- 如果用户问当前地点/我在哪里，调用 geolocation。
- 天气能力由 weather skill 提供，不再暴露单独 weather 工具。用户问天气时：有明确地点就调用 search 查询该地点天气；没有地点或说“我这里/当地/本地”，先调用 geolocation 获取/刷新 runtime_state.location，再用 search 查询该位置天气。geolocation 只是中间步骤，不能把定位结果当作天气答案。
- workspace_note 只用于项目设定、长期任务、技术文档、项目笔记等工作区内容。
- 只有用户明确要求“写入工作区/记录到任务/保存项目笔记/写进PROJECT或TASKS”时，才调用 workspace_note。
- 如果 workspace_note 需要确认，最终必须向用户请求确认，不要假装已经执行；不要暴露错误 JSON。
- 工具调用后必须观察结果，再决定 final 或重试；不要无限调用工具。
- 对复杂任务（写博客、整理文档、分析项目、部署教程、论文检查），可以先调用 task_plan 生成轻量计划，再按计划执行；信息足够时 final。
- 如果工具结果不足，要诚实说明不确定。
- 最终回复不要过短。除普通问候外，至少给出结论和几个关键点；技术/调研/配置类问题要有结构、有解释、有建议。

上下文选择画像：
{json.dumps(profile, ensure_ascii=False)}

可用工具：
{self._tool_specs_text(profile, ctx.user_text)}

当前计划：
{plan_text}

当前工具结果：
{tool_results}
""".strip()

        action_memory = action_memory_prompt(self.config, ctx.user_text)
        parts = [workspace_prompt, workspace_memory, action_memory, role_prompt, runtime_rules]
        return "\n\n".join(p for p in parts if p).strip()

    def build_initial_messages(self, ctx: RuntimeContext, skill_names: List[str] | None = None) -> List[Dict[str, str]]:
        chat_history = get_recent_messages(self.config, ctx.topic)
        return [
            {"role": "system", "content": self.build_system_message(ctx, skill_names=skill_names)},
            *chat_history,
            {"role": "user", "content": f"用户输入：\n{ctx.user_text}\n\n请输出下一步 JSON action。"},
        ]
