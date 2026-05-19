from __future__ import annotations

import gradio as gr
from app.webui.services.status_service import rag_evidence_text


def build_rag_tab():
    with gr.Tab("4. RAG 证据"):
        rag_detail = gr.Textbox(label="最近 RAG / Search 证据", value=rag_evidence_text, lines=30)
        gr.Button("刷新 RAG 证据").click(rag_evidence_text, None, rag_detail)
