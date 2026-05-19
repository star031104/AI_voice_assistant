from __future__ import annotations

import time
from typing import Any, Dict

from app.screen.analyzer import analyze_screen
from app.screen.capture import capture_screen
from app.screen.observation import answer_image_direct, observe_image
from app.screen.watcher import screen_watcher_status, start_screen_watcher, stop_screen_watcher
from app.screen.window import capture_active_window, capture_window, list_windows
from app.desktop_context import classify_desktop_context
from app.tools.core.schema import Tool
from app.utils.logging import log_event


def _ctx_config(context: Dict[str, Any]) -> Dict[str, Any]:
    return context.get("config", {}) if isinstance(context, dict) else {}


def _ctx_llm_config(context: Dict[str, Any]) -> Dict[str, Any]:
    # Kept for compatibility with older call sites. Visual tools now let the
    # vision model produce the final user-facing answer directly.
    if isinstance(context, dict):
        return context.get("llm_config", {}) or ((context.get("config", {}) or {}).get("llm", {}) or {})
    return {}


def screen_window_list_handler(args: Dict[str, Any], context: Dict[str, Any]) -> Dict[str, Any]:
    start = time.perf_counter()
    config = _ctx_config(context)
    result = list_windows(config, include_empty=bool(args.get("include_empty", False)), limit=int(args.get("limit", 80) or 80))
    result.update({"tool": "screen_window_list", "elapsed_ms": round((time.perf_counter() - start) * 1000, 2)})
    if result.get("ok"):
        result["summary"] = f"已读取当前窗口列表，共 {result.get('count', 0)} 个可见窗口。"
        result["content"] = {"windows": result.get("windows") or [], "count": result.get("count", 0)}
    return result


def screen_window_capture_handler(args: Dict[str, Any], context: Dict[str, Any]) -> Dict[str, Any]:
    start = time.perf_counter()
    config = _ctx_config(context)
    query = str(args.get("query") or args.get("title") or args.get("window") or "").strip()
    if not query:
        return {"ok": False, "tool": "screen_window_capture", "error": "缺少窗口标题关键词。可以先使用 screen_window_list 查看当前窗口标题。"}
    result = capture_window(config, query, activate=args.get("activate"), padding=args.get("padding"))
    result.update({"tool": "screen_window_capture", "elapsed_ms": round((time.perf_counter() - start) * 1000, 2)})
    if result.get("ok"):
        result["summary"] = f"已截取窗口：{result.get('title') or query}，尺寸 {result.get('width')}x{result.get('height')}。"
        result["content"] = {"path": result.get("path"), "title": result.get("title"), "width": result.get("width"), "height": result.get("height"), "window": result.get("window")}
    return result


def _visual_category_hint(config: Dict[str, Any], cap: Dict[str, Any]) -> str:
    window = (cap.get("window") or {}) if isinstance(cap, dict) else {}
    try:
        return str(classify_desktop_context(config, window) or "unknown")
    except Exception:
        return "unknown"


def _analyze_captured_image(config: Dict[str, Any], llm_config: Dict[str, Any], cap: Dict[str, Any], *, user_text: str, target: str, mode: str = "vision") -> Dict[str, Any]:
    category_hint = _visual_category_hint(config, cap)
    log_event("screen", "screen_visual_analysis_started", {"target": target, "mode": mode, "category_hint": category_hint, "path": cap.get("path"), "title": cap.get("title")}, config)
    direct = answer_image_direct(
        config,
        cap["path"],
        user_text=user_text,
        target=target,
        mode=mode,
        category_hint=category_hint,
    )
    if direct.get("ok"):
        answer = direct.get("answer") or "我看到了当前窗口，但没有得到明确描述。"
    else:
        err = str(direct.get("error") or "未知原因")
        answer = "我已经截取了当前窗口，但本地视觉模型暂时没有成功理解画面。请确认本地 VLM 服务正在运行，并且端口和 mmproj 配置正确。"
        if "404" in err or "File Not Found" in err:
            answer += " 这次更像是接口地址或图片传参格式没有被本地服务接受。"
        log_event("screen", "screen_visual_analysis_failed", {"target": target, "error": err[:1000]}, config)
    return {
        "ok": bool(direct.get("ok")),
        "answer": answer,
        "summary": answer,
        "observation": {},
        "visible_text": answer if mode in {"text", "read_text", "vision_text"} else "",
        "text_source": "vision_direct",
        "vlm": direct.get("vlm") or {},
        "category_hint": category_hint,
        "raw_observation": direct.get("raw_answer") or answer,
        "error": direct.get("error"),
    }

def screen_window_analyze_handler(args: Dict[str, Any], context: Dict[str, Any]) -> Dict[str, Any]:
    start = time.perf_counter()
    config = _ctx_config(context)
    llm_config = _ctx_llm_config(context)
    query = str(args.get("query") or args.get("title") or args.get("window") or "").strip()
    if not query:
        return {"ok": False, "tool": "screen_window_analyze", "error": "缺少窗口标题关键词。可以先使用 screen_window_list 查看当前窗口标题。"}
    user_text = str(args.get("question") or context.get("user_text") or f"分析{query}窗口")
    cap = capture_window(config, query, activate=args.get("activate"), padding=args.get("padding"))
    if not cap.get("ok"):
        cap.update({"tool": "screen_window_analyze", "elapsed_ms": round((time.perf_counter() - start) * 1000, 2)})
        return cap
    analyzed = _analyze_captured_image(config, llm_config, cap, user_text=user_text, target=f"窗口：{cap.get('title') or query}", mode=str(args.get("mode") or "vision"))
    result = {
        "tool": "screen_window_analyze",
        "query": query,
        "title": cap.get("title"),
        "window": cap.get("window"),
        "capture": {k: v for k, v in cap.items() if k != "path"} | {"path": cap.get("path")},
        "content": {"answer": analyzed.get("answer"), "observation": analyzed.get("observation"), "title": cap.get("title"), "query": query, "window": cap.get("window")},
        "elapsed_ms": round((time.perf_counter() - start) * 1000, 2),
        **analyzed,
    }
    return result


def screen_active_window_analyze_handler(args: Dict[str, Any], context: Dict[str, Any]) -> Dict[str, Any]:
    start = time.perf_counter()
    config = _ctx_config(context)
    llm_config = _ctx_llm_config(context)
    user_text = str(args.get("question") or context.get("user_text") or "分析当前活动窗口")
    cap = capture_active_window(config, padding=args.get("padding"))
    if not cap.get("ok"):
        cap.update({"tool": "screen_active_window_analyze", "elapsed_ms": round((time.perf_counter() - start) * 1000, 2)})
        return cap
    analyzed = _analyze_captured_image(config, llm_config, cap, user_text=user_text, target=f"当前活动窗口：{cap.get('title') or '未命名窗口'}", mode=str(args.get("mode") or "vision"))
    return {
        "tool": "screen_active_window_analyze",
        "title": cap.get("title"),
        "window": cap.get("window"),
        "capture": {k: v for k, v in cap.items() if k != "path"} | {"path": cap.get("path")},
        "content": {"answer": analyzed.get("answer"), "observation": analyzed.get("observation"), "title": cap.get("title"), "window": cap.get("window")},
        "elapsed_ms": round((time.perf_counter() - start) * 1000, 2),
        **analyzed,
    }


def screen_capture_handler(args: Dict[str, Any], context: Dict[str, Any]) -> Dict[str, Any]:
    start = time.perf_counter()
    config = _ctx_config(context)
    result = capture_screen(config, monitor=args.get("monitor"))
    result.update({"tool": "screen_capture", "elapsed_ms": round((time.perf_counter() - start) * 1000, 2)})
    if result.get("ok"):
        result["summary"] = f"已截取当前屏幕，尺寸 {result.get('width')}x{result.get('height')}。"
        result["content"] = {"path": result.get("path"), "width": result.get("width"), "height": result.get("height"), "backend": result.get("backend")}
    return result


def screen_read_text_handler(args: Dict[str, Any], context: Dict[str, Any]) -> Dict[str, Any]:
    """Read visible screen text through VLM observation; no OCR pipeline."""
    start = time.perf_counter()
    config = _ctx_config(context)
    llm_config = _ctx_llm_config(context)
    shot = capture_screen(config, monitor=args.get("monitor"))
    if not shot.get("ok"):
        return {
            "ok": False,
            "tool": "screen_read_text",
            "summary": f"屏幕截图失败：{shot.get('error')}",
            "error": shot.get("error"),
            "capture": shot,
            "elapsed_ms": round((time.perf_counter() - start) * 1000, 2),
        }
    user_text = str(args.get("question") or context.get("user_text") or "读取当前屏幕文字")
    analyzed = _analyze_captured_image(config, llm_config, shot, user_text=user_text, target="当前屏幕文字", mode="read_text")
    text = str(analyzed.get("visible_text") or "").strip()
    return {
        "tool": "screen_read_text",
        "capture": shot,
        "source": "vision_direct",
        "model": (analyzed.get("vlm") or {}).get("model"),
        "provider": (analyzed.get("vlm") or {}).get("provider"),
        "content": {"visible_text": text, "answer": analyzed.get("answer"), "observation": analyzed.get("observation"), "source": "vision_direct", "capture": shot},
        "elapsed_ms": round((time.perf_counter() - start) * 1000, 2),
        **analyzed,
    }


def screen_analyze_handler(args: Dict[str, Any], context: Dict[str, Any]) -> Dict[str, Any]:
    start = time.perf_counter()
    config = _ctx_config(context)
    user_text = str(args.get("question") or context.get("user_text") or "分析一下当前屏幕")
    result = analyze_screen(
        config,
        user_text=user_text,
        mode=str(args.get("mode") or "vision"),
        use_latest=bool(args.get("use_latest", False)),
        use_vlm=True if args.get("use_vlm") is None else bool(args.get("use_vlm")),
        llm_config=_ctx_llm_config(context),
    )
    result["tool"] = "screen_analyze"
    result["elapsed_ms"] = round((time.perf_counter() - start) * 1000, 2)
    if result.get("ok"):
        result["content"] = {
            "scene": result.get("scene"),
            "answer": result.get("answer"),
            "observation": result.get("observation"),
            "visible_text": result.get("visible_text"),
            "text_source": "vision_direct",
            "vlm": result.get("vlm"),
        }
    return result


def screen_watch_start_handler(args: Dict[str, Any], context: Dict[str, Any]) -> Dict[str, Any]:
    start = time.perf_counter()
    config = _ctx_config(context)
    result = start_screen_watcher(
        config,
        interval_seconds=args.get("interval_seconds"),
        use_vlm=True if args.get("use_vlm") is None else bool(args.get("use_vlm")),
    )
    result.update({"tool": "screen_watch_start", "elapsed_ms": round((time.perf_counter() - start) * 1000, 2)})
    return result


def screen_watch_stop_handler(args: Dict[str, Any], context: Dict[str, Any]) -> Dict[str, Any]:
    start = time.perf_counter()
    config = _ctx_config(context)
    result = stop_screen_watcher(config)
    result.update({"tool": "screen_watch_stop", "elapsed_ms": round((time.perf_counter() - start) * 1000, 2)})
    return result


def screen_watch_status_handler(args: Dict[str, Any], context: Dict[str, Any]) -> Dict[str, Any]:
    start = time.perf_counter()
    config = _ctx_config(context)
    result = screen_watcher_status(config)
    result.update({"tool": "screen_watch_status", "elapsed_ms": round((time.perf_counter() - start) * 1000, 2)})
    return result


SCREEN_CAPTURE_TOOL = Tool(
    name="screen_capture",
    description="截取当前可见屏幕，保存为短期缓存图片。只在用户明确要求看屏幕或截图时使用。",
    parameters={"type": "object", "properties": {"monitor": {"type": "string", "description": "显示器编号或 primary"}}, "required": []},
    handler=screen_capture_handler,
    group="screen",
    timeout_seconds=20,
    result_max_chars=3000,
)

SCREEN_READ_TEXT_TOOL = Tool(
    name="screen_read_text",
    description="截取当前屏幕，让视觉模型直接读取可见文字。不使用 OCR。",
    parameters={"type": "object", "properties": {"monitor": {"type": "string"}, "question": {"type": "string"}}, "required": []},
    handler=screen_read_text_handler,
    group="screen",
    timeout_seconds=150,
    result_max_chars=10000,
)

SCREEN_ANALYZE_TOOL = Tool(
    name="screen_analyze",
    description="截取当前屏幕，视觉模型直接分析并返回结果。适合当前屏幕/页面/窗口内容理解、可见文字读取、回复建议和当前活动判断。",
    parameters={"type": "object", "properties": {"question": {"type": "string"}, "mode": {"type": "string"}, "use_vlm": {"type": "boolean"}, "use_latest": {"type": "boolean"}}, "required": []},
    handler=screen_analyze_handler,
    group="screen",
    timeout_seconds=180,
    result_max_chars=12000,
)

SCREEN_WINDOW_LIST_TOOL = Tool(
    name="screen_window_list",
    description="列出当前系统可见窗口，供用户选择要分析的目标窗口。",
    parameters={"type": "object", "properties": {"include_empty": {"type": "boolean"}, "limit": {"type": "integer"}}, "required": []},
    handler=screen_window_list_handler,
    group="screen",
    timeout_seconds=20,
    result_max_chars=8000,
)

SCREEN_WINDOW_CAPTURE_TOOL = Tool(
    name="screen_window_capture",
    description="按窗口标题关键词截取指定窗口。适合用户想分析某个非前台窗口或避免截到助手弹窗时使用。",
    parameters={"type": "object", "properties": {"query": {"type": "string"}, "title": {"type": "string"}, "activate": {"type": "boolean"}, "padding": {"type": "integer"}}, "required": ["query"]},
    handler=screen_window_capture_handler,
    group="screen",
    timeout_seconds=40,
    result_max_chars=5000,
)

SCREEN_WINDOW_ANALYZE_TOOL = Tool(
    name="screen_window_analyze",
    description="按窗口标题关键词截取指定窗口，视觉模型直接分析并返回结果。",
    parameters={"type": "object", "properties": {"query": {"type": "string"}, "title": {"type": "string"}, "question": {"type": "string"}, "activate": {"type": "boolean"}, "padding": {"type": "integer"}}, "required": ["query"]},
    handler=screen_window_analyze_handler,
    group="screen",
    timeout_seconds=180,
    result_max_chars=14000,
)

SCREEN_ACTIVE_WINDOW_ANALYZE_TOOL = Tool(
    name="screen_active_window_analyze",
    description="分析当前活动窗口。视觉模型直接分析当前活动窗口并返回结果；适合需要理解窗口具体内容时使用。",
    parameters={"type": "object", "properties": {"question": {"type": "string"}, "mode": {"type": "string"}, "padding": {"type": "integer"}}, "required": []},
    handler=screen_active_window_analyze_handler,
    group="screen",
    timeout_seconds=180,
    result_max_chars=14000,
)

SCREEN_WATCH_START_TOOL = Tool(
    name="screen_watch_start",
    description="开始后台屏幕观察。必须由用户明确要求启动；默认使用视觉模型做观察，不自动发送消息或点击操作。",
    parameters={"type": "object", "properties": {"interval_seconds": {"type": "number"}, "use_vlm": {"type": "boolean"}}, "required": []},
    handler=screen_watch_start_handler,
    group="screen",
    timeout_seconds=20,
    result_max_chars=3000,
)

SCREEN_WATCH_STOP_TOOL = Tool(
    name="screen_watch_stop",
    description="停止后台屏幕观察。",
    parameters={"type": "object", "properties": {}, "required": []},
    handler=screen_watch_stop_handler,
    group="screen",
    timeout_seconds=10,
    result_max_chars=3000,
)

SCREEN_WATCH_STATUS_TOOL = Tool(
    name="screen_watch_status",
    description="查看屏幕观察器状态和最近一帧摘要。",
    parameters={"type": "object", "properties": {}, "required": []},
    handler=screen_watch_status_handler,
    group="screen",
    timeout_seconds=10,
    result_max_chars=5000,
)
