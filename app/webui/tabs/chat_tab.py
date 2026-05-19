from __future__ import annotations

import gradio as gr

from app.webui.services.chat_service import chat_once


def build_chat_tab():
    with gr.Tab("1. 聊天"):
        chatbot = gr.Chatbot(label="聊天")
        msg = gr.Textbox(label="输入", placeholder="和语音助手说点什么...", lines=2)
        enable_tts = gr.Checkbox(label="本轮播放 TTS", value=True)
        debug_box = gr.Textbox(label="Agent 调试信息", lines=18)
        state = gr.State([])
        send = gr.Button("发送")
        send.click(chat_once, [msg, state, enable_tts], [chatbot, state, debug_box])
        msg.submit(chat_once, [msg, state, enable_tts], [chatbot, state, debug_box])
        return {"debug_box": debug_box, "state": state}
