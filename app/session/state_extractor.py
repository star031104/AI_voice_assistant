from typing import Any, Dict, List

from app.clients.llm import chat_with_llm
from app.utils.json_utils import extract_json


def extract_session_state_delta(topic: str, messages: List[Dict[str, Any]], llm_config: Dict[str, Any]) -> Dict[str, Any]:
    system_prompt = """
你是会话状态提取器。只从对话中提取新增信息，不要自由发挥。

只输出 JSON：
{
  "current_topics": [],
  "important_entities": [],
  "user_preferences": [],
  "unresolved_questions": [],
  "confirmed_facts": [],
  "recent_summary": ""
}

规则：
1. 不要编造。
2. 只保留和当前话题后续对话有用的信息。
3. 人名、作品名、项目名、工具名要尽量保留原名。
4. 如果没有内容，对应字段输出空数组或空字符串。
""".strip()
    msg_text = "\n".join([f"{m['role']}：{m['content']}" for m in messages])
    user_prompt = f"当前话题：{topic}\n\n对话：\n{msg_text}"

    try:
        content = chat_with_llm(
            messages=[{"role": "system", "content": system_prompt}, {"role": "user", "content": user_prompt}],
            llm_config=llm_config,
            temperature=0.1,
            max_tokens=600,
        )
        return extract_json(content) or {}
    except Exception as e:
        print(f"会话状态提取失败：{e}")
        return {}
