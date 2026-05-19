from typing import Any, Dict, List


def format_memories_for_prompt(memories: List[Dict[str, Any]]) -> str:
    if not memories:
        return "暂无相关长期记忆。"

    lines = []
    for memory in memories:
        status = memory.get("status", "active")
        note = ""
        if status == "aging":
            note = "；该记忆可能已经发生变化"
        elif status == "superseded":
            note = "；该记忆已被新信息替代"

        tags = memory.get("semantic_tags") or []
        tag_text = f"；标签:{','.join(tags)}" if tags else ""
        lines.append(
            f"- [{memory.get('topic', 'general')}; 状态{status}; 权重{memory.get('weight', 0.5)}{tag_text}] "
            f"{memory.get('content', '')}{note}"
        )
    return "\n".join(lines)


def build_system_prompt(
    role_config: Dict[str, Any],
    current_topic: str = "日常闲聊",
    topic_summary: str = "",
    related_memories: List[Dict[str, Any]] | str | None = None,
    web_knowledge: str = "",
    grounded_answer: str = "",
    context_answer_hint: str = "",
) -> str:
    role_name = role_config.get("name", "AI助手")
    identity = role_config.get("identity", "")
    speaking_style = role_config.get("speaking_style", "")
    reply_rules = role_config.get("reply_rules", "")

    if isinstance(related_memories, list):
        memory_text = format_memories_for_prompt(related_memories)
    else:
        memory_text = related_memories or "暂无相关长期记忆。"

    prompt = f"""
你当前扮演的角色是：{role_name}

【角色设定】
{identity}

【说话风格】
{speaking_style}

【回复规则】
{reply_rules}

【当前话题】
{current_topic}

【当前话题状态】
{topic_summary if topic_summary else "暂无明确话题状态。"}

【可用长期记忆】
{memory_text}

【上下文回答提示】
{context_answer_hint if context_answer_hint else "暂无上下文回答提示。"}

【联网检索信息】
{web_knowledge if web_knowledge else "本轮没有使用联网检索信息。"}

【证据核查答案】
{grounded_answer if grounded_answer else "本轮没有证据核查答案。"}

【最终回复要求】
1. 你要优先根据“上下文回答提示”“证据核查答案”“联网检索信息”“长期记忆”回答。
2. 如果上下文已经足够回答，就不要表现得像重新搜索过。
3. 如果使用了联网信息，最终回复只说结论，不要输出 [S1]、[S2]、来源编号、链接编号。
4. 不要输出 Markdown 表格。
5. 不要输出代码块，除非用户明确要求代码。
6. 不要使用颜文字、emoji 或复杂特殊符号。
7. 回复要适合语音朗读，尽量自然、口语化。
8. 不要编造来源、日期、人物关系或作品信息。
9. 如果不确定，要直接说明不确定，不要硬编。
10. 回答要尽量简洁，但事实类问题要说清楚。
"""
    return prompt.strip()
