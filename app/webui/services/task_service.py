from __future__ import annotations

from app.config import load_config
from app.tasks.manager import (
    add_markdown_artifact,
    continue_task,
    delete_task,
    export_task,
    list_tasks,
    preview_artifact,
    set_current_step,
    update_task_status,
)
from app.webui.services.core_service import to_json


def tasks_text(status: str = "全部") -> str:
    return to_json(list_tasks(load_config(), status=None if status == "全部" else status))


def update_task_ui(task_id: str, status: str, note: str, filter_status: str):
    result = update_task_status(load_config(), task_id, status=status)
    if result and note:
        from app.tasks.manager import append_task_step
        result = append_task_step(load_config(), task_id, {"type": "note", "content": note}) or result
    return to_json(result), tasks_text(filter_status)


def export_task_ui(task_id: str):
    return to_json(export_task(load_config(), task_id))


def delete_task_ui(task_id: str, filter_status: str):
    result = delete_task(load_config(), task_id)
    return to_json(result), tasks_text(filter_status)


def continue_task_ui(task_id: str, note: str, filter_status: str):
    result = continue_task(load_config(), task_id, note=note)
    return to_json(result), tasks_text(filter_status)


def add_artifact_ui(task_id: str, title: str, content: str, filter_status: str):
    result = add_markdown_artifact(load_config(), task_id, title=title, content=content)
    return to_json(result), tasks_text(filter_status)


def set_task_step_ui(task_id: str, current_step: int, filter_status: str):
    result = set_current_step(load_config(), task_id, int(current_step or 0))
    return to_json(result), tasks_text(filter_status)


def preview_task_artifact_ui(task_id: str, filename: str):
    result = preview_artifact(load_config(), task_id, filename=filename or "")
    return result or "未找到任务产物。"
