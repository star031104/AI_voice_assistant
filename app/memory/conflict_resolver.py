import json
from typing import Any, Dict, List

from app.clients.llm import chat_with_llm
from app.utils.json_utils import extract_json


def judge_memory_conflicts(new_memory: Dict[str, Any], candidate_memories: List[Dict[str, Any]], llm_config: Dict[str, Any]) -> Dict[str, Any]:
    if not candidate_memories:
        return {"actions": []}

    system_prompt = """
你是长期记忆冲突判断器。
判断新记忆和旧记忆之间的关系。

只输出 JSON：
{
  "actions": [
    {
      "old_memory_id": "旧记忆ID",
      "relation": "same/complement/conflict/replace/unrelated",
      "old_status": "active/aging/superseded/archived",
      "old_weight_multiplier": 0.55,
      "new_weight_boost": 0.1,
      "reason": "简短理由"
    }
  ]
}
""".strip()
    user_prompt = "新记忆：\n" + json.dumps(new_memory, ensure_ascii=False) + "\n\n候选旧记忆：\n" + json.dumps(candidate_memories, ensure_ascii=False, indent=2)
    try:
        content = chat_with_llm(
            messages=[{"role": "system", "content": system_prompt}, {"role": "user", "content": user_prompt}],
            llm_config=llm_config,
            temperature=0.0,
            max_tokens=800,
        )
        return extract_json(content) or {"actions": []}
    except Exception as e:
        print(f"记忆冲突判断失败：{e}")
        return {"actions": []}
