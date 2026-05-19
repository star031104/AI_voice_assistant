import json
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List

from app.config import get_data_dir
from app.session.state_extractor import extract_session_state_delta


def now_str() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def safe_topic_name(topic: str) -> str:
    return topic.replace("/", "_").replace("\\", "_").replace(" ", "_")


def topic_dir(config: Dict[str, Any], topic: str) -> Path:
    path = get_data_dir(config) / "sessions" / safe_topic_name(topic)
    path.mkdir(parents=True, exist_ok=True)
    return path


def messages_path(config: Dict[str, Any], topic: str) -> Path:
    return topic_dir(config, topic) / "recent_messages.json"


def session_state_path(config: Dict[str, Any], topic: str) -> Path:
    return topic_dir(config, topic) / "session_state.json"


def load_recent_messages(config: Dict[str, Any], topic: str) -> List[Dict[str, Any]]:
    path = messages_path(config, topic)
    if not path.exists():
        return []
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return []


def save_recent_messages(config: Dict[str, Any], topic: str, messages: List[Dict[str, Any]]) -> None:
    path = messages_path(config, topic)
    path.write_text(json.dumps(messages, ensure_ascii=False, indent=2), encoding="utf-8")


def get_recent_messages(config: Dict[str, Any], topic: str) -> List[Dict[str, str]]:
    return [{"role": m["role"], "content": m["content"]} for m in load_recent_messages(config, topic)]


def add_message(config: Dict[str, Any], topic: str, role: str, content: str) -> None:
    messages = load_recent_messages(config, topic)
    messages.append({"role": role, "content": content, "time": now_str()})
    save_recent_messages(config, topic, messages)


def default_session_state(topic: str) -> Dict[str, Any]:
    return {
        "topic": topic,
        "current_topics": [],
        "important_entities": [],
        "user_preferences": [],
        "unresolved_questions": [],
        "confirmed_facts": [],
        "recent_summary": "",
        "updated_at": now_str(),
    }


def load_session_state(config: Dict[str, Any], topic: str) -> Dict[str, Any]:
    path = session_state_path(config, topic)
    if not path.exists():
        return default_session_state(topic)
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default_session_state(topic)


def save_session_state(config: Dict[str, Any], topic: str, state: Dict[str, Any]) -> None:
    state["updated_at"] = now_str()
    session_state_path(config, topic).write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")


def merge_unique(old_list, new_list, limit=12):
    result, seen = [], set()
    for item in (old_list or []) + (new_list or []):
        if not item:
            continue
        key = str(item.get("name") or item.get("content") or item) if isinstance(item, dict) else str(item)
        key_norm = key.strip().lower()
        if key_norm not in seen:
            seen.add(key_norm)
            result.append(item)
    return result[-limit:]


def merge_session_state(old_state: Dict[str, Any], delta: Dict[str, Any], session_config: Dict[str, Any]) -> Dict[str, Any]:
    limits = session_config.get("merge_limit", {})
    for field, default_limit in [
        ("current_topics", 10),
        ("important_entities", 20),
        ("user_preferences", 15),
        ("unresolved_questions", 10),
        ("confirmed_facts", 20),
    ]:
        old_state[field] = merge_unique(old_state.get(field, []), delta.get(field, []), int(limits.get(field, default_limit)))

    if delta.get("recent_summary"):
        old_state["recent_summary"] = delta["recent_summary"]
    return old_state


def format_session_state_for_prompt(config: Dict[str, Any], topic: str) -> str:
    state = load_session_state(config, topic)
    parts = []
    for label, field in [
        ("当前子话题", "current_topics"),
        ("重要实体", "important_entities"),
        ("用户偏好", "user_preferences"),
        ("未解决问题", "unresolved_questions"),
        ("已确认事实", "confirmed_facts"),
    ]:
        value = state.get(field, [])
        if value:
            parts.append(f"【{label}】{value}")
    if state.get("recent_summary"):
        parts.append(f"【近期摘要】{state['recent_summary']}")
    return "\n".join(parts)


def compress_session_if_needed(config: Dict[str, Any], topic: str, llm_config: Dict[str, Any]) -> bool:
    session_config = config.get("session", {})
    keep_last = int(session_config.get("keep_last", 12))
    messages = load_recent_messages(config, topic)
    if len(messages) <= keep_last:
        return False

    old_messages = messages[:-keep_last]
    recent_messages = messages[-keep_last:]
    delta = extract_session_state_delta(topic, old_messages, llm_config)
    state = load_session_state(config, topic)
    state = merge_session_state(state, delta, session_config)
    save_session_state(config, topic, state)
    save_recent_messages(config, topic, recent_messages)
    return True
