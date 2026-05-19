from __future__ import annotations

import gradio as gr

from app.webui.services.core_service import init_runtime, to_json
from app.agent.final_phase import _direct_answer_from_tool


def _run_tool(name: str, args: dict | None = None) -> tuple[str, str]:
    config, registry = init_runtime()
    result = registry.run(name, args or {}, {"config": config, "user_text": name, "topic": "屏幕观察", "tool_results": []})
    reply = _direct_answer_from_tool(name, result, name) or result.get("summary") or to_json(result)
    return reply, to_json(result)


def _capture():
    return _run_tool("screen_capture")


def _read_text():
    return _run_tool("screen_read_text", {"question": "读取当前屏幕文字"})


def _analyze(question: str):
    return _run_tool("screen_analyze", {"question": question or "分析一下当前屏幕", "use_vlm": True, "mode": "vision"})


def _start(interval: float):
    return _run_tool("screen_watch_start", {"interval_seconds": interval or 4, "use_vlm": True})


def _stop():
    return _run_tool("screen_watch_stop")


def _status():
    return _run_tool("screen_watch_status")


def _window_list():
    return _run_tool("screen_window_list")


def _window_analyze(query: str, question: str):
    q = (query or "").strip()
    if not q:
        return "请先填写窗口标题关键词，或先点击“列出窗口”。", "{}"
    return _run_tool("screen_window_analyze", {"query": q, "question": question or f"分析{q}窗口", "activate": True})


def build_screen_tab():
    with gr.Tab("13. 屏幕观察"):
        gr.Markdown("屏幕能力必须由你明确触发。当前版本使用配置中的视觉模型直接理解屏幕，不使用本地 OCR；沟通/输入场景只给建议，不会自动发送。")
        question = gr.Textbox(label="屏幕分析问题", value="分析一下当前屏幕", lines=2)
        interval = gr.Number(label="后台观察间隔秒数", value=4)
        reply = gr.Textbox(label="结果", lines=12)
        raw = gr.Textbox(label="原始工具结果", lines=16)
        with gr.Row():
            gr.Button("截图当前屏幕").click(_capture, None, [reply, raw])
            gr.Button("视觉模型读取屏幕文字").click(_read_text, None, [reply, raw])
            gr.Button("视觉模型分析当前屏幕").click(_analyze, [question], [reply, raw])
        with gr.Row():
            gr.Button("列出窗口").click(_window_list, None, [reply, raw])
        window_query = gr.Textbox(label="指定窗口关键词", value="", placeholder="输入窗口标题的一部分；也可以先点击列出窗口", lines=1)
        with gr.Row():
            gr.Button("视觉模型分析指定窗口").click(_window_analyze, [window_query, question], [reply, raw])
        with gr.Row():
            gr.Button("开始观察屏幕").click(_start, [interval], [reply, raw])
            gr.Button("停止观察屏幕").click(_stop, None, [reply, raw])
            gr.Button("观察状态").click(_status, None, [reply, raw])
