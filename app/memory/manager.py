import json
import re
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from app.config import resolve_path, get_data_dir
from app.memory.conflict_resolver import judge_memory_conflicts
from app.memory.metadata_generator import generate_memory_metadata
from app.memory.memory_router import mask_sensitive_text, route_memory_item, should_reveal_sensitive


def now_str() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def parse_time(t: str) -> datetime:
    return datetime.strptime(t, "%Y-%m-%d %H:%M:%S")


def memory_path(config: Dict[str, Any]) -> Path:
    path = resolve_path(config.get("memory", {}).get("file", "data/memory/long_term_memory.json"))
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def init_memory_files(config: Dict[str, Any]) -> None:
    path = memory_path(config)
    if not path.exists():
        path.write_text("[]", encoding="utf-8")


def load_memories(config: Dict[str, Any]) -> List[Dict[str, Any]]:
    init_memory_files(config)
    path = memory_path(config)
    if path.stat().st_size == 0:
        save_memories(config, [])
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except Exception:
        backup = path.with_suffix(".broken.json")
        try:
            path.replace(backup)
        except Exception:
            pass
        save_memories(config, [])
        return []


def save_memories(config: Dict[str, Any], memories: List[Dict[str, Any]]) -> None:
    path = memory_path(config)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(memories, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def normalize_text(text: str) -> str:
    return str(text).strip().replace("《", "").replace("》", "").replace(" ", "").lower()


def keyword_score(query: str, memory: Dict[str, Any]) -> float:
    text = " ".join([
        memory.get("topic", ""), memory.get("subject", ""), memory.get("predicate", ""),
        memory.get("object", ""), memory.get("content", ""), " ".join(memory.get("semantic_tags", [])),
    ])
    score = 0.0
    for ch in query:
        if ch.strip() and ch in text:
            score += 0.02
    for word in query.replace("《", " ").replace("》", " ").replace("，", " ").replace("。", " ").split():
        if word and word.lower() in text.lower():
            score += 0.2
    return min(score, 1.0)


def decay_memories(config: Dict[str, Any]) -> None:
    memory_config = config.get("memory", {})
    memories = load_memories(config)
    changed = False
    current = datetime.now()
    decay_after_days = int(memory_config.get("decay_after_days", 7))
    archive_below = float(memory_config.get("archive_below_weight", 0.15))

    for m in memories:
        if m.get("status") not in ["active", "aging"]:
            continue
        last_accessed = m.get("last_accessed_at") or m.get("updated_at") or m.get("created_at")
        try:
            days = (current - parse_time(last_accessed)).days
        except Exception:
            days = 0
        if days >= decay_after_days:
            decay = min(days * 0.005, 0.2)
            m["weight"] = max(0.1, round(float(m.get("weight", 0.5)) - decay, 3))
            changed = True
        if float(m.get("weight", 0.5)) < archive_below:
            m["status"] = "archived"
            changed = True
    if changed:
        save_memories(config, memories)


def overlap_ratio(a: List[str], b: List[str]) -> float:
    if not a or not b:
        return 0.0
    sa = {normalize_text(x) for x in a}
    sb = {normalize_text(x) for x in b}
    if not sa or not sb:
        return 0.0
    return len(sa & sb) / len(sa | sb)


def find_similar_memory(new_memory: Dict[str, Any], memories: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    new_key = normalize_text(new_memory.get("canonical_key", ""))
    new_type = normalize_text(new_memory.get("type", ""))
    new_topic = normalize_text(new_memory.get("topic", ""))
    new_obj = normalize_text(new_memory.get("object", ""))
    new_content = normalize_text(new_memory.get("content", ""))
    new_tags = new_memory.get("semantic_tags", [])
    best, best_score = None, 0.0

    for m in memories:
        if m.get("status") == "archived":
            continue
        score = 0.0
        old_key = normalize_text(m.get("canonical_key", ""))
        if new_key and old_key and new_key == old_key:
            score += 5
        if new_type and new_type == normalize_text(m.get("type", "")):
            score += 1
        if new_topic and new_topic == normalize_text(m.get("topic", "")):
            score += 1
        old_obj = normalize_text(m.get("object", ""))
        if new_obj and old_obj:
            if new_obj == old_obj:
                score += 4
            elif new_obj in old_obj or old_obj in new_obj:
                score += 2
        score += overlap_ratio(new_tags, m.get("semantic_tags", [])) * 3
        old_content = normalize_text(m.get("content", ""))
        if new_content and old_content and (new_content in old_content or old_content in new_content):
            score += 1.5
        if score > best_score:
            best, best_score = m, score
    return best if best_score >= 5 else None


def get_conflict_candidates(new_memory: Dict[str, Any], memories: List[Dict[str, Any]], limit: int = 8) -> List[Dict[str, Any]]:
    candidates = []
    new_type = new_memory.get("type", "")
    new_topic = new_memory.get("topic", "")
    new_subject = new_memory.get("subject", "用户")
    new_content = new_memory.get("content", "")
    new_object = new_memory.get("object", "")
    new_tags = new_memory.get("semantic_tags", [])

    for m in memories:
        if m.get("status") not in ["active", "aging"]:
            continue
        score = 0.0
        if m.get("subject") == new_subject:
            score += 1
        if new_type and m.get("type") == new_type:
            score += 2
        if new_topic and m.get("topic") == new_topic:
            score += 3
        if new_object and new_object == m.get("object", ""):
            score += 3
        old_text = " ".join([m.get("topic", ""), m.get("predicate", ""), m.get("object", ""), m.get("content", ""), " ".join(m.get("semantic_tags", []))])
        for ch in new_content:
            if ch.strip() and ch in old_text:
                score += 0.02
        for tag in new_tags:
            if tag and tag.lower() in old_text.lower():
                score += 0.5
        if score >= 2:
            candidates.append((score, m))
    candidates.sort(key=lambda x: x[0], reverse=True)
    return [m for _, m in candidates[:limit]]


def apply_conflict_actions(memories: List[Dict[str, Any]], actions: List[Dict[str, Any]], new_memory: Dict[str, Any]) -> None:
    id_map = {m.get("id"): m for m in memories}
    new_weight_boost = 0.0
    current_time = now_str()
    for action in actions:
        old = id_map.get(action.get("old_memory_id"))
        if not old:
            continue
        relation = action.get("relation", "unrelated")
        if relation == "same":
            old["hit_count"] = int(old.get("hit_count", 1)) + 1
            old["weight"] = min(1.0, round(float(old.get("weight", 0.5)) + 0.08, 3))
            old["updated_at"] = current_time
            old["last_accessed_at"] = current_time
        elif relation in ["conflict", "replace"]:
            multiplier = float(action.get("old_weight_multiplier", 0.55 if relation == "conflict" else 0.3))
            old["weight"] = max(0.05, round(float(old.get("weight", 0.5)) * multiplier, 3))
            old["status"] = action.get("old_status", "aging" if relation == "conflict" else "superseded")
            old["updated_at"] = current_time
            old["last_accessed_at"] = current_time
            old["superseded_by"] = new_memory.get("content", "")
        elif relation == "complement":
            old["last_accessed_at"] = current_time
        new_weight_boost = max(new_weight_boost, float(action.get("new_weight_boost", 0.0)))
    if new_weight_boost:
        new_memory["weight"] = min(1.0, round(float(new_memory.get("weight", 0.55)) + new_weight_boost, 3))



def _apply_memory_route(new_memory: Dict[str, Any], user_text: str = "") -> Dict[str, Any]:
    """给记忆加分层和隐私元数据。"""
    route = route_memory_item(new_memory, user_text=user_text)
    new_memory["target"] = route.target
    new_memory["category"] = new_memory.get("category") or route.category
    new_memory["sensitive"] = bool(new_memory.get("sensitive", route.sensitive))
    new_memory["source"] = new_memory.get("source") or route.source
    new_memory["route_reason"] = route.reason
    return new_memory


def _public_memory_view(memory: Dict[str, Any], reveal_sensitive: bool) -> Dict[str, Any]:
    """返回可注入 Prompt 的记忆视图。默认脱敏敏感信息。"""
    item = dict(memory)
    if item.get("sensitive") and not reveal_sensitive:
        item["content_raw_hidden"] = True
        item["content"] = mask_sensitive_text(item.get("content", ""))
        item["object"] = mask_sensitive_text(item.get("object", ""))
        item["privacy_note"] = "该记忆包含敏感个人信息，默认已脱敏；只有用户明确询问本人信息时才可使用原文。"
    return item

def upsert_memory(config: Dict[str, Any], new_memory: Dict[str, Any], llm_config: Dict[str, Any], user_text: str = "") -> Dict[str, Any]:
    new_memory = _apply_memory_route(dict(new_memory), user_text=user_text)
    if new_memory.get("target") not in {"memory", ""}:
        # 只有 memory 目标真正进入 long_term_memory.json。workspace 由 workspace 工具处理。
        return new_memory
    memories = load_memories(config)
    metadata = generate_memory_metadata(new_memory, llm_config)
    if metadata:
        new_memory.update(metadata)

    memory_config = config.get("memory", {})
    candidates = get_conflict_candidates(new_memory, memories, int(memory_config.get("conflict_candidate_limit", 8)))
    if candidates:
        conflict_result = judge_memory_conflicts(new_memory, candidates, llm_config)
        apply_conflict_actions(memories, conflict_result.get("actions", []), new_memory)

    similar = find_similar_memory(new_memory, memories)
    if similar:
        similar["hit_count"] = int(similar.get("hit_count", 1)) + 1
        similar["weight"] = min(1.0, round(float(similar.get("weight", 0.5)) + 0.08, 3))
        similar["updated_at"] = now_str()
        similar["last_accessed_at"] = now_str()
        similar["status"] = "active"
        if len(new_memory.get("content", "")) > len(similar.get("content", "")):
            similar["content"] = new_memory["content"]
        for tag in new_memory.get("semantic_tags", []):
            if tag not in similar.get("semantic_tags", []):
                similar.setdefault("semantic_tags", []).append(tag)
        save_memories(config, memories)
        return similar

    item = {
        "id": "mem_" + uuid.uuid4().hex[:8],
        "canonical_key": new_memory.get("canonical_key", ""),
        "memory_scope": new_memory.get("memory_scope", "multi"),
        "replace_strategy": new_memory.get("replace_strategy", "coexist"),
        "semantic_tags": new_memory.get("semantic_tags", []),
        "type": new_memory.get("type", "fact"),
        "topic": new_memory.get("topic", "general"),
        "subject": new_memory.get("subject", "用户"),
        "predicate": new_memory.get("predicate", ""),
        "object": new_memory.get("object", ""),
        "content": new_memory.get("content", ""),
        "weight": float(new_memory.get("weight", 0.55)),
        "hit_count": 1,
        "created_at": now_str(),
        "updated_at": now_str(),
        "last_accessed_at": now_str(),
        "status": "active",
        "category": new_memory.get("category", "general"),
        "sensitive": bool(new_memory.get("sensitive", False)),
        "source": new_memory.get("source", "user_explicit"),
        "target": new_memory.get("target", "memory"),
        "route_reason": new_memory.get("route_reason", ""),
    }
    memories.append(item)
    save_memories(config, memories)
    return item



def _query_memory_categories(query: str) -> set[str]:
    q = str(query or "").lower()
    cats: set[str] = set()
    if any(x in q for x in ["微信", "qq", "手机号", "手机", "电话", "邮箱", "联系方式"]):
        cats.add("contact")
    if any(x in q for x in ["常住地", "住址", "居住", "地址", "在哪里", "在哪"]):
        cats.add("location")
    if any(x in q for x in ["电脑", "显卡", "gpu", "cpu", "内存", "笔记本", "配置", "本地模型", "部署", "llama", "wsl"]):
        cats.add("device")
        cats.add("project")
    if any(x in q for x in ["偏好", "喜欢", "不喜欢", "习惯", "语气", "回复风格"]):
        cats.add("preference")
    if any(x in q for x in ["项目", "代码", "博客", "论文", "毕业设计", "任务"]):
        cats.add("project")
    return cats


def retrieve_memories(config: Dict[str, Any], query: str) -> List[Dict[str, Any]]:
    """分层召回长期记忆。

    - 普通召回：默认脱敏，偏好/项目/设备等优先。
    - 显式查询：用户明确问 QQ/微信/常住地时才召回敏感原文。
    - 任务相关：技术/本地模型问题优先召回设备和项目相关记忆。
    """
    decay_memories(config)
    reveal_sensitive = should_reveal_sensitive(query)
    categories = _query_memory_categories(query)
    memories = load_memories(config)
    limit = int(config.get("memory", {}).get("max_related_memories", 6))
    scored = []
    query_lower = str(query or "").lower().strip()

    for m in memories:
        if m.get("status") not in ["active", "aging"]:
            continue
        category = str(m.get("category") or "general")
        # 敏感信息默认不注入，除非用户显式询问相关个人信息。
        if m.get("sensitive") and not reveal_sensitive:
            if category not in categories:
                continue
        base = keyword_score(query_lower, m)
        if categories and category in categories:
            base += 0.65
        for tag in m.get("semantic_tags", []):
            if tag and tag.lower() in query_lower:
                base += 0.25
        # 技术/部署类问题：即使命中不多，也允许设备/项目相关记忆进入候选。
        if base <= 0.08 and category not in categories:
            continue
        score = base + float(m.get("weight", 0.5)) * 0.25 + min(int(m.get("hit_count", 1)) * 0.02, 0.1)
        if m.get("status") == "aging":
            score *= 0.85
        scored.append((score, m))
    scored.sort(key=lambda x: x[0], reverse=True)

    result, changed = [], False
    for _, m in scored[:limit]:
        m["last_accessed_at"] = now_str()
        result.append(_public_memory_view(m, reveal_sensitive=reveal_sensitive))
        changed = True
    if changed:
        save_memories(config, memories)
    return result


def list_memories(config: Dict[str, Any], reveal_sensitive: bool = False) -> List[Dict[str, Any]]:
    return [_public_memory_view(m, reveal_sensitive=reveal_sensitive) for m in load_memories(config)]


DELETE_NOISE_PATTERNS = [
    r"请", r"帮我", r"把", r"给我", r"一下", r"掉", r"了", r"的",
    r"忘记", r"删除", r"清除", r"移除", r"不要再记住", r"别再记", r"取消记住",
    r"记忆", r"长期记忆", r"我", r"我的", r"用户", r"你",
]


def _delete_query_core(query: str) -> str:
    q = normalize_text(query)
    for pat in DELETE_NOISE_PATTERNS:
        q = re.sub(pat, "", q, flags=re.I)
    return q.strip()


def _delete_match_score(query: str, memory: Dict[str, Any]) -> float:
    q = normalize_text(query)
    core = _delete_query_core(query)
    fields_raw = " ".join([
        str(memory.get("content", "")), str(memory.get("topic", "")),
        str(memory.get("object", "")), str(memory.get("category", "")),
        " ".join(memory.get("semantic_tags", []) or []),
    ])
    fields = normalize_text(fields_raw)
    score = 0.0
    if not q and not core:
        return 0.0
    if q and (q in fields or fields in q):
        score += 5.0
    if core and (core in fields or fields in core):
        score += 4.0

    category = str(memory.get("category") or "")
    # Category / keyword robust matching for common personal info.
    keyword_groups = {
        "qq": ["qq", "qq号"],
        "wechat": ["微信", "wechat"],
        "phone": ["手机号", "手机", "电话", "联系方式"],
        "email": ["邮箱", "email"],
        "location": ["常住地", "居住地", "住址", "地址", "在哪", "哪里"],
        "device": ["电脑", "显卡", "gpu", "cpu", "内存", "笔记本", "配置"],
        "preference": ["喜欢", "不喜欢", "偏好", "习惯", "语气", "回复风格"],
        "project": ["项目", "代码", "博客", "论文", "任务"],
    }
    contact_subtypes = {"qq", "wechat", "phone", "email"}
    for group, words in keyword_groups.items():
        if any(w.lower() in q for w in words):
            # 常见情况：query=wechat/微信，memory.category=contact，但内容里是“微信”。
            # 这里既匹配具体 subtype，也兼容 contact 总分类。
            if group == category or (group in contact_subtypes and category == "contact") or any(w.lower() in fields for w in words):
                score += 3.0

    # Numeric / alphanumeric exact fragments, useful for QQ, phone, email, IDs.
    for token in re.findall(r"[A-Za-z0-9_@.\-]{3,}", str(query or "")):
        if token.lower() in fields_raw.lower():
            score += 4.0

    # Character overlap for Chinese preference/project phrases.
    meaningful = [ch for ch in core if ch.strip() and ch not in "，。！？!?：:；;、"]
    if meaningful:
        overlap = sum(1 for ch in meaningful if ch in fields) / max(len(meaningful), 1)
        if overlap >= 0.65 and len(meaningful) >= 3:
            score += overlap * 3.0

    return score




def _deleted_terms(query: str, deleted: List[Dict[str, Any]]) -> List[str]:
    terms: List[str] = []
    def add(x: str) -> None:
        x = str(x or "").strip()
        if not x:
            return
        if x not in terms:
            terms.append(x)
    add(query)
    core = _delete_query_core(query)
    add(core)
    # semantic keywords from query
    keyword_map = {
        "微信": ["微信", "wechat"],
        "qq": ["QQ", "qq"],
        "手机号": ["手机号", "手机", "电话", "联系方式"],
        "邮箱": ["邮箱", "email"],
        "常住地": ["常住地", "居住地", "住址", "地址"],
    }
    q_low = str(query or "").lower()
    for _, kws in keyword_map.items():
        if any(k.lower() in q_low for k in kws):
            for k in kws:
                add(k)
    for m in deleted or []:
        for key in ["content", "object", "topic", "category", "canonical_key"]:
            add(str(m.get(key, "")))
        for tag in m.get("semantic_tags", []) or []:
            add(str(tag))
        # exact personal tokens such as abc12345 / phone / email
        raw = " ".join([str(m.get("content", "")), str(m.get("object", ""))])
        for token in re.findall(r"[A-Za-z0-9_@.\-]{3,}", raw):
            add(token)
    # Filter extremely broad / dangerous terms.
    noise = {"我", "我的", "用户", "记忆", "长期记忆", "联系方式", "contact", "general", ""}
    clean: List[str] = []
    for t in terms:
        nt = normalize_text(t)
        if not nt or nt in noise:
            continue
        if len(nt) < 2 and not re.search(r"[A-Za-z0-9]", nt):
            continue
        if t not in clean:
            clean.append(t)
    return clean[:30]


def _contains_any_term(text: str, terms: List[str]) -> bool:
    raw = str(text or "")
    raw_norm = normalize_text(raw)
    for term in terms:
        t = str(term or "").strip()
        if not t:
            continue
        if t in raw or normalize_text(t) in raw_norm:
            return True
    return False


def _scrub_json_value(value: Any, terms: List[str]) -> tuple[Any, int]:
    removed = 0
    if isinstance(value, str):
        if _contains_any_term(value, terms):
            return "", 1
        return value, 0
    if isinstance(value, list):
        out = []
        for item in value:
            new_item, n = _scrub_json_value(item, terms)
            removed += n
            # Drop empty strings/dicts/list entries caused by redaction.
            if new_item in ["", {}, []]:
                continue
            out.append(new_item)
        return out, removed
    if isinstance(value, dict):
        out = {}
        for k, v in value.items():
            new_v, n = _scrub_json_value(v, terms)
            removed += n
            if new_v in ["", {}, []]:
                continue
            out[k] = new_v
        return out, removed
    return value, 0


def scrub_runtime_references(config: Dict[str, Any], query: str, deleted: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Remove deleted sensitive memory traces from session/workspace/action runtime state.

    This prevents immediate recall from recent session messages after a confirmed
    memory_delete. It is intentionally conservative and only removes lines/items
    containing the deleted terms.
    """
    terms = _deleted_terms(query, deleted)
    if not terms:
        return {"scrubbed": False, "reason": "no_terms", "terms": []}
    stats = {"terms": terms, "session_files": 0, "session_items": 0, "workspace_files": 0, "workspace_lines": 0, "action_memory_items": 0, "runtime_state_items": 0}

    data_dir = get_data_dir(config)
    # sessions: remove messages/state entries containing deleted info.
    sessions_dir = data_dir / "sessions"
    if sessions_dir.exists():
        for path in sessions_dir.rglob("*.json"):
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
                if isinstance(data, list):
                    old_len = len(data)
                    data = [item for item in data if not _contains_any_term(json.dumps(item, ensure_ascii=False), terms)]
                    removed = old_len - len(data)
                    if removed:
                        path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
                        stats["session_files"] += 1
                        stats["session_items"] += removed
                elif isinstance(data, dict):
                    new_data, removed = _scrub_json_value(data, terms)
                    if removed:
                        path.write_text(json.dumps(new_data, ensure_ascii=False, indent=2), encoding="utf-8")
                        stats["session_files"] += 1
                        stats["session_items"] += removed
            except Exception:
                continue

    # workspace root md files, but never delete skills.
    try:
        from app.workspace.loader import get_workspace_dir
        wdir = get_workspace_dir(config)
        for path in wdir.glob("*.md"):
            try:
                lines = path.read_text(encoding="utf-8", errors="ignore").splitlines()
                kept = [line for line in lines if not _contains_any_term(line, terms)]
                removed = len(lines) - len(kept)
                if removed:
                    path.write_text("\n".join(kept).strip() + ("\n" if kept else ""), encoding="utf-8")
                    stats["workspace_files"] += 1
                    stats["workspace_lines"] += removed
            except Exception:
                continue
    except Exception:
        pass

    # action memory
    try:
        from app.memory.action_memory import load_action_memories, save_action_memories
        items = load_action_memories(config)
        kept = [it for it in items if not _contains_any_term(json.dumps(it, ensure_ascii=False), terms)]
        removed = len(items) - len(kept)
        if removed:
            save_action_memories(config, kept)
            stats["action_memory_items"] = removed
    except Exception:
        pass

    # runtime_state json files / file
    for candidate in [data_dir / "runtime_state.json", data_dir / "runtime_state"]:
        if not candidate.exists():
            continue
        paths = [candidate] if candidate.is_file() else list(candidate.rglob("*.json"))
        for path in paths:
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
                new_data, removed = _scrub_json_value(data, terms)
                if removed:
                    path.write_text(json.dumps(new_data, ensure_ascii=False, indent=2), encoding="utf-8")
                    stats["runtime_state_items"] += removed
            except Exception:
                continue
    return {"scrubbed": True, **stats}

def delete_memories(config: Dict[str, Any], query: str = "", memory_id: str = "") -> Dict[str, Any]:
    memories = load_memories(config)
    deleted: List[Dict[str, Any]] = []
    kept: List[Dict[str, Any]] = []
    for m in memories:
        hit = False
        if memory_id and m.get("id") == memory_id:
            hit = True
        elif query:
            hit = _delete_match_score(query, m) >= 3.0
        if hit:
            deleted.append(m)
        else:
            kept.append(m)
    scrub_result = {"scrubbed": False}
    if deleted:
        save_memories(config, kept)
        scrub_result = scrub_runtime_references(config, query or memory_id, deleted)
    return {"deleted_count": len(deleted), "deleted": deleted, "query": query, "memory_id": memory_id, "scrub_result": scrub_result}


def update_memory(config: Dict[str, Any], memory_id: str, content: str) -> Dict[str, Any]:
    memories = load_memories(config)
    for m in memories:
        if m.get("id") == memory_id:
            m["content"] = content
            m["updated_at"] = now_str()
            save_memories(config, memories)
            return {"ok": True, "updated_count": 1, "memory": m}
    return {"ok": False, "updated_count": 0, "error": f"未找到记忆：{memory_id}"}


def update_memories_by_query(config: Dict[str, Any], query: str, content: str) -> Dict[str, Any]:
    """Update existing memories matched by a natural-language query.

    This is used for explicit update requests such as “把我的微信改成 xxx”.
    It is intentionally separate from ordinary new-memory creation, which is
    handled by Memory Extractor.
    """
    memories = load_memories(config)
    updated: List[Dict[str, Any]] = []
    now = now_str()
    for m in memories:
        if _delete_match_score(query, m) >= 3.0:
            m["content"] = content
            m["updated_at"] = now
            m["last_accessed_at"] = now
            updated.append(m)
    if updated:
        save_memories(config, memories)
        return {"ok": True, "updated_count": len(updated), "updated": updated, "query": query}
    return {"ok": False, "updated_count": 0, "error": f"未找到匹配记忆：{query}", "query": query}
