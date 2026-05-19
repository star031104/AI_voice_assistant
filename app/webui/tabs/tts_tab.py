from __future__ import annotations

import gradio as gr
from app.webui.services.status_service import clear_tts_cache_ui, pending_tts_text, prune_tts_cache_ui, tts_cache_text, tts_status_text


def _refresh():
    return tts_status_text(), pending_tts_text(), tts_cache_text()


def build_tts_tab():
    with gr.Tab("9. TTS 状态"):
        tts_box = gr.Textbox(label="TTS 状态", value=tts_status_text, lines=12)
        pending_tts_box = gr.Textbox(label="待合成语音 data/pending_tts", value=pending_tts_text, lines=10)
        cache_box = gr.Textbox(label="TTS Cache 统计与最近缓存", value=tts_cache_text, lines=16)
        cache_action = gr.Textbox(label="缓存操作结果", lines=4)
        with gr.Row():
            gr.Button("刷新 TTS").click(_refresh, None, [tts_box, pending_tts_box, cache_box])
            gr.Button("清理过期/超限缓存").click(prune_tts_cache_ui, None, [cache_action, cache_box])
            gr.Button("清空 TTS 缓存").click(clear_tts_cache_ui, None, [cache_action, cache_box])
