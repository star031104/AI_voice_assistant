from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any, Dict, List


def _data_dir(config: Dict[str, Any]) -> Path:
    raw = ((config.get("paths", {}) or {}).get("data_dir") or "data")
    return Path(raw)


def _state_path(config: Dict[str, Any]) -> Path:
    return _data_dir(config) / "runtime_state" / "desktop_activity_state.json"


def _cfg(config: Dict[str, Any]) -> Dict[str, Any]:
    return ((config.get("screen", {}) or {}).get("proactive", {}) or {})


def load_activity_state(config: Dict[str, Any]) -> Dict[str, Any]:
    try:
        path = _state_path(config)
        if not path.exists():
            return {"history": []}
        raw = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            return {"history": []}
        raw.setdefault("history", [])
        return raw
    except Exception:
        return {"history": []}


def save_activity_state(config: Dict[str, Any], state: Dict[str, Any]) -> None:
    try:
        path = _state_path(config)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:
        pass


_CATEGORY_LABELS = {
    "communication": "沟通",
    "media": "观看或媒体",
    "coding": "开发或终端",
    "document": "文档或阅读",
    "browser": "浏览网页",
    "data_view": "数据查看",
    "creative": "创作设计",
    "game": "互动娱乐",
    "settings": "系统设置",
    "desktop": "桌面环境",
    "unknown": "通用窗口",
}


def _short_title(title: str, limit: int = 36) -> str:
    title = str(title or "").strip()
    return title if len(title) <= limit else title[: limit - 1] + "…"


def _same_identity(a: Dict[str, Any], b: Dict[str, Any]) -> bool:
    return (
        str((a.get("window") or {}).get("title") or "").strip() == str((b.get("window") or {}).get("title") or "").strip()
        and str(a.get("category") or "") == str(b.get("category") or "")
        and str((a.get("window") or {}).get("process_name") or "") == str((b.get("window") or {}).get("process_name") or "")
    )


def update_activity_state(config: Dict[str, Any], ctx: Dict[str, Any]) -> Dict[str, Any]:
    state = load_activity_state(config)
    now = time.time()
    history_size = int(_cfg(config).get("history_size", 12) or 12)
    current = state.get("current") or {}
    changed = not _same_identity(current, ctx)
    if changed:
        if current:
            history: List[Dict[str, Any]] = list(state.get("history") or [])
            history.append(
                {
                    "ts": now,
                    "title": str((current.get("window") or {}).get("title") or ""),
                    "category": str(current.get("category") or "unknown"),
                    "process_name": str((current.get("window") or {}).get("process_name") or ""),
                }
            )
            state["history"] = history[-history_size:]
        state["previous"] = current
        state["current"] = ctx
        state["current_since"] = now
    state["updated_at"] = now
    save_activity_state(config, state)
    return {**state, "changed": changed}


def _recent_categories(history: List[Dict[str, Any]], current_category: str, limit: int = 5) -> List[str]:
    cats = [str((x or {}).get("category") or "unknown") for x in history[-limit:]]
    cats.append(current_category)
    return [x for x in cats if x]


def _category_pair_summary(cats: List[str]) -> str:
    if len(cats) < 3:
        return ""
    uniq = []
    for item in cats:
        if item not in uniq:
            uniq.append(item)
    if len(uniq) == 2:
        a, b = uniq[0], uniq[1]
        return f"你最近似乎一直在{_CATEGORY_LABELS.get(a, a)}和{_CATEGORY_LABELS.get(b, b)}之间切换。"
    return ""


def build_proactive_message(config: Dict[str, Any], ctx: Dict[str, Any], state: Dict[str, Any]) -> str:
    """Generic fallback proactive message from activity state.

    The model-driven interpreter is the main layer. This function is intentionally
    app-agnostic and only talks about broad activity categories.
    """
    win = ctx.get("window") or {}
    title = _short_title(str(win.get("title") or "当前窗口"), 42)
    category = str(ctx.get("category") or "unknown")
    prev = state.get("previous") or {}
    prev_cat = str(prev.get("category") or "")
    history = list(state.get("history") or [])
    recent_pair = _category_pair_summary(_recent_categories(history, category))

    category_label = _CATEGORY_LABELS.get(category, "当前窗口")
    if category == "coding" and prev_cat in {"browser", "document"}:
        msg = "你像是从资料或页面切到了技术处理窗口，需要的话我可以帮你把信息和任务串起来。"
    elif category == "browser" and prev_cat in {"coding", "document", "data_view"}:
        msg = "你像是切到网页里查资料或核对信息了，需要我帮你快速抓当前页面重点吗？"
    elif category == "communication" and prev_cat and prev_cat != "communication":
        msg = "你像是切到了沟通相关窗口，如果需要回复建议，可以让我分析当前窗口。"
    else:
        msg = f"你切到了“{title}”，看起来属于{category_label}场景。需要我理解具体内容时，可以让我分析当前窗口。"
    if recent_pair and category in {"browser", "coding", "document"}:
        msg += recent_pair
    return msg
