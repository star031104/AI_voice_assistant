from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field
from typing import Any, Dict, List

from app.agent.actions import AgentAction, parse_agent_action
from app.agent.context import ContextEngine, RuntimeContext
from app.agent.observation import observe_tool_result
from app.agent.reflection import reflect_on_tool_result
from app.planning.engine import DynamicPlanningEngine
from app.planning.executor import PlanStepExecutor
from app.clients.llm import chat_with_llm
from app.tools.core.registry import ToolRegistry
from app.tasks.manager import create_task
from app.skills.selector import select_workflow_skills
from app.skills.executor import SkillWorkflowExecutor
from app.core.final_reply import safe_final_reply
from app.utils.logging import log_event, log_exception
from app.runtime.state import set_last_plan
from app.agent.tool_phase import run_tool_phase
from app.agent.reflection_phase import run_reflection_phase
from app.agent.intent_router import route_intent


from app.agent.final_phase import AgentResult, _compact_json, _direct_answer_from_tool, _natural_final_fallback, apply_evidence_caution


def _infer_topic_from_text(user_text: str, default_topic: str) -> str:
    text = str(user_text or "")
    low = text.lower()
    if any(k in text for k in ["天气", "气温", "温度", "下雨", "降雨", "湿度", "风速"]):
        return "天气"
    if any(k in text for k in ["我现在在哪", "我现在在哪里", "当前位置", "当前地点", "地理位置", "我在哪"]):
        return "用户位置"
    if any(k in text for k in ["系统状态", "自检", "健康检查", "检查系统", "项目状态"]):
        return "系统自检"
    if any(k.lower() in low for k in ["电脑配置", "本机配置", "gpu", "显卡", "cpu", "内存"]):
        return "电脑配置分析"
    if any(k in text for k in ["调研", "对比", "架构", "框架", "最新"]):
        return "资料调研"
    if any(k in text for k in ["博客", "教程", "文档", "文章"]):
        return "任务写作"
    return default_topic or "日常闲聊"


def _extract_wttr_weather_answer(tool_results: List[Dict[str, Any]], user_text: str = "") -> str:
    """Return a deterministic weather answer from wttr.in JSON if available."""
    for item in tool_results or []:
        if item.get("tool") != "web_fetch" or not item.get("ok"):
            continue
        url = str(item.get("url") or "")
        if "wttr.in" not in url:
            continue
        raw = item.get("content") or ""
        try:
            data = json.loads(str(raw))
        except Exception:
            continue
        current = (data.get("current_condition") or [{}])[0]
        area = (data.get("nearest_area") or [{}])[0]
        area_name = ((area.get("areaName") or [{}])[0].get("value") if isinstance(area.get("areaName"), list) else "") or "当地"
        region = ((area.get("region") or [{}])[0].get("value") if isinstance(area.get("region"), list) else "") or ""
        country = ((area.get("country") or [{}])[0].get("value") if isinstance(area.get("country"), list) else "") or ""
        location = "，".join([x for x in [area_name, region, country] if x]) or "当地"
        desc = ((current.get("lang_zh") or current.get("weatherDesc") or [{}])[0].get("value") if isinstance(current.get("lang_zh") or current.get("weatherDesc"), list) else "") or "天气状况未知"
        temp = current.get("temp_C")
        feels = current.get("FeelsLikeC")
        humidity = current.get("humidity")
        wind = current.get("windspeedKmph")
        precip = current.get("precipMM")
        parts = [f"{location}现在{desc}"]
        if temp not in [None, ""]:
            parts.append(f"气温约 {temp}℃")
        if feels not in [None, ""]:
            parts.append(f"体感约 {feels}℃")
        if humidity not in [None, ""]:
            parts.append(f"湿度约 {humidity}%")
        if wind not in [None, ""]:
            parts.append(f"风速约 {wind} km/h")
        rain_note = ""
        try:
            precip_f = float(precip or 0)
            rain_note = "有降雨记录，建议带伞。" if precip_f > 0 else "暂时没有明显降雨记录，通常不必特意带伞。"
        except Exception:
            rain_note = "降雨概率不明确，出门前可以再看一眼实时天气。"
        return "，".join(parts) + "。" + rain_note
    return ""


def _direct_answer_from_workflow(skill_name: str, tool_results: List[Dict[str, Any]], user_text: str = "") -> str:
    name = str(skill_name or "")
    if name == "weather":
        answer = _extract_wttr_weather_answer(tool_results, user_text=user_text)
        if answer:
            return answer
        for item in reversed(tool_results or []):
            if item.get("tool") == "search" and item.get("ok"):
                direct = _direct_answer_from_tool("search", item, user_text)
                if direct:
                    return direct
        if any((r.get("workflow_step") == "ask_city") for r in tool_results or []):
            return "我现在没法自动确定你所在的城市。你告诉我城市名后，我就可以继续查天气。"
    if name == "valorant_vlr":
        for item in reversed(tool_results or []):
            if item.get("source") == "valorant_vlr" and item.get("answer"):
                return str(item.get("answer") or "")
    return ""

def run_agent(
    user_text: str,
    config: Dict[str, Any],
    llm_config: Dict[str, Any],
    role_config: Dict[str, Any],
    related_memories: List[Dict[str, Any]],
    registry: ToolRegistry,
    default_topic: str = "日常闲聊"
) -> AgentResult:
    agent_config = config.get("agent", {})
    max_steps = int(agent_config.get("max_steps", 4))
    max_tool_calls = int(agent_config.get("max_tool_calls", max_steps))
    max_retries = int(agent_config.get("max_tool_retries", 1))

    round_start = time.perf_counter()
    log_event("agent", "round_started", {"user_text": user_text}, config)

    route = route_intent(user_text)
    original_user_text = user_text
    if route.rewritten_text:
        user_text = route.rewritten_text
    inferred_topic = route.topic if route.topic != "日常闲聊" else _infer_topic_from_text(user_text, default_topic)

    # 一级 Intent Router：最高优先级处理确定性或敏感意图，避免简单请求被过度规划/误选工具。
    if route.intent == "memory_create":
        log_event("agent", "intent_router_memory_create", route.to_dict(), config)
        return AgentResult(
            answer="好的，我已经记住啦。",
            topic=route.topic,
            memory_should_update=True,
            tool_results=[],
            raw_actions=[{"action": "intent_router", **route.to_dict()}],
            plan="一级 Intent Router：保存新记忆交给 Memory Gate + Memory Extractor，不调用工具。",
            observations=[route.reason],
        )

    if route.should_bypass_agent and route.direct_tool:
        log_event("agent", "intent_router_direct_tool", route.to_dict(), config)
        context = {
            "config": config,
            "llm_config": llm_config,
            "rag_config": config.get("rag", {}),
            "role_config": role_config,
            "user_text": original_user_text,
            "topic": route.topic,
            "related_memories": related_memories,
            "tool_results": [],
        }
        result = registry.run(route.direct_tool, route.tool_args or {}, context)
        if result.get("requires_confirmation"):
            return AgentResult(
                answer=result.get("message") or f"我准备调用 {route.direct_tool}，需要你确认。回复“确认”继续，或回复“取消”。",
                topic=route.topic,
                memory_should_update=False,
                tool_results=[result],
                raw_actions=[{"action": "intent_router", **route.to_dict()}],
                plan=f"一级 Intent Router：{route.reason}",
                observations=[result.get("summary", "")],
                pending_confirmation=result.get("pending_tool") or {"tool": route.direct_tool, "args": route.tool_args or {}},
            )
        direct = _direct_answer_from_tool(route.direct_tool, result, original_user_text)
        if not direct:
            fallback_prompt = f"用户问题：{original_user_text}\n工具结果：{_compact_json(result)}\n请用自然语言回答。"
            direct = _natural_final_fallback([{"role": "user", "content": fallback_prompt}], llm_config, agent_config, reason=f"intent router direct tool {route.direct_tool}")
        return AgentResult(
            answer=safe_final_reply(apply_evidence_caution(direct, [result])).strip(),
            topic=route.topic,
            memory_should_update=False,
            tool_results=[result],
            raw_actions=[{"action": "intent_router", **route.to_dict()}],
            plan=f"一级 Intent Router：{route.reason}",
            observations=[result.get("summary", "")],
        )

    plan = DynamicPlanningEngine(llm_config=llm_config, config=config).create_plan(user_text)
    plan_state = DynamicPlanningEngine(llm_config=llm_config, config=config).create_execution_state(plan) if getattr(plan, "enabled", False) else None
    if plan_state:
        try:
            set_last_plan(config, plan_state.to_dict())
        except Exception:
            pass
    persisted_task_id = ""
    task_cfg = (agent_config.get("tasks", {}) or {})
    if plan.enabled and task_cfg.get("auto_persist", True):
        try:
            task_item = create_task(config, goal=user_text, plan=[s.__dict__ for s in plan.steps], source="agent_planner")
            persisted_task_id = task_item.get("id", "")
            log_event("agent", "task_persisted", {"task_id": persisted_task_id, "goal": user_text}, config)
        except Exception as exc:
            log_exception("agent", "task_persist_failed", exc, config=config, extra={"goal": user_text})
    ctx = RuntimeContext(
        config=config,
        llm_config=llm_config,
        rag_config=config.get("rag", {}),
        role_config=role_config,
        user_text=user_text,
        topic=inferred_topic,
        related_memories=related_memories,
        plan=plan,
    )
    context_engine = ContextEngine(config, registry)
    messages = context_engine.build_initial_messages(ctx)

    tool_results: List[Dict[str, Any]] = []
    raw_actions: List[Dict[str, Any]] = []
    observations: List[str] = []
    tool_retry_count: Dict[str, int] = {}
    last_topic = inferred_topic
    tool_call_count = 0
    memory_should_update = False

    # Skill Workflow Engine：结构化 Skill 可以在进入通用 Agent Loop 前
    # 直接编排多个 Tool。这样天气、健康检查、本地模型部署等流程
    # 不再完全依赖模型“自己记住下一步”，而是由 Runtime 按 Skill workflow 执行。
    workflow_cfg = (config.get("skills", {}) or {}).get("workflow_engine", {}) or {}
    if workflow_cfg.get("enabled", True):
        try:
            if route.force_skill:
                from app.skills.loader import load_workflow_skills
                skill = load_workflow_skills(config).get(route.force_skill)
                selections = []
                if skill:
                    from app.skills.models import SkillSelection
                    selections = [SkillSelection(skill=skill, score=9999, reason=f"intent router forced skill: {route.force_skill}")]
            else:
                selections = select_workflow_skills(user_text, config, limit=int(workflow_cfg.get("max_selected", 1) or 1))
        except Exception as exc:
            selections = []
            log_exception("agent", "skill_workflow_select_failed", exc, config=config, extra={"user_text": user_text})

        if selections:
            selection = selections[0]
            executor = SkillWorkflowExecutor(registry)
            wf_result = executor.execute(selection.skill, user_text=user_text, context=ctx.to_tool_context())
            tool_results.extend(wf_result.tool_results)
            if plan_state:
                for _wf_item in wf_result.tool_results:
                    plan_state.mark_tool_result(str(_wf_item.get("tool") or ""), _wf_item)
                plan_state.skip_blocked_steps()
                try:
                    set_last_plan(config, plan_state.to_dict())
                except Exception:
                    pass
            observations.extend(wf_result.observations)
            ctx.tool_results = tool_results
            raw_actions.append({
                "action": "skill_workflow",
                "skill": selection.skill.name,
                "score": selection.score,
                "ok": wf_result.ok,
                "completed": wf_result.completed,
            })
            log_event("agent", "skill_workflow_finished", {
                "skill": selection.skill.name,
                "ok": wf_result.ok,
                "completed": wf_result.completed,
                "tool_count": len(wf_result.tool_results),
                "error": wf_result.error,
            }, config)

            if wf_result.pending_confirmation:
                message = (wf_result.tool_results[-1].get("message") if wf_result.tool_results else "") or f"我准备执行 {wf_result.pending_confirmation.get('tool')}，需要你确认。回复“确认”继续，或回复“取消”。"
                return AgentResult(
                    answer=message,
                    topic=last_topic or default_topic,
                    memory_should_update=memory_should_update,
                    tool_results=tool_results,
                    raw_actions=raw_actions,
                    plan=((plan_state.to_prompt() if plan_state else plan.to_prompt()) + (f"\n持久化任务ID：{persisted_task_id}" if persisted_task_id else "")),
                    observations=observations,
                    pending_confirmation=wf_result.pending_confirmation,
                )

            if wf_result.tool_results and wf_result.completed:
                direct_workflow_answer = _direct_answer_from_workflow(selection.skill.name, tool_results, user_text)
                if direct_workflow_answer:
                    return AgentResult(
                        answer=safe_final_reply(apply_evidence_caution(direct_workflow_answer, tool_results)).strip(),
                        topic=last_topic or default_topic,
                        memory_should_update=memory_should_update,
                        tool_results=tool_results,
                        raw_actions=raw_actions,
                        plan=((plan_state.to_prompt() if plan_state else plan.to_prompt()) + (f"\n持久化任务ID：{persisted_task_id}" if persisted_task_id else "")),
                        observations=observations,
                    )
                workflow_prompt = (
                    "下面是 Skill Workflow Engine 已经执行完成的结构化工具流程。\n"
                    f"用户原始问题：{user_text}\n"
                    f"Skill：{selection.skill.name} v{selection.skill.version}\n"
                    f"执行结果：\n{wf_result.to_prompt()}\n\n"
                    f"最终回复要求：{wf_result.final_instruction}\n"
                    "请只输出给用户看的自然语言最终回复，不要输出 JSON，不要提内部 workflow、step、tool。"
                )
                answer = _natural_final_fallback(messages + [{"role": "user", "content": workflow_prompt}], llm_config, agent_config, reason=f"skill workflow {selection.skill.name} completed")
                return AgentResult(
                    answer=safe_final_reply(apply_evidence_caution(answer, tool_results)).strip(),
                    topic=last_topic or default_topic,
                    memory_should_update=memory_should_update,
                    tool_results=tool_results,
                    raw_actions=raw_actions,
                    plan=((plan_state.to_prompt() if plan_state else plan.to_prompt()) + (f"\n持久化任务ID：{persisted_task_id}" if persisted_task_id else "")),
                    observations=observations,
                )

            # Workflow 没有完成时，把结果注入通用 Agent Loop，让模型继续规划。
            if wf_result.tool_results:
                messages.append({
                    "role": "user",
                    "content": (
                        "Skill Workflow 已执行但目标未完全完成。请基于以下结果继续输出 JSON action。\n"
                        f"{wf_result.to_prompt()}"
                    ),
                })


    # PlanStep Executor：让状态化计划真正驱动一部分工具执行，而不是只作为提示文本。
    plan_exec_cfg = ((agent_config.get("planning", {}) or {}).get("step_executor", {}) or {})
    if plan_state and plan_exec_cfg.get("enabled", True):
        try:
            plan_exec = PlanStepExecutor(registry).execute_ready_steps(
                plan_state=plan_state,
                user_text=user_text,
                context=ctx.to_tool_context(),
                config=config,
                max_steps=int(plan_exec_cfg.get("max_steps_per_turn", 2) or 2),
            )
            if plan_exec.executed:
                tool_results.extend(plan_exec.executed)
                ctx.tool_results = tool_results
                for _item in plan_exec.executed:
                    observations.append(observe_tool_result(str(_item.get("tool") or ""), _item, user_text=user_text).to_prompt())
                try:
                    set_last_plan(config, plan_state.to_dict())
                except Exception:
                    pass
                messages.append({
                    "role": "user",
                    "content": (
                        "PlanStep Executor 已按计划执行了部分工具步骤。请基于这些结果继续输出 JSON action；"
                        "如果用户目标已经完成，请输出 final。\n" + plan_exec.to_prompt()
                    ),
                })
                for _item in plan_exec.executed:
                    if _item.get("requires_confirmation"):
                        pending = _item.get("pending_tool") or {"tool": _item.get("tool"), "args": _item.get("args") or {}}
                        return AgentResult(
                            answer=_item.get("message") or f"计划步骤需要调用 {_item.get('tool')}，请确认后继续。",
                            topic=last_topic or default_topic,
                            memory_should_update=memory_should_update,
                            tool_results=tool_results,
                            raw_actions=raw_actions,
                            plan=(plan_state.to_prompt() + (f"\n持久化任务ID：{persisted_task_id}" if persisted_task_id else "")),
                            observations=observations,
                            pending_confirmation=pending,
                        )
        except Exception as exc:
            log_exception("agent", "plan_step_executor_failed", exc, config=config, extra={"user_text": user_text})

    for step in range(max_steps):
        try:
            llm_start = time.perf_counter()
            content = chat_with_llm(
                messages=messages,
                llm_config=llm_config,
                temperature=agent_config.get("temperature", 0.1),
                max_tokens=agent_config.get("max_tokens", 800),
                timeout=agent_config.get("request_timeout", 120),
            )
            log_event("agent", "llm_action_received", {"step": step + 1, "elapsed_ms": round((time.perf_counter() - llm_start) * 1000, 2), "content_preview": content[:500]}, config)
        except Exception as exc:
            log_exception("agent", "llm_action_failed", exc, config=config, extra={"step": step + 1})
            answer = _natural_final_fallback(messages, llm_config, agent_config, reason="LLM action failed")
            return AgentResult(answer=answer, topic=last_topic, memory_should_update=memory_should_update, tool_results=tool_results, raw_actions=raw_actions, plan=((plan_state.to_prompt() if plan_state else plan.to_prompt()) + (f"\n持久化任务ID：{persisted_task_id}" if persisted_task_id else "")), observations=observations)

        action = parse_agent_action(content, default_topic=last_topic)
        raw_actions.append(action.raw or {"raw_content": content})
        last_topic = action.topic or last_topic or default_topic
        ctx.topic = last_topic
        memory_should_update = memory_should_update or bool(action.memory_should_update)

        if action.action == "tool":
            tool_name = action.tool
            args = action.args or {}

            if not tool_name:
                messages.append({"role": "assistant", "content": content})
                messages.append({"role": "user", "content": "工具动作缺少 tool 名称。请修正 JSON action，或者直接 final。"})
                continue

            if tool_call_count >= max_tool_calls:
                answer = _natural_final_fallback(messages, llm_config, agent_config, reason="达到最大工具调用次数")
                return AgentResult(answer=answer, topic=last_topic or default_topic, memory_should_update=memory_should_update, tool_results=tool_results, raw_actions=raw_actions, plan=((plan_state.to_prompt() if plan_state else plan.to_prompt()) + (f"\n持久化任务ID：{persisted_task_id}" if persisted_task_id else "")), observations=observations)

            tool_call_count += 1
            if plan_state:
                plan_state.mark_tool_started(tool_name, args)
            tool_phase = run_tool_phase(
                registry=registry,
                tool_name=tool_name,
                args=args,
                context=ctx.to_tool_context(),
                config=config,
            )
            result = tool_phase.result
            if plan_state:
                plan_state.mark_tool_result(tool_name, result)
                plan_state.skip_blocked_steps()
                try:
                    set_last_plan(config, plan_state.to_dict())
                except Exception:
                    pass
            tool_results.append(result)
            ctx.tool_results = tool_results

            if result.get("requires_confirmation"):
                message = result.get("message") or f"我准备调用 {tool_name}，需要你确认。回复“确认”继续，或回复“取消”。"
                log_event("agent", "round_waiting_confirmation", {"tool": tool_name, "args": args}, config)
                return AgentResult(
                    answer=message,
                    topic=last_topic or default_topic,
                    memory_should_update=memory_should_update,
                    tool_results=tool_results,
                    raw_actions=raw_actions,
                    plan=((plan_state.to_prompt() if plan_state else plan.to_prompt()) + (f"\n持久化任务ID：{persisted_task_id}" if persisted_task_id else "")),
                    observations=observations,
                    pending_confirmation=result.get("pending_tool") or {"tool": tool_name, "args": args},
                )

            obs = observe_tool_result(tool_name, result, user_text=user_text)
            reflection = reflect_on_tool_result(
                user_text=user_text,
                tool_name=tool_name,
                result=result,
                observation=obs,
                llm_config=llm_config,
                config=config,
                recent_context=messages[-4:],
            )
            observations.append(obs.to_prompt())
            observations.append(reflection.to_prompt())

            key = f"{tool_name}:{json.dumps(args, ensure_ascii=False, sort_keys=True)}"
            tool_retry_count[key] = tool_retry_count.get(key, 0) + 1
            can_retry = (obs.retryable or reflection.should_retry) and tool_retry_count[key] <= max_retries

            if reflection.should_replan:
                try:
                    plan = DynamicPlanningEngine(llm_config=llm_config, config=config).replan(user_text, plan, observations, tool_results)
                    plan_state = DynamicPlanningEngine(llm_config=llm_config, config=config).create_execution_state(plan)
                    try:
                        set_last_plan(config, plan_state.to_dict())
                    except Exception:
                        pass
                    ctx.plan = plan
                    messages.append({"role": "user", "content": "已根据工具观察重规划：\n" + (plan_state.to_prompt() if plan_state else plan.to_prompt())})
                except Exception as exc:
                    log_exception("agent", "dynamic_replan_failed", exc, config=config)

            log_event(
                "agent",
                "tool_observed",
                {
                    "step": step + 1,
                    "tool": tool_name,
                    "ok": result.get("ok"),
                    "summary": result.get("summary"),
                    "observation": obs.to_prompt(),
                    "reflection": reflection.to_prompt(),
                    "can_retry": can_retry,
                },
                config,
            )

            direct_answer = _direct_answer_from_tool(tool_name, result, user_text)
            if direct_answer and getattr(obs, "direct_answer_allowed", False) and reflection.goal_completed:
                log_event(
                    "agent",
                    "round_finished_by_direct_tool_answer",
                    {
                        "topic": last_topic,
                        "tool": tool_name,
                        "tool_calls": tool_call_count,
                        "elapsed_ms": round((time.perf_counter() - round_start) * 1000, 2),
                        "answer_preview": direct_answer[:300],
                    },
                    config,
                )
                return AgentResult(
                    answer=safe_final_reply(direct_answer).strip(),
                    topic=last_topic or default_topic,
                    memory_should_update=memory_should_update,
                    tool_results=tool_results,
                    raw_actions=raw_actions,
                    plan=((plan_state.to_prompt() if plan_state else plan.to_prompt()) + (f"\n持久化任务ID：{persisted_task_id}" if persisted_task_id else "")),
                    observations=observations,
                )

            messages.append({"role": "assistant", "content": json.dumps(action.raw or {"action": "tool", "tool": tool_name, "args": args}, ensure_ascii=False)})
            messages.append(
                {
                    "role": "user",
                    "content": (
                        f"工具 {tool_name} 的执行结果：\n{_compact_json(result)}\n\n"
                        f"{obs.to_prompt()}\n\n"
                        f"重试额度：{'还有' if can_retry else '没有'}。\n"
                        "请继续输出 JSON action。若信息足够，请输出 final；若工具失败且没有重试必要，请用自然语言诚实说明。"
                    ),
                }
            )
            continue

        # final answer. 只允许自然语言进入用户显示和 TTS。
        answer = action.answer.strip()
        if not answer:
            answer = _natural_final_fallback(messages, llm_config, agent_config, reason="final answer empty or malformed")
        safe_answer = safe_final_reply(answer, fallback="")
        if not safe_answer:
            safe_answer = _natural_final_fallback(messages, llm_config, agent_config, reason="final answer looked unsafe")
        answer = apply_evidence_caution(safe_answer, tool_results)
        if not answer:
            answer = "我现在有点没组织好语言，可以再说一遍你的问题吗？"

        log_event(
            "agent",
            "round_finished",
            {
                "topic": last_topic,
                "tool_calls": tool_call_count,
                "elapsed_ms": round((time.perf_counter() - round_start) * 1000, 2),
                "answer_preview": answer[:300],
                "memory_should_update": memory_should_update,
            },
            config,
        )
        return AgentResult(
            answer=safe_final_reply(answer).strip(),
            topic=last_topic or default_topic,
            memory_should_update=memory_should_update,
            tool_results=tool_results,
            raw_actions=raw_actions,
            plan=((plan_state.to_prompt() if plan_state else plan.to_prompt()) + (f"\n持久化任务ID：{persisted_task_id}" if persisted_task_id else "")),
            observations=observations,
        )

    answer = apply_evidence_caution(_natural_final_fallback(messages, llm_config, agent_config, reason="达到最大 Agent 步数"), tool_results)
    log_event("agent", "round_finished_by_max_steps", {"tool_calls": tool_call_count, "answer_preview": answer[:300]}, config)
    return AgentResult(
        answer=safe_final_reply(answer).strip(),
        topic=last_topic or default_topic,
        memory_should_update=True or memory_should_update,
        tool_results=tool_results,
        raw_actions=raw_actions,
        plan=((plan_state.to_prompt() if plan_state else plan.to_prompt()) + (f"\n持久化任务ID：{persisted_task_id}" if persisted_task_id else "")),
        observations=observations,
    )
