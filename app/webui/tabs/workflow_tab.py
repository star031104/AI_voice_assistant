from __future__ import annotations

import json
from typing import Any, Dict

import gradio as gr

from app.config import load_config
from app.runtime.state import load_runtime_state
from app.memory.action_memory import load_action_memories
from app.skills.state import list_workflow_runs, load_workflow_run, list_resumable_workflow_runs, mark_workflow_run_status
from app.skills.resume import resume_workflow_run
from app.tools.defaults import build_default_registry


def _json(obj) -> str:
    return json.dumps(obj or {}, ensure_ascii=False, indent=2)


def _mermaid_from_workflow(workflow: Dict[str, Any]) -> str:
    path = workflow.get("execution_path") or []
    results = workflow.get("tool_results") or []
    status_by_step = {r.get("workflow_step") or r.get("step"): bool(r.get("ok")) for r in results if r.get("workflow_step") or r.get("step")}
    if not path:
        return "graph TD\n  start[暂无 workflow 执行路径]"
    lines = ["graph TD", "  start([开始])"]
    prev = "start"
    for i, step in enumerate(path):
        node = f"s{i}"
        ok = status_by_step.get(step)
        label = f"{step}"
        if ok is True:
            label += " ✓"
        elif ok is False:
            label += " ✗"
        lines.append(f"  {node}[{label}]")
        lines.append(f"  {prev} --> {node}")
        prev = node
    lines.append(f"  {prev} --> final([结束])")
    return "\n".join(lines)


def _timeline_from_workflow(workflow: Dict[str, Any]) -> str:
    items = workflow.get("tool_results") or []
    if not items:
        return "暂无工具调用记录。"
    lines = []
    for i, item in enumerate(items, 1):
        ok = "成功" if item.get("ok") else "失败"
        lines.append(f"{i}. [{ok}] step={item.get('workflow_step','')} tool={item.get('tool','')} summary={item.get('summary','')} error={item.get('error','')}")
    return "\n".join(lines)


def load_workflow_debug() -> tuple[str, str, str, str, str, str, str]:
    config = load_config()
    state = load_runtime_state(config)
    workflow = state.get("last_workflow") or {}
    plan = state.get("last_plan") or {}
    action_memory = load_action_memories(config)[-10:]
    runs = list_workflow_runs(config, limit=20)
    resumable = list_resumable_workflow_runs(config, limit=20)
    return (
        _json(workflow),
        _mermaid_from_workflow(workflow),
        _timeline_from_workflow(workflow),
        _json(plan),
        _json(action_memory),
        _json(runs),
        _json(resumable),
    )


def load_workflow_run_detail(run_id: str) -> str:
    config = load_config()
    if not run_id:
        return "请填写 workflow run id。"
    return _json(load_workflow_run(config, run_id))


def resume_workflow_run_ui(run_id: str) -> tuple[str, str, str]:
    config = load_config()
    if not run_id:
        return "请填写 workflow run id。", _json(list_resumable_workflow_runs(config)), ""
    result = resume_workflow_run(config, build_default_registry(), run_id, confirmed=True)
    return _json(result), _json(list_resumable_workflow_runs(config)), load_workflow_run_detail(run_id)


def cancel_workflow_run_ui(run_id: str) -> tuple[str, str]:
    config = load_config()
    if not run_id:
        return "请填写 workflow run id。", _json(list_resumable_workflow_runs(config))
    result = mark_workflow_run_status(config, run_id, "cancelled", cancelled_from="webui")
    return _json(result), _json(list_resumable_workflow_runs(config))


def build_workflow_tab() -> None:
    with gr.Tab("Workflow 调试"):
        gr.Markdown("查看 Skill Workflow 执行路径、Plan、Tool Timeline、Action Memory，并可恢复等待中的 Workflow。")
        refresh = gr.Button("刷新 Workflow 调试信息")
        with gr.Row():
            workflow_box = gr.Code(label="最近 Skill Workflow JSON", language="json", lines=18)
            graph_box = gr.Code(label="执行图 Mermaid", language="markdown", lines=18)
        timeline_box = gr.Textbox(label="Tool 调用时间线", lines=10)
        with gr.Row():
            plan_box = gr.Code(label="最近 Dynamic Plan", language="json", lines=18)
            action_memory_box = gr.Code(label="最近 Action Memory", language="json", lines=18)
        with gr.Row():
            runs_box = gr.Code(label="最近 Workflow Run 列表", language="json", lines=14)
            resumable_box = gr.Code(label="可恢复 / 等待确认 Workflow", language="json", lines=14)
        with gr.Row():
            run_id = gr.Textbox(label="Workflow Run ID")
            detail_btn = gr.Button("查看指定 Run 详情")
            resume_btn = gr.Button("确认并恢复 Run")
            cancel_btn = gr.Button("取消 Run")
        resume_result = gr.Code(label="恢复 / 取消结果", language="json", lines=8)
        run_detail = gr.Code(label="Workflow Run 详情", language="json", lines=18)
        refresh.click(load_workflow_debug, outputs=[workflow_box, graph_box, timeline_box, plan_box, action_memory_box, runs_box, resumable_box])
        detail_btn.click(load_workflow_run_detail, inputs=[run_id], outputs=[run_detail])
        resume_btn.click(resume_workflow_run_ui, inputs=[run_id], outputs=[resume_result, resumable_box, run_detail])
        cancel_btn.click(cancel_workflow_run_ui, inputs=[run_id], outputs=[resume_result, resumable_box])
