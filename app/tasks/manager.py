from __future__ import annotations

import json
import time
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List

from app.config import get_data_dir

VALID_STATUSES = {"running", "paused", "done", "cancelled", "draft"}


def tasks_dir(config: Dict[str, Any]) -> Path:
    path = get_data_dir(config) / "tasks"
    path.mkdir(parents=True, exist_ok=True)
    return path


def task_artifacts_dir(config: Dict[str, Any], task_id: str) -> Path:
    path = tasks_dir(config) / f"{task_id}_artifacts"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def create_task(config: Dict[str, Any], goal: str, plan: List[Dict[str, Any]] | None = None, source: str = "agent") -> Dict[str, Any]:
    item = {
        "id": f"task_{int(time.time())}_{uuid.uuid4().hex[:8]}",
        "goal": goal,
        "plan": plan or [],
        "steps": [],
        "current_step": 0,
        "status": "running",
        "artifacts": [],
        "history": [],
        "dependencies": [],
        "subtasks": [],
        "versions": [],
        "source": source,
        "created_at": _now(),
        "updated_at": _now(),
    }
    save_task(config, item)
    task_artifacts_dir(config, item["id"])
    return item


def _append_history(task: Dict[str, Any], event: str, detail: Dict[str, Any] | None = None) -> None:
    task.setdefault("history", []).append({"event": event, "detail": detail or {}, "created_at": _now()})


def _ensure_task_shape(task: Dict[str, Any]) -> Dict[str, Any]:
    task.setdefault("plan", [])
    task.setdefault("steps", [])
    task.setdefault("current_step", 0)
    task.setdefault("artifacts", [])
    task.setdefault("history", [])
    task.setdefault("dependencies", [])
    task.setdefault("subtasks", [])
    task.setdefault("versions", [])
    return task


def save_task(config: Dict[str, Any], task: Dict[str, Any]) -> Dict[str, Any]:
    task = _ensure_task_shape(task)
    task["updated_at"] = _now()
    if task.get("status") not in VALID_STATUSES:
        task["status"] = "running"
    path = tasks_dir(config) / f"{task['id']}.json"
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(task, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)
    return task


def load_task(config: Dict[str, Any], task_id: str) -> Dict[str, Any] | None:
    path = tasks_dir(config) / f"{task_id}.json"
    if not path.exists():
        return None
    try:
        return _ensure_task_shape(json.loads(path.read_text(encoding="utf-8")))
    except Exception:
        return None


def list_tasks(config: Dict[str, Any], status: str | None = None) -> List[Dict[str, Any]]:
    items: List[Dict[str, Any]] = []
    for file in sorted(tasks_dir(config).glob("task_*.json"), reverse=True):
        try:
            data = _ensure_task_shape(json.loads(file.read_text(encoding="utf-8")))
            if status and data.get("status") != status:
                continue
            items.append(data)
        except Exception:
            continue
    return items


def get_active_task(config: Dict[str, Any]) -> Dict[str, Any] | None:
    running = list_tasks(config, status="running")
    return running[0] if running else None


def append_task_step(config: Dict[str, Any], task_id: str, step: Dict[str, Any]) -> Dict[str, Any] | None:
    task = load_task(config, task_id)
    if not task:
        return None
    step = dict(step)
    step.setdefault("created_at", _now())
    task.setdefault("steps", []).append(step)
    if step.get("status") in ["done", "completed"] or step.get("type") in ["done", "artifact", "continue", "note"]:
        task["current_step"] = min(len(task.get("steps", [])), max(len(task.get("plan", [])), len(task.get("steps", []))))
    _append_history(task, "append_step", {"step": step})
    return save_task(config, task)


def update_task_status(config: Dict[str, Any], task_id: str, status: str) -> Dict[str, Any] | None:
    task = load_task(config, task_id)
    if not task:
        return None
    if status not in VALID_STATUSES:
        status = "running"
    old = task.get("status")
    task["status"] = status
    _append_history(task, "status_changed", {"from": old, "to": status})
    return save_task(config, task)


def add_task_artifact(config: Dict[str, Any], task_id: str, filename: str, content: str) -> Dict[str, Any] | None:
    task = load_task(config, task_id)
    if not task:
        return None
    safe_name = filename.replace("/", "_").replace("\\", "_").strip() or "artifact.md"
    path = task_artifacts_dir(config, task_id) / safe_name
    path.write_text(content or "", encoding="utf-8")
    rel = str(path.relative_to(get_data_dir(config)))
    artifact = {"filename": safe_name, "path": rel, "created_at": _now()}
    task.setdefault("artifacts", []).append(artifact)
    task.setdefault("versions", []).append({"type": "artifact", "filename": safe_name, "created_at": _now()})
    _append_history(task, "artifact_added", {"artifact": artifact})
    task.setdefault("steps", []).append({
        "type": "artifact",
        "content": f"生成产物：{safe_name}",
        "artifact": artifact,
        "created_at": _now(),
    })
    return save_task(config, task)



def delete_task(config: Dict[str, Any], task_id: str, delete_artifacts: bool = True) -> bool:
    task = load_task(config, task_id)
    path = tasks_dir(config) / f"{task_id}.json"
    if not task or not path.exists():
        return False
    path.unlink(missing_ok=True)
    if delete_artifacts:
        import shutil
        art_dir = tasks_dir(config) / f"{task_id}_artifacts"
        if art_dir.exists():
            shutil.rmtree(art_dir, ignore_errors=True)
    return True


def continue_task(config: Dict[str, Any], task_id: str | None = None, note: str = "继续任务") -> Dict[str, Any] | None:
    task = load_task(config, task_id) if task_id else get_active_task(config)
    if not task:
        return None
    old = task.get("status")
    task["status"] = "running"
    task.setdefault("steps", []).append({"type": "continue", "content": note, "created_at": _now()})
    _append_history(task, "continued", {"from": old, "note": note})
    return save_task(config, task)


def add_markdown_artifact(config: Dict[str, Any], task_id: str, title: str, content: str) -> Dict[str, Any] | None:
    filename = (title or "artifact").strip().replace(" ", "_")
    if not filename.endswith(".md"):
        filename += ".md"
    return add_task_artifact(config, task_id, filename, content)



def set_current_step(config: Dict[str, Any], task_id: str, current_step: int) -> Dict[str, Any] | None:
    task = load_task(config, task_id)
    if not task:
        return None
    old = task.get("current_step", 0)
    task["current_step"] = max(0, int(current_step))
    _append_history(task, "current_step_changed", {"from": old, "to": task["current_step"]})
    return save_task(config, task)


def add_subtask(config: Dict[str, Any], task_id: str, title: str, status: str = "draft") -> Dict[str, Any] | None:
    task = load_task(config, task_id)
    if not task:
        return None
    subtask = {"id": f"sub_{uuid.uuid4().hex[:8]}", "title": title, "status": status, "created_at": _now()}
    task.setdefault("subtasks", []).append(subtask)
    _append_history(task, "subtask_added", {"subtask": subtask})
    return save_task(config, task)


def preview_artifact(config: Dict[str, Any], task_id: str, filename: str | None = None) -> str:
    task = load_task(config, task_id)
    if not task:
        return ""
    artifacts = task.get("artifacts", []) or []
    if not artifacts:
        return ""
    artifact = None
    if filename:
        artifact = next((x for x in artifacts if x.get("filename") == filename), None)
    artifact = artifact or artifacts[-1]
    path = get_data_dir(config) / str(artifact.get("path", ""))
    if path.exists() and path.is_file():
        return path.read_text(encoding="utf-8", errors="ignore")[:20000]
    return ""

def export_task(config: Dict[str, Any], task_id: str) -> Path | None:
    task = load_task(config, task_id)
    if not task:
        return None
    export_dir = get_data_dir(config) / "exports" / "tasks"
    export_dir.mkdir(parents=True, exist_ok=True)
    out = export_dir / f"{task_id}.md"
    lines = [f"# {task.get('goal', task_id)}", "", f"状态：{task.get('status')}", f"当前步骤：{task.get('current_step', 0)}", f"创建时间：{task.get('created_at')}", f"更新时间：{task.get('updated_at')}", "", "## Plan"]
    for i, step in enumerate(task.get("plan", []) or [], 1):
        desc = step.get("description") or step.get("action") or str(step)
        lines.append(f"{i}. {desc}")
    lines.extend(["", "## Steps"])
    for i, step in enumerate(task.get("steps", []) or [], 1):
        lines.append(f"{i}. [{step.get('created_at','')}] {step.get('type','note')}: {step.get('content','')}")
    lines.extend(["", "## Artifacts"])
    for art in task.get("artifacts", []) or []:
        lines.append(f"- {art.get('filename')}：{art.get('path')}")
    lines.extend(["", "## Subtasks"])
    for sub in task.get("subtasks", []) or []:
        lines.append(f"- [{sub.get('status')}] {sub.get('title')} ({sub.get('id')})")
    lines.extend(["", "## History"])
    for h in task.get("history", []) or []:
        lines.append(f"- [{h.get('created_at')}] {h.get('event')}: {h.get('detail')}")
    out.write_text("\n".join(lines), encoding="utf-8")
    return out
