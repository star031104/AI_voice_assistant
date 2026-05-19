from __future__ import annotations

import gradio as gr
from app.webui.services.status_service import clean_data_ui, diagnostics_text, safe_export_ui


def build_diagnostics_tab():
    with gr.Tab("11. 安全导出 / 自检"):
        diag_network = gr.Checkbox(label="自检时检查网络 API（可能较慢）", value=False)
        diag_box = gr.Textbox(label="启动自检", value=lambda: diagnostics_text(False), lines=16)
        gr.Button("刷新自检").click(diagnostics_text, [diag_network], diag_box)
        clean_out = gr.Textbox(label="清理 / 导出结果", lines=8)
        with gr.Row():
            gr.Button("清理私人数据").click(clean_data_ui, None, clean_out)
            gr.Button("生成安全导出包").click(safe_export_ui, None, clean_out)
