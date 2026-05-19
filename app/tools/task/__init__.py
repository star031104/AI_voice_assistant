from __future__ import annotations

from typing import Any, Dict

from app.agent.planner import make_simple_plan
from app.tasks.manager import (
    append_task_step,
    create_task,
    export_task,
    delete_task,
    continue_task,
    add_markdown_artifact,
    get_active_task,
    list_tasks,
    load_task,
    update_task_status,
)
from app.tools.core.registry import Tool


def task_plan_handler(args: Dict[str, Any], context: Dict[str, Any]) -> Dict[str, Any]:
    config = context.get("config", {}) or {}
    task = str(args.get("task") or args.get("query") or args.get("goal") or args.get("title") or context.get("user_text") or "").strip()
    persist = bool(args.get("persist", True))
    plan = make_simple_plan(task)
    steps = [s.__dict__ for s in plan.steps]
    task_item = None
    if persist and task:
        task_item = create_task(config, goal=task, plan=steps, source="task_plan_tool")
    return {
        "ok": True,
        "tool": "task_plan",
        "content": {"enabled": plan.enabled, "reason": plan.reason, "steps": steps, "task": task_item},
        "summary": (f"已创建持久化任务：{task_item.get('id')}。\n" if task_item else "") + plan.to_prompt(),
    }


def task_list_handler(args: Dict[str, Any], context: Dict[str, Any]) -> Dict[str, Any]:
    config = context.get("config", {}) or {}
    status = str(args.get("status") or "").strip() or None
    items = list_tasks(config, status=status)
    return {"ok": True, "tool": "task_list", "content": {"tasks": items}, "summary": f"已读取任务 {len(items)} 个。"}


def task_continue_handler(args: Dict[str, Any], context: Dict[str, Any]) -> Dict[str, Any]:
    config = context.get("config", {}) or {}
    task_id = str(args.get("task_id") or "").strip() or None
    note = str(args.get("note") or "继续上次任务").strip()
    task = continue_task(config, task_id=task_id, note=note)
    if not task:
        return {"ok": False, "tool": "task_continue", "error": "没有找到可继续的任务", "summary": "没有找到 running 任务，也没有提供有效 task_id。"}
    return {"ok": True, "tool": "task_continue", "content": {"task": task}, "summary": f"已继续任务：{task.get('id')}。"}


def task_update_handler(args: Dict[str, Any], context: Dict[str, Any]) -> Dict[str, Any]:
    config = context.get("config", {}) or {}
    task_id = str(args.get("task_id") or "").strip()
    status = str(args.get("status") or "").strip()
    note = str(args.get("note") or "").strip()
    if not task_id:
        active = get_active_task(config)
        task_id = active.get("id", "") if active else ""
    if not task_id:
        return {"ok": False, "tool": "task_update", "error": "缺少 task_id", "summary": "更新任务需要 task_id，或当前存在 running 任务。"}
    task = load_task(config, task_id)
    if not task:
        return {"ok": False, "tool": "task_update", "error": "任务不存在", "summary": f"未找到任务：{task_id}"}
    if status:
        task = update_task_status(config, task_id, status) or task
    if note:
        task = append_task_step(config, task_id, {"type": "note", "content": note, "status": status or task.get("status")}) or task
    return {"ok": True, "tool": "task_update", "content": {"task": task}, "summary": f"任务 {task_id} 已更新。"}


def task_export_handler(args: Dict[str, Any], context: Dict[str, Any]) -> Dict[str, Any]:
    config = context.get("config", {}) or {}
    task_id = str(args.get("task_id") or "").strip()
    if not task_id:
        active = get_active_task(config)
        task_id = active.get("id", "") if active else ""
    if not task_id:
        return {"ok": False, "tool": "task_export", "error": "缺少 task_id", "summary": "没有可导出的任务。"}
    path = export_task(config, task_id)
    if not path:
        return {"ok": False, "tool": "task_export", "error": "任务不存在", "summary": f"未找到任务：{task_id}"}
    return {"ok": True, "tool": "task_export", "content": {"path": str(path)}, "summary": f"任务已导出：{path}"}


def task_delete_handler(args: Dict[str, Any], context: Dict[str, Any]) -> Dict[str, Any]:
    config = context.get("config", {}) or {}
    task_id = str(args.get("task_id") or "").strip()
    if not task_id:
        return {"ok": False, "tool": "task_delete", "error": "缺少 task_id", "summary": "删除任务需要 task_id。"}
    ok = delete_task(config, task_id, delete_artifacts=bool(args.get("delete_artifacts", True)))
    return {"ok": ok, "tool": "task_delete", "content": {"task_id": task_id}, "summary": f"任务 {task_id} 已删除。" if ok else f"未找到任务：{task_id}"}


def task_artifact_handler(args: Dict[str, Any], context: Dict[str, Any]) -> Dict[str, Any]:
    config = context.get("config", {}) or {}
    task_id = str(args.get("task_id") or "").strip()
    if not task_id:
        active = get_active_task(config)
        task_id = active.get("id", "") if active else ""
    if not task_id:
        return {"ok": False, "tool": "task_artifact", "error": "缺少 task_id", "summary": "没有可写入产物的任务。"}
    title = str(args.get("title") or "artifact").strip()
    content = str(args.get("content") or "").strip()
    task = add_markdown_artifact(config, task_id, title, content)
    if not task:
        return {"ok": False, "tool": "task_artifact", "error": "任务不存在", "summary": f"未找到任务：{task_id}"}
    return {"ok": True, "tool": "task_artifact", "content": {"task": task}, "summary": f"已为任务 {task_id} 保存 Markdown 产物。"}


TASK_PLAN_TOOL = Tool(
    name="task_plan",
    description="为写博客、整理文档、分析项目、生成教程、检查论文等复杂任务生成轻量计划，并可持久化到 data/tasks/，便于中断后继续。",
    parameters={
        "type": "object",
        "properties": {
            "task": {"type": "string", "description": "复杂任务描述"},
            "query": {"type": "string", "description": "兼容字段：复杂任务描述，等同 task"},
            "goal": {"type": "string", "description": "兼容字段：复杂任务目标，等同 task"},
            "persist": {"type": "boolean", "description": "是否保存到 data/tasks，默认 true"},
        },
        "required": [],
    },
    handler=task_plan_handler,
    timeout_seconds=30,
    result_max_chars=5000,
)

TASK_LIST_TOOL = Tool(
    name="task_list",
    description="列出持久化任务，可按状态筛选。",
    parameters={"type": "object", "properties": {"status": {"type": "string", "description": "running/done/cancelled/paused，可留空"}}, "required": []},
    handler=task_list_handler,
    timeout_seconds=10,
    result_max_chars=6000,
)

TASK_CONTINUE_TOOL = Tool(
    name="task_continue",
    description="继续最近的 running 任务，或按 task_id 恢复指定任务。适合用户说“继续上次任务/接着刚才的任务”。",
    parameters={"type": "object", "properties": {"task_id": {"type": "string"}, "note": {"type": "string"}}, "required": []},
    handler=task_continue_handler,
    risk_level="low",
    write=True,
    requires_confirmation=False,
    timeout_seconds=10,
)

TASK_UPDATE_TOOL = Tool(
    name="task_update",
    description="更新持久化任务状态或追加任务备注。支持继续上次任务、暂停任务、完成任务。未提供 task_id 时，会尝试使用最近 running 任务。",
    parameters={
        "type": "object",
        "properties": {
            "task_id": {"type": "string"},
            "status": {"type": "string", "description": "running/done/cancelled/paused"},
            "note": {"type": "string", "description": "追加到任务 steps 的备注"},
        },
        "required": [],
    },
    handler=task_update_handler,
    risk_level="low",
    write=True,
    requires_confirmation=False,
    timeout_seconds=10,
)

TASK_EXPORT_TOOL = Tool(
    name="task_export",
    description="把任务计划、步骤和产物导出成 Markdown，未提供 task_id 时导出最近 running 任务。",
    parameters={"type": "object", "properties": {"task_id": {"type": "string"}}, "required": []},
    handler=task_export_handler,
    risk_level="low",
    write=True,
    requires_confirmation=False,
    timeout_seconds=10,
)


TASK_DELETE_TOOL = Tool(
    name="task_delete",
    description="删除持久化任务及其产物目录。该操作需要确认。",
    parameters={"type": "object", "properties": {"task_id": {"type": "string"}, "delete_artifacts": {"type": "boolean"}}, "required": ["task_id"]},
    handler=task_delete_handler,
    risk_level="medium",
    write=True,
    requires_confirmation=True,
    timeout_seconds=10,
)

TASK_ARTIFACT_TOOL = Tool(
    name="task_artifact",
    description="为当前或指定任务保存 Markdown 产物，例如博客、教程、项目文档。",
    parameters={"type": "object", "properties": {"task_id": {"type": "string"}, "title": {"type": "string"}, "content": {"type": "string"}}, "required": ["content"]},
    handler=task_artifact_handler,
    risk_level="low",
    write=True,
    requires_confirmation=False,
    timeout_seconds=10,
    result_max_chars=3000,
)
