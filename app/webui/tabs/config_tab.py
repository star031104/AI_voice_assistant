from __future__ import annotations

import gradio as gr
from app.webui.services.config_service import config_form_values, config_status, config_yaml_text, save_config_form, save_config_yaml


def build_config_tab():
    with gr.Tab("8. 配置编辑"):
        gr.Markdown("## 表单模式")
        with gr.Row():
            f_role = gr.Textbox(label="角色名")
        with gr.Row():
            f_model = gr.Textbox(label="模型名")
            f_fallback = gr.Textbox(label="备用模型，逗号分隔")
        with gr.Row():
            f_temp = gr.Number(label="temperature")
            f_tokens = gr.Number(label="max_tokens", precision=0)
        with gr.Row():
            f_ref = gr.Textbox(label="TTS 参考音频")
            f_prompt = gr.Textbox(label="TTS prompt_text")
            f_speed = gr.Number(label="TTS 语速")
            f_tts_cache = gr.Checkbox(label="开启 TTS Cache")
        with gr.Row():
            f_rag = gr.Checkbox(label="开启 RAG")
            f_memory = gr.Checkbox(label="开启记忆")
            f_tts = gr.Checkbox(label="开启 TTS")
            f_workspace_enable_write = gr.Checkbox(label="允许 workspace 写入")
        with gr.Row():
            f_location_ttl = gr.Number(label="location TTL 分钟", precision=0)
            f_weather = gr.Textbox(label="天气源，逗号分隔")
        form_load = gr.Button("加载表单")
        form_save = gr.Button("保存表单配置")
        form_out = gr.Textbox(label="表单保存结果", lines=8)
        form_components = [f_role, f_model, f_fallback, f_temp, f_tokens, f_ref, f_prompt, f_speed, f_tts_cache, f_rag, f_memory, f_tts, f_workspace_enable_write, f_location_ttl, f_weather]
        form_load.click(config_form_values, None, form_components)
        yaml_box = gr.Textbox(label="YAML 模式：config.yaml", value=config_yaml_text, lines=24)
        cfg_status_box = gr.Textbox(label="配置校验", value=config_status, lines=10)
        form_save.click(save_config_form, form_components, [form_out, yaml_box, cfg_status_box])
        gr.Button("保存 YAML").click(save_config_yaml, [yaml_box], form_out).then(config_status, None, cfg_status_box)
