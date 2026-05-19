from __future__ import annotations

import gradio as gr
from app.webui.services.task_service import add_artifact_ui, continue_task_ui, delete_task_ui, export_task_ui, preview_task_artifact_ui, set_task_step_ui, tasks_text, update_task_ui


def build_tasks_tab():
    with gr.Tab("任务工作流"):
        with gr.Row():
            task_status = gr.Dropdown(["全部", "running", "done", "paused", "cancelled", "draft"], label="任务状态", value="全部")
            refresh_tasks = gr.Button("刷新任务")
        tasks_box = gr.Textbox(label="持久化任务 data/tasks", value=lambda: tasks_text("全部"), lines=20)
        with gr.Row():
            task_id = gr.Textbox(label="task_id")
            task_new_status = gr.Dropdown(["running", "paused", "done", "cancelled", "draft"], label="新状态", value="running")
            task_note = gr.Textbox(label="追加备注 / 继续说明")
        task_out = gr.Textbox(label="任务操作结果")
        with gr.Row():
            gr.Button("更新任务").click(update_task_ui, [task_id, task_new_status, task_note, task_status], [task_out, tasks_box])
            gr.Button("继续任务").click(continue_task_ui, [task_id, task_note, task_status], [task_out, tasks_box])
            gr.Button("导出任务").click(export_task_ui, [task_id], task_out)
            gr.Button("删除任务").click(delete_task_ui, [task_id, task_status], [task_out, tasks_box])
        with gr.Row():
            current_step_input = gr.Number(label="设置当前步骤 current_step", precision=0, value=0)
            gr.Button("更新当前步骤").click(set_task_step_ui, [task_id, current_step_input, task_status], [task_out, tasks_box])
        gr.Markdown("### 产物预览")
        with gr.Row():
            preview_filename = gr.Textbox(label="产物文件名（可空，默认最新）")
            preview_btn = gr.Button("预览产物")
        artifact_preview = gr.Textbox(label="任务产物预览", lines=12)
        preview_btn.click(preview_task_artifact_ui, [task_id, preview_filename], artifact_preview)
        gr.Markdown("### 保存 Markdown 产物")
        with gr.Row():
            art_title = gr.Textbox(label="产物标题 / 文件名")
            art_content = gr.Textbox(label="Markdown 内容", lines=8)
        gr.Button("保存任务产物").click(add_artifact_ui, [task_id, art_title, art_content, task_status], [task_out, tasks_box])
        refresh_tasks.click(tasks_text, [task_status], tasks_box)
