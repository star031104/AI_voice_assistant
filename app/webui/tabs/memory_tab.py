from __future__ import annotations

import gradio as gr

from app.webui.services.memory_service import (
    clear_memory_ui,
    delete_memory_ui,
    edit_memory_ui,
    export_memory_ui,
    memory_categories,
    memory_text,
)


def build_memory_tab():
    with gr.Tab("3. 记忆管理"):
        with gr.Row():
            mem_search = gr.Textbox(label="搜索记忆")
            mem_category = gr.Dropdown(memory_categories, label="类别", value="全部")
            mem_sensitive_only = gr.Checkbox(label="只看敏感信息")
            mem_reveal = gr.Checkbox(label="显示敏感原文")
        mem_box = gr.Textbox(label="记忆列表", value=memory_text, lines=24)
        with gr.Row():
            mem_refresh = gr.Button("刷新")
            export_btn = gr.Button("导出记忆")
            clear_btn = gr.Button("清空全部记忆")
        for comp in [mem_search, mem_category, mem_sensitive_only, mem_reveal]:
            comp.change(memory_text, [mem_search, mem_category, mem_sensitive_only, mem_reveal], mem_box)
        mem_refresh.click(memory_text, [mem_search, mem_category, mem_sensitive_only, mem_reveal], mem_box)
        gr.Markdown("### 删除 / 编辑")
        with gr.Row():
            del_query = gr.Textbox(label="删除关键词")
            del_id = gr.Textbox(label="或 memory_id")
            del_btn = gr.Button("删除")
        del_result = gr.Textbox(label="删除结果")
        del_btn.click(delete_memory_ui, [del_query, del_id, mem_search, mem_category, mem_sensitive_only, mem_reveal], [del_result, mem_box])
        with gr.Row():
            edit_id = gr.Textbox(label="编辑 memory_id")
            edit_content = gr.Textbox(label="新内容")
            edit_btn = gr.Button("保存编辑")
        edit_result = gr.Textbox(label="编辑结果")
        edit_btn.click(edit_memory_ui, [edit_id, edit_content, mem_search, mem_category, mem_sensitive_only, mem_reveal], [edit_result, mem_box])
        export_out = gr.Textbox(label="导出 / 清空结果", lines=8)
        export_btn.click(export_memory_ui, [mem_reveal], export_out)
        clear_btn.click(clear_memory_ui, None, [export_out, mem_box])
