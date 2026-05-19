from __future__ import annotations

import gradio as gr
from app.webui.services.status_service import performance_text


def build_performance_tab():
    with gr.Tab("7. 性能统计"):
        perf_detail = gr.Textbox(label="最近一轮性能统计", value=performance_text, lines=18)
        gr.Button("刷新性能统计").click(performance_text, None, perf_detail)
