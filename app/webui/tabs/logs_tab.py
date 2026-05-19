from __future__ import annotations

import gradio as gr
from app.webui.services.status_service import logs_text


def build_logs_tab():
    with gr.Tab("10. 日志查看"):
        with gr.Row():
            scope = gr.Dropdown(["debug", "user"], label="日志范围", value="debug")
            log_kind = gr.Dropdown(["agent", "tool_calls", "rag", "memory", "tts", "performance"], label="debug 日志类型", value="agent")
        log_box = gr.Textbox(label="日志内容", value=lambda: logs_text("agent", "debug"), lines=30)
        gr.Button("刷新日志").click(logs_text, [log_kind, scope], log_box)
