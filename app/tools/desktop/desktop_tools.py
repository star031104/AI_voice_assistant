from __future__ import annotations

import time
from typing import Any, Dict

from app.clients.llm import chat_with_llm
from app.desktop_context import build_activity_message, get_active_desktop_context, read_active_window_accessibility_text
from app.tools.core.schema import Tool


def _ctx_config(context: Dict[str, Any]) -> Dict[str, Any]:
    return context.get("config", {}) if isinstance(context, dict) else {}


def _ctx_llm_config(context: Dict[str, Any]) -> Dict[str, Any]:
    if not isinstance(context, dict):
        return {}
    return context.get("llm_config", {}) or ((_ctx_config(context).get("llm", {}) or {}))


def desktop_active_window_handler(args: Dict[str, Any], context: Dict[str, Any]) -> Dict[str, Any]:
    start = time.perf_counter()
    result = get_active_desktop_context(_ctx_config(context))
    result["tool"] = "desktop_active_window"
    result["elapsed_ms"] = round((time.perf_counter() - start) * 1000, 2)
    if result.get("ok"):
        win = result.get("window") or {}
        result["content"] = {"window": win, "category": result.get("category"), "source": result.get("source")}
        result["summary"] = f"当前活动窗口：{win.get('title') or '未知窗口'}；类型：{result.get('category') or 'unknown'}。"
    return result


def desktop_context_summary_handler(args: Dict[str, Any], context: Dict[str, Any]) -> Dict[str, Any]:
    start = time.perf_counter()
    config = _ctx_config(context)
    result = get_active_desktop_context(config)
    result["tool"] = "desktop_context_summary"
    result["elapsed_ms"] = round((time.perf_counter() - start) * 1000, 2)
    if result.get("ok"):
        result["answer"] = build_activity_message(config, result, proactive=False)
        result["summary"] = result["answer"]
        result["content"] = {"answer": result["answer"], "window": result.get("window"), "category": result.get("category"), "source": result.get("source")}
    return result


def desktop_accessibility_text_handler(args: Dict[str, Any], context: Dict[str, Any]) -> Dict[str, Any]:
    start = time.perf_counter()
    config = _ctx_config(context)
    result = read_active_window_accessibility_text(config)
    result["tool"] = "desktop_accessibility_text"
    result["elapsed_ms"] = round((time.perf_counter() - start) * 1000, 2)
    if result.get("ok"):
        text = str(result.get("text") or "")
        win = result.get("window") or {}
        result["summary"] = f"已通过 UI Automation 读取当前窗口可访问文本，约 {len(text)} 字。"
        result["content"] = {"text": text, "items": result.get("items") or [], "window": win, "category": result.get("category"), "source": "accessibility"}
    return result


def _summarize_accessibility_text(text: str, *, user_text: str, llm_config: Dict[str, Any]) -> str:
    prompt = f"""你是一个桌面助手。用户想根据当前窗口中的可访问文本理解页面/窗口内容。

用户问题：{user_text or '总结当前窗口内容'}

当前窗口可访问文本如下：
{text[:7000]}

请用中文直接回答用户：
1. 先说当前窗口/页面主要在讲什么或用户可能正在做什么。
2. 再提炼 3 到 6 个关键点。
3. 如果这些文本明显只是菜单、按钮或控件，而不是正文，要说明可能需要截图视觉分析。
4. 不要说你读取了后台内容，不要声称能看到不可见内容。
"""
    return chat_with_llm(
        [{"role": "user", "content": prompt}],
        llm_config,
        temperature=0.25,
        max_tokens=650,
        timeout=min(int(llm_config.get("request_timeout", 120) or 120), 80),
    )


def desktop_content_summary_handler(args: Dict[str, Any], context: Dict[str, Any]) -> Dict[str, Any]:
    """Summarize current window content using accessibility text first.

    This mirrors mature desktop agents: OS metadata and accessibility/DOM-like
    structure are attempted before screenshots. If text cannot be read, the tool
    returns a clear recommendation to use visual window analysis.
    """
    start = time.perf_counter()
    config = _ctx_config(context)
    llm_config = _ctx_llm_config(context)
    user_text = str(args.get("question") or context.get("user_text") or "总结当前窗口内容")
    extracted = read_active_window_accessibility_text(config)
    result: Dict[str, Any] = {
        "tool": "desktop_content_summary",
        "source": "accessibility_first",
        "accessibility": extracted,
        "elapsed_ms": 0,
    }
    text = str(extracted.get("text") or "") if extracted.get("ok") else ""
    min_chars = int((((config.get("screen", {}) or {}).get("accessibility", {}) or {}).get("min_summary_chars", 120) or 120))
    if not text.strip() or len(text.strip()) < min_chars:
        result.update(
            {
                "ok": False,
                "error": extracted.get("error") or "当前窗口没有暴露足够的可访问文本。",
                "answer": "我没有从当前窗口读取到足够的结构化文本。这个窗口可能需要用视觉模型分析：你可以说“分析当前窗口”，我会只截取当前窗口并让视觉模型直接回答。",
                "summary": "当前窗口可访问文本不足，建议使用按需视觉分析。",
            }
        )
        result["elapsed_ms"] = round((time.perf_counter() - start) * 1000, 2)
        return result
    try:
        answer = _summarize_accessibility_text(text, user_text=user_text, llm_config=llm_config)
        result.update({"ok": True, "answer": answer.strip(), "summary": answer.strip(), "content": {"answer": answer.strip(), "text": text, "source": "accessibility"}})
    except Exception as exc:
        # Still return the extracted text so the user gets something useful.
        preview = text[:1600]
        result.update(
            {
                "ok": True,
                "answer": f"我读取到了当前窗口的可访问文本，但文本模型总结失败：{exc}\n\n可见文本片段：\n{preview}",
                "summary": "已读取可访问文本，但总结失败。",
                "content": {"answer": preview, "text": text, "source": "accessibility"},
                "llm_error": str(exc),
            }
        )
    result["elapsed_ms"] = round((time.perf_counter() - start) * 1000, 2)
    return result


DESKTOP_ACTIVE_WINDOW_TOOL = Tool(
    name="desktop_active_window",
    description="快速读取当前活动窗口标题、进程和通用场景分类。不读取应用内部内容，不截图。",
    parameters={"type": "object", "properties": {}, "required": []},
    handler=desktop_active_window_handler,
    group="desktop",
    timeout_seconds=10,
    result_max_chars=5000,
)

DESKTOP_CONTEXT_SUMMARY_TOOL = Tool(
    name="desktop_context_summary",
    description="基于 Windows 活动窗口元数据快速判断用户当前可能在做什么；不截图、不调用视觉模型。",
    parameters={"type": "object", "properties": {}, "required": []},
    handler=desktop_context_summary_handler,
    group="desktop",
    timeout_seconds=10,
    result_max_chars=5000,
)

DESKTOP_ACCESSIBILITY_TEXT_TOOL = Tool(
    name="desktop_accessibility_text",
    description="通过 Windows UI Automation 读取当前活动窗口可访问文本；比截图快，但取决于应用是否暴露文本。",
    parameters={"type": "object", "properties": {}, "required": []},
    handler=desktop_accessibility_text_handler,
    group="desktop",
    timeout_seconds=25,
    result_max_chars=12000,
)

DESKTOP_CONTENT_SUMMARY_TOOL = Tool(
    name="desktop_content_summary",
    description="先用 OS/Accessibility 读取当前窗口结构化文本并总结；文本不足时提示用户改用视觉窗口分析。适合总结当前网页、文章、文档或窗口文本内容。",
    parameters={"type": "object", "properties": {"question": {"type": "string"}}, "required": []},
    handler=desktop_content_summary_handler,
    group="desktop",
    timeout_seconds=100,
    result_max_chars=12000,
)
