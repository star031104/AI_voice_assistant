from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Dict

from app.screen.vlm import call_vision_model


def _extract_json_object(text: str) -> Dict[str, Any]:
    raw = str(text or "").strip()
    if not raw:
        return {}
    raw = re.sub(r"^```(?:json)?\s*", "", raw, flags=re.I).strip()
    raw = re.sub(r"\s*```$", "", raw).strip()
    candidates = [raw]
    first = raw.find("{")
    last = raw.rfind("}")
    if first >= 0 and last > first:
        candidates.append(raw[first:last + 1])
    for item in candidates:
        try:
            obj = json.loads(item)
            return obj if isinstance(obj, dict) else {}
        except Exception:
            continue
    return {}




def _normalize_direct_answer(raw_answer: str) -> str:
    raw = str(raw_answer or "").strip()
    if not raw:
        return ""
    obj = _extract_json_object(raw)
    if obj:
        for key in ("answer", "summary", "result", "response", "message", "text"):
            value = obj.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()
        # If JSON exists but uses an unexpected schema, keep a compact readable form.
        return json.dumps(obj, ensure_ascii=False)
    raw = re.sub(r"<think>[\s\S]*?</think>", "", raw, flags=re.I).strip()
    raw = re.sub(r"^```(?:json|markdown|text)?\s*", "", raw, flags=re.I).strip()
    raw = re.sub(r"\s*```$", "", raw).strip()
    return raw


def build_direct_answer_prompt(
    user_text: str = "",
    *,
    target: str = "当前窗口",
    mode: str = "vision",
    category_hint: str = "",
) -> str:
    task = str(user_text or "请分析这个可见窗口").strip()
    mode = str(mode or "vision").lower()
    category_hint = str(category_hint or "").strip().lower()

    category_tips = {
        "browser": "优先理解页面正在讨论什么、页面主体内容和用户正在浏览的主题，不要浪费篇幅描述浏览器边框、标签栏颜色或按钮位置。",
        "document": "优先提炼文档、文章或页面正文的主题、结构、关键点和用户可能在看的段落，不要只描述版式。",
        "coding": "优先理解代码、终端输出、报错信息、编辑器状态和用户可能正在处理的问题，不要只描述编辑器界面。",
        "communication": "优先理解当前可见对话、输入区和沟通意图；如果用户需要回复建议，只基于可见内容给草稿或建议，不要声称已经发送。",
        "media": "优先理解当前这一帧的内容、角色动作、画面状态或字幕，不要假装知道整段视频的前后文。",
        "data_view": "优先理解表格、图表、数值变化和重点结论。",
        "creative": "优先理解创作界面的当前工作对象、素材、版面或创作意图。",
    }

    if mode in {"text", "read_text", "vision_text"}:
        task_goal = "你的主要任务是读取并整理截图中的可见文字，保留标题、重点段落、关键信息和可见输入内容。"
        output_rules = "先直接给出可见文字整理结果；如果用户还问了别的问题，再在后面补一句简短解释。"
    else:
        task_goal = (
            "你的主要任务是理解这个窗口里‘用户正在做什么’、‘当前界面的主要内容是什么’、以及‘如何直接回答用户问题’。"
        )
        output_rules = "先直接回答用户问题；必要时再补充一句你判断当前窗口主要在做什么。"

    category_rule = category_tips.get(category_hint, "优先关注页面的主体任务和用户意图，而不是机械描述颜色、坐标、边框或像素细节。")

    return f"""你是一个桌面视觉助手，正在帮助用户理解可见窗口内容。你会直接给出最终回答。

分析目标：{target}
用户问题：{task}
窗口类型提示：{category_hint or 'unknown'}
任务要求：{task_goal}
场景重点：{category_rule}
输出方式：{output_rules}

回答规则：
1. 只根据当前截图里看得见的内容回答，不要臆测后台窗口、历史聊天、隐藏标签页或完整视频剧情。
2. 先聚焦“用户此刻正在做什么”和“当前界面的核心内容”，不要先做逐像素、逐控件描述。
3. 如果界面主要是浏览器、文档、代码、聊天、视频、图表等，请优先给出这些内容层面的理解，而不是外壳 UI 描述。
4. 如果信息不够，就明确说“根据当前可见内容还不能完全确认”。
5. 如果是沟通、输入、表单或回复建议类场景，只提供建议、草稿或措辞，不要声称已经执行操作。
6. 如果是媒体、图片、游戏或视频场景，只能基于当前帧/当前截图判断。
7. 直接用中文自然回答，简洁、清楚、适合语音朗读。除非用户明确要求，否则不要输出 JSON、Markdown 表格或调试信息。
"""


def build_observation_prompt(user_text: str = "", *, target: str = "当前屏幕", mode: str = "vision") -> str:
    task = str(user_text or "请观察当前屏幕").strip()
    return f"""请只观察截图并输出一个 JSON 对象，不要输出 Markdown。
目标：{target}
用户问题：{task}
字段：scene_type, surface, user_activity, visual_summary, visible_text, key_objects, state_change_hint, suggested_next_steps, uncertainties, confidence。
只根据截图可见内容判断，字段内容用中文，scene_type 使用 communication/media/coding/document/browser/data_view/creative/game/settings/desktop/unknown。"""


def normalize_observation(raw_text: str, *, source: str = "screen", target: str = "当前屏幕") -> Dict[str, Any]:
    obj = _extract_json_object(raw_text)
    if not obj:
        return {
            "scene_type": "unknown",
            "surface": target,
            "user_activity": "视觉模型返回了非结构化观察结果。",
            "visual_summary": str(raw_text or "").strip()[:1600],
            "visible_text": [],
            "key_objects": [],
            "state_change_hint": "我看到当前界面发生了变化，但还需要你告诉我想重点关注什么。",
            "suggested_next_steps": [],
            "uncertainties": ["视觉模型未返回标准 JSON。"],
            "confidence": 0.3,
            "raw_text": str(raw_text or "").strip(),
            "source": source,
        }
    allowed = {"communication", "media", "coding", "document", "browser", "data_view", "creative", "game", "settings", "desktop", "unknown"}
    scene = str(obj.get("scene_type") or "unknown").strip().lower()
    if scene not in allowed:
        scene = "unknown"

    def _list(v: Any, limit: int) -> list[str]:
        if isinstance(v, list):
            return [str(x).strip() for x in v if str(x).strip()][:limit]
        if isinstance(v, str) and v.strip():
            return [v.strip()[:500]]
        return []

    try:
        conf = float(obj.get("confidence", 0.5) or 0.5)
    except Exception:
        conf = 0.5
    return {
        "scene_type": scene,
        "surface": str(obj.get("surface") or target or "当前屏幕").strip()[:300],
        "user_activity": str(obj.get("user_activity") or "").strip()[:800],
        "visual_summary": str(obj.get("visual_summary") or "").strip()[:1600],
        "visible_text": _list(obj.get("visible_text"), 12),
        "key_objects": _list(obj.get("key_objects"), 8),
        "state_change_hint": str(obj.get("state_change_hint") or "").strip()[:500],
        "suggested_next_steps": _list(obj.get("suggested_next_steps"), 4),
        "uncertainties": _list(obj.get("uncertainties"), 4),
        "confidence": max(0.0, min(1.0, conf)),
        "raw_text": str(raw_text or "").strip()[:3000],
        "source": source,
    }


def observe_image(config: Dict[str, Any], image_path: str | Path, *, user_text: str = "", target: str = "当前屏幕", mode: str = "vision") -> Dict[str, Any]:
    prompt = build_observation_prompt(user_text=user_text, target=target, mode=mode)
    vision = call_vision_model(config, image_path, prompt)
    if not vision.get("ok"):
        return {"ok": False, "error": vision.get("error") or "视觉模型观察失败", "vlm": {"ok": False, "model": vision.get("model"), "provider": vision.get("provider"), "error": vision.get("error")}, "observation": {}, "raw_answer": vision.get("answer") or ""}
    raw = str(vision.get("answer") or "").strip()
    obs = normalize_observation(raw, target=target)
    return {"ok": True, "observation": obs, "raw_answer": raw, "vlm": {"ok": True, "model": vision.get("model"), "provider": vision.get("provider"), "usage": vision.get("raw_usage")}}


def answer_image_direct(
    config: Dict[str, Any],
    image_path: str | Path,
    *,
    user_text: str = "",
    target: str = "当前窗口",
    mode: str = "vision",
    category_hint: str = "",
) -> Dict[str, Any]:
    prompt = build_direct_answer_prompt(user_text=user_text, target=target, mode=mode, category_hint=category_hint)
    vision = call_vision_model(config, image_path, prompt)
    if not vision.get("ok"):
        return {"ok": False, "error": vision.get("error") or "视觉模型分析失败", "answer": "", "vlm": {"ok": False, "model": vision.get("model"), "provider": vision.get("provider"), "error": vision.get("error")}}
    raw_answer = str(vision.get("answer") or "").strip()
    answer = _normalize_direct_answer(raw_answer)
    if not answer:
        return {"ok": False, "error": "视觉模型返回了空内容", "answer": "", "vlm": {"ok": False, "model": vision.get("model"), "provider": vision.get("provider"), "error": "empty_answer"}, "raw_answer": raw_answer}
    return {"ok": True, "answer": answer, "summary": answer, "vlm": {"ok": True, "model": vision.get("model"), "provider": vision.get("provider"), "usage": vision.get("raw_usage")}, "raw_answer": raw_answer}


def answer_from_observation(config: Dict[str, Any], llm_config: Dict[str, Any] | None, *, user_text: str, observation: Dict[str, Any], target: str = "当前屏幕", style: str = "normal") -> str:
    return fallback_answer_from_observation(observation, user_text=user_text, style=style)


def fallback_answer_from_observation(observation: Dict[str, Any], *, user_text: str = "", style: str = "normal") -> str:
    summary = observation.get("visual_summary") or observation.get("user_activity") or "我看到了当前画面，但还没有足够信息做更具体判断。"
    activity = observation.get("user_activity") or ""
    hint = observation.get("state_change_hint") or ""
    steps = observation.get("suggested_next_steps") or []
    if style == "proactive":
        return hint or activity or summary
    parts = [str(summary).strip()]
    if activity and activity not in parts[0]:
        parts.append(f"看起来你可能正在：{activity}")
    if steps:
        parts.append("你接下来可以：" + "；".join([str(x) for x in steps[:3]]) + "。")
    return "\n".join([p for p in parts if p]).strip()
