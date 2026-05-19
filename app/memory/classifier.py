from __future__ import annotations

import re
from typing import Any, Dict, List

from app.clients.llm import chat_with_llm
from app.utils.json_utils import extract_json_array
from app.utils.logging import log_exception, log_event


def _rule_based_memories(user_text: str) -> List[Dict[str, Any]]:
    text = str(user_text or "")
    items: List[Dict[str, Any]] = []

    # 常住地
    m = re.search(r"常住地(?:是|在|：|:)?\s*([\u4e00-\u9fffA-Za-z0-9_\-]+)", text)
    if m:
        city = m.group(1).strip("，。；;,. ")
        items.append({
            "should_remember": True,
            "type": "location",
            "topic": "常住地",
            "subject": "用户",
            "predicate": "常住",
            "object": city,
            "content": f"用户常住地是{city}",
            "weight": 0.9,
            "category": "location",
            "sensitive": True,
            "source": "user_explicit",
        })

    # QQ
    m = re.search(r"QQ(?:是|号是|：|:)?\s*([0-9]{5,12})", text, re.I)
    if m:
        qq = m.group(1)
        items.append({
            "should_remember": True,
            "type": "contact",
            "topic": "QQ",
            "subject": "用户",
            "predicate": "联系方式是",
            "object": qq,
            "content": f"用户QQ是{qq}",
            "weight": 0.95,
            "category": "contact",
            "sensitive": True,
            "source": "user_explicit",
        })

    # 微信
    m = re.search(r"微信(?:是|号是|：|:)?\s*([A-Za-z0-9_\-]{5,30})", text, re.I)
    if m:
        wx = m.group(1)
        items.append({
            "should_remember": True,
            "type": "contact",
            "topic": "微信",
            "subject": "用户",
            "predicate": "联系方式是",
            "object": wx,
            "content": f"用户微信是{wx}",
            "weight": 0.95,
            "category": "contact",
            "sensitive": True,
            "source": "user_explicit",
        })

    return items


def classify_memory(user_text: str, assistant_reply: str, llm_config: Dict[str, Any]) -> List[Dict[str, Any]]:
    rule_items = _rule_based_memories(user_text)
    # 显式联系方式/常住地这类结构化信息，不再额外调用大模型，避免慢和超时。
    if rule_items and any(k in user_text for k in ["记住", "记一下", "帮我记", "常住地", "QQ", "微信"]):
        log_event("memory", "memory_rule_extracted", {"count": len(rule_items), "items": rule_items})
        return rule_items

    system_prompt = """
你是一个记忆管理器。你的任务是从用户本轮对话中提取所有值得长期保存的信息。
只允许输出 JSON 数组，不要输出解释。

需要记住的信息包括：
1. 用户明确要求记录的信息。
2. 用户长期偏好：喜欢/讨厌什么作品、角色、食物、风格。
3. 用户正在进行的长期事项：项目、论文、博客、学习、游戏、追剧。
4. 用户稳定习惯：作息、常用工具、设备、工作流。
5. 用户重要关系或称呼偏好。
6. 用户反复提到的关注点。
7. 用户偏好变化，例如“以前喜欢甜的，但最近喜欢苦的”。

不需要记住：
1. 一次性闲聊。
2. 临时情绪，比如“我今天有点累”，除非反复出现。
3. 天气、时间等短期状态。
4. 没有未来价值的普通句子。

每条记忆格式：
{
  "should_remember": true,
  "type": "preference/fact/task/habit/relationship/media/project/contact/location/device/tool",
  "topic": "简短主题",
  "subject": "用户",
  "predicate": "喜欢/讨厌/正在看/正在做/使用/常住/联系方式是",
  "object": "记忆对象",
  "content": "一句自然语言记忆",
  "weight": 0.1
}

如果没有值得记忆的信息，输出：[]
""".strip()
    user_prompt = f"用户本轮输入：\n{user_text}\n\n助手本轮回复：\n{assistant_reply}"
    try:
        content = chat_with_llm(
            messages=[{"role": "system", "content": system_prompt}, {"role": "user", "content": user_prompt}],
            llm_config=llm_config,
            temperature=0.1,
            max_tokens=600,
            timeout=min(int(llm_config.get("request_timeout", 120)), 60),
        )
        items = extract_json_array(content)
        valid = []
        for item in items:
            if isinstance(item, dict) and item.get("should_remember") and item.get("content"):
                valid.append(item)
        return rule_items + valid
    except Exception as e:
        print(f"记忆判断失败：{e}")
        log_exception("memory", "memory_classify_failed", e, extra={"user_text": user_text})
        return rule_items
