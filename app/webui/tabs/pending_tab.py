from __future__ import annotations

import gradio as gr
from app.webui.services.status_service import cancel_pending_ui, pending_text


def build_pending_tab():
    with gr.Tab("5. 待确认任务"):
        pending_box = gr.Textbox(label="Pending Actions", value=pending_text, lines=18)
        pending_id = gr.Textbox(label="要取消的 pending id")
        gr.Button("刷新 pending").click(pending_text, None, pending_box)
        gr.Button("取消 pending").click(cancel_pending_ui, [pending_id], pending_box)
