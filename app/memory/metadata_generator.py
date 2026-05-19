import json
import re
from typing import Any, Dict, Optional

from app.clients.llm import chat_with_llm
from app.utils.json_utils import extract_json
from app.utils.logging import log_exception, log_event


def _rule_based_metadata(memory: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    content = str(memory.get("content") or "")
    mtype = str(memory.get("type") or "")
    topic = str(memory.get("topic") or "")
    predicate = str(memory.get("predicate") or "")

    text = " ".join([content, mtype, topic, predicate])

    rules = [
        (r"QQ", "用户:联系方式:QQ", "singleton", "replace", ["用户", "联系方式", "QQ", "contact"]),
        (r"微信", "用户:联系方式:微信", "singleton", "replace", ["用户", "联系方式", "微信", "contact"]),
        (r"手机号|手机|电话", "用户:联系方式:手机", "singleton", "replace", ["用户", "联系方式", "手机", "contact"]),
        (r"邮箱", "用户:联系方式:邮箱", "singleton", "replace", ["用户", "联系方式", "邮箱", "contact"]),
        (r"常住地|住在|居住|城市|广州|上海|北京|深圳", "用户:常住地", "singleton", "replace", ["用户", "地点", "location"]),
        (r"电脑|显卡|CPU|笔记本|设备", "用户:设备", "singleton", "replace", ["用户", "设备", "device"]),
        (r"回复风格|语气|默认|以后回答", "用户:回复偏好", "singleton", "replace", ["用户", "偏好", "style"]),
        (r"项目|博客|论文|毕业设计|代码", "用户:项目", "multi", "coexist", ["用户", "项目", "project"]),
    ]
    for pattern, key, scope, strategy, tags in rules:
        if re.search(pattern, text, re.I):
            return {
                "canonical_key": key,
                "memory_scope": scope,
                "replace_strategy": strategy,
                "semantic_tags": tags,
            }
    return None


def generate_memory_metadata(memory: Dict[str, Any], llm_config: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    rule = _rule_based_metadata(memory)
    if rule:
        return rule

    system_prompt = """
你是长期记忆元数据生成器。

根据一条记忆，生成：
{
  "canonical_key": "稳定去重键，例如 用户:设备:笔记本 或 用户:偏好:回复风格",
  "memory_scope": "singleton/multi",
  "replace_strategy": "replace/coexist/aging",
  "semantic_tags": ["标签1", "标签2"]
}

规则：
1. singleton 表示同一主题通常只有一个当前值，如常住城市、设备、联系方式。
2. multi 表示可以并存，如喜欢的作品、项目经历。
3. replace 表示新值应替换旧值。
4. coexist 表示新旧可共存。
5. aging 表示旧值可能过期但仍有参考价值。
只输出 JSON，不要解释。
""".strip()
    user_prompt = "记忆：\n" + json.dumps(memory, ensure_ascii=False)
    try:
        content = chat_with_llm(
            messages=[{"role": "system", "content": system_prompt}, {"role": "user", "content": user_prompt}],
            llm_config=llm_config,
            temperature=0.0,
            max_tokens=300,
            timeout=min(int(llm_config.get("request_timeout", 120)), 45),
        )
        data = extract_json(content)
        if not data:
            return None
        return {
            "canonical_key": data.get("canonical_key", ""),
            "memory_scope": data.get("memory_scope", "multi"),
            "replace_strategy": data.get("replace_strategy", "coexist"),
            "semantic_tags": data.get("semantic_tags", []),
        }
    except Exception as e:
        print(f"记忆元数据生成失败：{e}")
        log_exception("memory", "metadata_generation_failed", e, extra={"memory": memory})
        return None
