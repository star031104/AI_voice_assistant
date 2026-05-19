from __future__ import annotations

import json
import re
import time
from typing import Any, Dict, List

from app.clients.llm import chat_with_llm
from app.utils.logging import log_event


_GENERIC_CATEGORIES = {
    "coding": "开发/调试/技术处理",
    "communication": "沟通/消息/协作",
    "media": "观看/播放/内容消费",
    "browser": "浏览网页/查资料",
    "document": "阅读/写作/资料整理",
    "data_view": "数据/表格/图表查看",
    "creative": "创作/设计/编辑",
    "game": "互动娱乐",
    "settings": "系统设置/工具配置",
    "desktop": "桌面操作",
    "unknown": "普通窗口",
}


def _short(text: str, limit: int = 60) -> str:
    text = re.sub(r"\s+", " ", str(text or "")).strip()
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _cfg(config: Dict[str, Any]) -> Dict[str, Any]:
    return (((config.get("screen", {}) or {}).get("proactive", {}) or {}).get("interpreter", {}) or {})


def _extract_json(text: str) -> Dict[str, Any]:
    raw = str(text or "").strip()
    if not raw:
        return {}
    raw = re.sub(r"^```(?:json)?\s*", "", raw, flags=re.I).strip()
    raw = re.sub(r"\s*```$", "", raw).strip()
    first, last = raw.find("{"), raw.rfind("}")
    candidates = [raw]
    if first >= 0 and last > first:
        candidates.append(raw[first:last + 1])
    for item in candidates:
        try:
            obj = json.loads(item)
            return obj if isinstance(obj, dict) else {}
        except Exception:
            continue
    return {}


def _history_summary(state: Dict[str, Any], limit: int = 5) -> List[Dict[str, str]]:
    items = []
    for row in (state.get("history") or [])[-limit:]:
        if not isinstance(row, dict):
            continue
        items.append(
            {
                "title": _short(row.get("title", ""), 50),
                "category": str(row.get("category") or "unknown"),
                "process": _short(row.get("process_name", ""), 32),
            }
        )
    return items


def _word(text: str, token: str) -> bool:
    token = re.escape(token.lower())
    return bool(re.search(rf"(?<![a-z0-9_]){token}(?![a-z0-9_])", text.lower()))


def _keyword_category(title: str, process: str, class_name: str, current: str) -> str:
    """Fast generic fallback categorization.

    It is not the main intelligence layer. It only provides a millisecond-level
    fallback when the local 1.7B interpreter is unavailable. The rules describe
    activity types, file extensions and UI concepts, not fixed app behaviors.
    """
    title_l = str(title or "").lower()
    proc_l = str(process or "").lower()
    class_l = str(class_name or "").lower()
    text = " ".join([title_l, proc_l, class_l])
    if current and current not in {"desktop", "unknown"}:
        return current

    if re.search(r"\.(py|js|ts|java|cpp|c|cs|go|rs|php|rb|kt|swift|sql|html|css|vue|tsx|jsx|ipynb|log)\b", text):
        return "coding"
    if re.search(r"\b(error|exception|traceback|debug|terminal|shell|console|git|commit)\b|报错|异常|日志|终端|命令", text):
        return "coding"
    if re.search(r"\b(pdf|docx?|xlsx?|pptx?|markdown|md|note|reader|document)\b|文档|论文|笔记|阅读|资料", text):
        return "document"
    if re.search(r"\b(video|audio|player|music|episode|movie|media|stream|live)\b|视频|播放|音乐|直播|剧集", text):
        return "media"
    if re.search(r"\b(chat|message|mail|inbox|dm|meeting|reply)\b|聊天|消息|邮件|会议|通话|回复", text):
        return "communication"
    if re.search(r"\b(sheet|table|chart|dashboard|excel|csv|data)\b|表格|图表|数据|仪表盘", text):
        return "data_view"
    if re.search(r"\b(design|paint|image|canvas|edit|studio)\b|设计|绘图|图片|剪辑|创作", text):
        return "creative"
    if re.search(r"\b(settings|control panel|preferences|config)\b|设置|配置|控制面板", text):
        return "settings"
    if re.search(r"\b(game|interactive)\b|游戏|互动", text):
        return "game"
    # Browser container is deliberately late: a browser title may reveal a coding
    # page, a document, or media. If nothing else matched, mark it as browser.
    if re.search(r"\b(http|https|browser|chrome|edge|firefox|safari|web)\b|网页|搜索|浏览", text):
        return "browser"
    return current or "desktop"


def _message_templates(category: str, title: str, state: Dict[str, Any]) -> List[str]:
    title_short = _short(title, 42)
    title_part = f"“{title_short}”" if title_short else "这个窗口"
    prev = state.get("previous") or {}
    prev_cat = str(prev.get("category") or "")
    templates = {
        "coding": [
            f"你切到了{title_part}，像是在处理技术或项目相关内容。需要的话我可以帮你看代码、日志或下一步思路。",
            f"像是进入处理问题的状态了。这个窗口里如果有代码、报错或配置内容，可以直接让我分析当前窗口。",
        ],
        "communication": [
            f"你切到了{title_part}，像是在处理沟通内容。要是需要回复建议，我可以帮你组织一句自然点的话。",
            f"像是到了消息或协作相关窗口。如果你想快速整理要点或草拟回复，可以让我分析当前窗口。",
        ],
        "media": [
            f"你切到了{title_part}，像是在看内容或播放媒体。想一起看当前画面、聊内容时，可以让我分析当前窗口。",
            f"看起来是观看/播放类场景。你先看着，需要我跟上当前画面的时候叫我就行。",
        ],
        "browser": [
            f"你切到了{title_part}，像是在浏览页面或查资料。需要总结页面、找重点或回答页面问题，可以直接问我。",
            f"像是在看网页内容。如果要我快速抓重点，可以说总结当前页面。",
        ],
        "document": [
            f"你切到了{title_part}，像是在阅读或整理资料。需要提炼重点、解释术语或整理结构，可以叫我。",
            f"看起来是文档/资料场景。内容长的话，我可以帮你总结当前窗口。",
        ],
        "data_view": [
            f"你切到了{title_part}，像是在看数据、表格或图表。需要找重点、看趋势或解释异常，可以让我分析当前窗口。",
        ],
        "creative": [
            f"你切到了{title_part}，像是在做创作或编辑。需要灵感、结构或调整建议时可以叫我。",
        ],
        "game": [
            f"你切到了{title_part}，像是互动娱乐相关窗口。需要我看当前画面或给建议时，可以让我分析当前窗口。",
        ],
        "settings": [
            f"你切到了{title_part}，像是在配置系统或工具。要是担心选错，我可以帮你一起确认下一步。",
        ],
        "desktop": [
            f"我看到你切到了{title_part}。如果你想让我理解里面具体内容，可以直接说分析当前窗口。",
        ],
        "unknown": [
            f"我看到你切到了{title_part}。如果你想让我看懂里面的具体内容，可以让我分析当前窗口。",
        ],
    }
    arr = templates.get(category) or templates["unknown"]
    if category == "coding" and prev_cat in {"browser", "document"}:
        arr = ["你像是从资料/页面切到了技术处理窗口。要不要我帮你把刚才的信息和现在的任务串起来？"] + arr
    elif category == "browser" and prev_cat in {"coding", "document", "data_view"}:
        arr = ["你像是切到网页里查资料或核对信息了。要不要我帮你快速抓当前页面重点？"] + arr
    elif category == "communication" and prev_cat and prev_cat != "communication":
        arr = ["你切到了沟通相关窗口。要是需要回复得自然一点，可以让我参考当前可见内容帮你写。"] + arr
    return arr



def build_local_activity_message(config: Dict[str, Any], ctx: Dict[str, Any], state: Dict[str, Any]) -> Dict[str, Any]:
    win = ctx.get("window") or {}
    title = str(win.get("title") or "")
    process = str(win.get("process_name") or "")
    class_name = str(win.get("class_name") or "")
    category = _keyword_category(title, process, class_name, str(ctx.get("category") or ""))
    templates = _message_templates(category, title, state)
    key = abs(hash((title, process, category, int(time.time() // 600)))) % max(len(templates), 1)
    message = templates[key]
    return {
        "ok": True,
        "category": category,
        "confidence": 0.58 if category in {"desktop", "unknown"} else 0.72,
        "should_comment": True,
        "message": message,
        "source": "local_semantic_fallback",
    }


def _build_model_prompt(ctx: Dict[str, Any], state: Dict[str, Any]) -> str:
    win = ctx.get("window") or {}
    payload = {
        "current_window": {
            "title": _short(win.get("title", ""), 120),
            "process_name": _short(win.get("process_name", ""), 80),
            "process_exe_name": _short(win.get("process_exe", ""), 100),
            "class_name": _short(win.get("class_name", ""), 80),
            "metadata_category_hint": str(ctx.get("category") or "unknown"),
        },
        "previous_window_category": str((state.get("previous") or {}).get("category") or ""),
        "recent_history": _history_summary(state),
    }
    return (
        "你是一个极快的桌面活动解释器，只能看到 Windows 窗口元数据，看不到窗口内部内容。\n"
        "请根据窗口标题、进程名、类名和最近切换历史，判断用户可能在做什么，并生成一句自然、简短、不打扰的中文提示。\n"
        "不要输出思考过程，不要 Markdown，只输出一个 JSON。\n"
        "要求：\n"
        "1. 不要套用某个具体软件的固定话术。\n"
        "2. 不要把一个软件猜成另一个软件；没有明确出现的软件名不要说出口。\n"
        "3. category 只能是 coding/communication/media/browser/document/data_view/creative/game/settings/desktop/unknown。\n"
        "4. 如果无法判断，message 要保守，提示用户可以让我分析当前窗口。\n"
        "JSON 格式：{\"category\":\"...\",\"confidence\":0.0,\"should_comment\":true,\"message\":\"...\"}\n\n"
        "窗口元数据：\n" + json.dumps(payload, ensure_ascii=False)
    )


def _interpreter_llm_config(config: Dict[str, Any], base_llm_config: Dict[str, Any] | None = None) -> Dict[str, Any]:
    cfg = _cfg(config)
    local = cfg.get("local_model") or {}
    if bool(local.get("enabled", True)) and str(local.get("base_url") or "").strip():
        return {
            "base_url": local.get("base_url"),
            "api_key": local.get("api_key", "local"),
            "api_key_env": local.get("api_key_env", "DESKTOP_INTERPRETER_API_KEY"),
            "model": local.get("model", "qwen3-1.7b"),
            "temperature": local.get("temperature", cfg.get("llm_temperature", 0.25)),
            "max_tokens": local.get("max_tokens", cfg.get("llm_max_tokens", 120)),
            "request_timeout": local.get("timeout_seconds", cfg.get("llm_timeout_seconds", 3)),
            "request_retries": local.get("request_retries", 0),
            "retry_delay_seconds": local.get("retry_delay_seconds", 0),
            "fallback_models": [],
        }
    llm = dict(base_llm_config or (config.get("llm", {}) or {}))
    llm["request_timeout"] = cfg.get("llm_timeout_seconds", 3)
    llm["max_tokens"] = cfg.get("llm_max_tokens", 120)
    return llm


def interpret_desktop_activity(config: Dict[str, Any], ctx: Dict[str, Any], state: Dict[str, Any], llm_config: Dict[str, Any] | None = None) -> Dict[str, Any]:
    """Interpret a window switch.

    Fast path: local generic semantic fallback is available immediately.
    Model path: an OpenAI-compatible local Qwen3-1.7B interpreter is used when
    configured and must return within a tiny timeout. If it fails, the fast path
    is returned without blocking the desktop companion experience.
    """
    local = build_local_activity_message(config, ctx, state)
    cfg = _cfg(config)
    log_event("desktop_events", "activity_interpreter_local", {"category": local.get("category"), "message_preview": str(local.get("message") or "")[:160], "source": local.get("source")}, config)
    if not bool(cfg.get("llm_enhance", True)):
        return local

    timeout = int(cfg.get("llm_timeout_seconds", 3) or 3)
    max_tokens = int(cfg.get("llm_max_tokens", 120) or 120)
    try:
        prompt = _build_model_prompt(ctx, state)
        interpreter_cfg = _interpreter_llm_config(config, llm_config)
        content = chat_with_llm(
            [{"role": "user", "content": prompt}],
            interpreter_cfg,
            temperature=float(cfg.get("llm_temperature", interpreter_cfg.get("temperature", 0.25)) or 0.25),
            max_tokens=max_tokens,
            timeout=timeout,
        )
        obj = _extract_json(content)
        msg = str(obj.get("message") or "").strip()
        cat = str(obj.get("category") or local.get("category") or "unknown").strip()
        if msg:
            result = {
                "ok": True,
                "category": cat if cat in _GENERIC_CATEGORIES else local.get("category", "unknown"),
                "confidence": float(obj.get("confidence") or local.get("confidence") or 0.6),
                "should_comment": bool(obj.get("should_comment", True)),
                "message": msg[:220],
                "source": "local_qwen_desktop_interpreter",
                "fallback_message": local.get("message"),
                "model": interpreter_cfg.get("model"),
            }
            log_event("desktop_events", "activity_interpreter_model", {"category": result.get("category"), "model": result.get("model"), "message_preview": result.get("message", "")[:160]}, config)
            return result
    except Exception as exc:
        local["llm_error"] = str(exc)[:240]
        log_event("desktop_events", "activity_interpreter_model_failed", {"error": str(exc)[:300]}, config)
    return local
