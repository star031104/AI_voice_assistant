import json
from typing import Any, Dict, List

from app.clients.llm import chat_with_llm
from app.utils.json_utils import extract_json_array


def normalize_text(text: str) -> str:
    return str(text).strip().lower()


def get_entity_names(entities) -> List[str]:
    names = []
    for e in entities or []:
        if isinstance(e, dict) and e.get("name"):
            names.append(str(e["name"]).strip())
        elif isinstance(e, str) and e.strip():
            names.append(e.strip())
    return names


def dedupe_queries(queries) -> List[str]:
    result, seen = [], set()
    for q in queries or []:
        if not isinstance(q, str):
            continue
        q = q.strip()
        if not q:
            continue
        key = q.lower()
        if key not in seen:
            seen.add(key)
            result.append(q)
    return result


def filter_entity_grounded_queries(queries, entities):
    names = get_entity_names(entities)
    if not names:
        return queries
    grounded = [q for q in queries if any(normalize_text(n) in normalize_text(q) for n in names)]
    return grounded or queries


def fallback_queries(user_text: str, entities=None, category="其他") -> List[str]:
    names = get_entity_names(entities)
    queries = [user_text]
    for name in names:
        if category in ["影视", "动漫", "影视动漫"]:
            queries.extend([f"{name} 演员 作品", f"{name} cast", f"{name} drama filmography"])
        elif category == "技术":
            queries.extend([f"{name} official documentation", f"{name} GitHub", f"{name} API usage"])
        else:
            queries.append(name)
    return dedupe_queries(queries)[:5]


def rewrite_search_queries(
    user_text: str,
    category: str,
    llm_config: Dict[str, Any],
    entities=None,
) -> List[str]:
    entity_names = get_entity_names(entities)
    system_prompt = f"""
你是一个搜索查询改写器。

你的任务：根据用户问题，生成 3 到 5 个适合搜索引擎的关键词。

必须遵守的强约束：
1. 必须保留用户问题中的核心实体。
2. 不允许替换人物、作品、地点、技术名词。
3. 不允许把一个实体联想成另一个实体。
4. 允许补充别名、英文、原语言、cast、filmography、official docs、API 等通用搜索词。
5. 如果你不确定实体别名，不要乱猜，直接使用原实体。
6. 只输出 JSON 数组，不要解释。

用户问题类别：{category}
识别到的核心实体：{json.dumps(entities or [], ensure_ascii=False)}
核心实体名称列表：{json.dumps(entity_names, ensure_ascii=False)}
""".strip()

    user_prompt = f"用户问题：\n{user_text}\n\n问题类别：\n{category}\n\n识别实体：\n{json.dumps(entities or [], ensure_ascii=False)}"

    try:
        content = chat_with_llm(
            messages=[{"role": "system", "content": system_prompt}, {"role": "user", "content": user_prompt}],
            llm_config=llm_config,
            temperature=0.0,
            max_tokens=400,
            timeout=60,
        )
        queries = extract_json_array(content)
        if not queries:
            return fallback_queries(user_text, entities, category)
        queries = filter_entity_grounded_queries(dedupe_queries([user_text] + queries), entities)
        return queries[:5] or fallback_queries(user_text, entities, category)
    except Exception as e:
        print(f"查询改写失败：{e}")
        return fallback_queries(user_text, entities, category)
