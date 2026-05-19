from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any, Dict, List

from app.config import get_data_dir


def workflow_dir(config: Dict[str, Any]) -> Path:
    p = get_data_dir(config) / "workflow_runs"
    p.mkdir(parents=True, exist_ok=True)
    return p


def make_run_id(skill_name: str) -> str:
    return f"wf_{skill_name}_{int(time.time() * 1000)}"


def _path(config: Dict[str, Any], run_id: str) -> Path:
    safe = "".join(ch for ch in str(run_id) if ch.isalnum() or ch in "_-.")
    return workflow_dir(config) / f"{safe}.json"


def save_workflow_run(config: Dict[str, Any], run: Dict[str, Any]) -> Dict[str, Any]:
    run = dict(run or {})
    run.setdefault("id", make_run_id(str(run.get("skill") or "skill")))
    run["updated_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
    path = _path(config, run["id"])
    path.write_text(json.dumps(run, ensure_ascii=False, indent=2), encoding="utf-8")
    return run


def load_workflow_run(config: Dict[str, Any], run_id: str) -> Dict[str, Any]:
    path = _path(config, run_id)
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def list_workflow_runs(config: Dict[str, Any], status: str | None = None, limit: int = 20) -> List[Dict[str, Any]]:
    runs: List[Dict[str, Any]] = []
    for path in sorted(workflow_dir(config).glob("wf_*.json"), key=lambda p: p.stat().st_mtime, reverse=True):
        try:
            item = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            continue
        if status and item.get("status") != status:
            continue
        runs.append(item)
        if len(runs) >= limit:
            break
    return runs


def update_workflow_run(config: Dict[str, Any], run_id: str, **updates: Any) -> Dict[str, Any]:
    run = load_workflow_run(config, run_id)
    if not run:
        run = {"id": run_id}
    run.update(updates)
    return save_workflow_run(config, run)


def workflow_run_summary(run: Dict[str, Any]) -> Dict[str, Any]:
    """Return a compact workflow run summary for WebUI and prompts."""
    return {
        "id": run.get("id"),
        "skill": run.get("skill"),
        "version": run.get("version"),
        "status": run.get("status"),
        "current_step": run.get("current_step"),
        "next_step": run.get("next_step"),
        "execution_path": run.get("execution_path") or [],
        "updated_at": run.get("updated_at"),
        "created_at": run.get("created_at"),
        "pending_confirmation": run.get("pending_confirmation"),
    }


def list_resumable_workflow_runs(config: Dict[str, Any], limit: int = 20) -> List[Dict[str, Any]]:
    statuses = {"running", "waiting_confirmation", "failed"}
    return [workflow_run_summary(r) for r in list_workflow_runs(config, limit=limit * 3) if r.get("status") in statuses][:limit]


def mark_workflow_run_status(config: Dict[str, Any], run_id: str, status: str, **extra: Any) -> Dict[str, Any]:
    return update_workflow_run(config, run_id, status=status, **extra)
