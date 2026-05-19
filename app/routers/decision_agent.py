import json
import re

from app.clients.llm import chat_with_llm


SYSTEM_PROMPT = """
你是 AI 助手系统中的“统一决策 Agent”。

你的任务：

1. 判断当前问题属于什么话题
2. 判断上下文是否已经足够回答
3. 判断是否需要联网搜索
4. 提取关键实体
5. 给出搜索类别
6. 给出搜索关键词

你必须严格输出 JSON。
不要输出解释。
不要输出 Markdown。
"""


def decide_next_action(
    user_text,
    recent_messages,
    topic_state,
    related_memories,
    llm_config
):
    messages = [
        {
            "role": "system",
            "content": SYSTEM_PROMPT
        },
        {
            "role": "user",
            "content": f"""
用户输入：
{user_text}

最近对话：
{recent_messages}

话题状态：
{topic_state}

长期记忆：
{related_memories}

请输出：

{{
  "topic": "...",
  "confidence": 0.0,
  "entities": [],
  "context_sufficient": true,
  "need_search": false,
  "search_category": "...",
  "search_query": "...",
  "reason": "...",
  "context_answer_hint": "..."
}}
"""
        }
    ]

    try:
        result = chat_with_llm(
            messages=messages,
            llm_config=llm_config
        )

        match = re.search(r"\{[\s\S]*\}", result)

        if not match:
            raise ValueError("未找到JSON")

        data = json.loads(match.group())

        return {
            "topic": data.get("topic", "日常闲聊"),
            "confidence": data.get("confidence", 0.5),
            "entities": data.get("entities", []),
            "context_sufficient": data.get("context_sufficient", False),
            "need_search": data.get("need_search", False),
            "search_category": data.get("search_category", "其他"),
            "search_query": data.get("search_query", ""),
            "reason": data.get("reason", ""),
            "context_answer_hint": data.get(
                "context_answer_hint",
                ""
            )
        }

    except Exception as e:
        print(f"统一决策失败：{e}")

        return {
            "topic": "日常闲聊",
            "confidence": 0.5,
            "entities": [],
            "context_sufficient": False,
            "need_search": True,
            "search_category": "其他",
            "search_query": user_text,
            "reason": "统一决策异常",
            "context_answer_hint": ""
        }