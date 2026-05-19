from __future__ import annotations

import json
from typing import Any, Dict, Tuple

import yaml

from app.config import PROJECT_ROOT, load_config
from app.memory.manager import init_memory_files
from app.tools.defaults import build_default_registry
from app.workspace.memory import ensure_workspace_memory_files


def init_runtime() -> Tuple[Dict[str, Any], Any]:
    config = load_config()
    init_memory_files(config)
    ensure_workspace_memory_files(config)
    registry = build_default_registry()
    return config, registry


def to_json(data: Any) -> str:
    return json.dumps(data, ensure_ascii=False, indent=2)


def cfg_get(config: Dict[str, Any], path: str, default: Any = None) -> Any:
    cur: Any = config
    for part in path.split("."):
        if not isinstance(cur, dict):
            return default
        cur = cur.get(part, default)
    return cur


def cfg_set(config: Dict[str, Any], path: str, value: Any) -> None:
    cur = config
    parts = path.split(".")
    for part in parts[:-1]:
        cur = cur.setdefault(part, {})
    cur[parts[-1]] = value


def write_config(config: Dict[str, Any]) -> None:
    config = dict(config or {})
    includes = config.get("include_configs", []) or []
    if isinstance(includes, str):
        includes = [includes]
    section_to_file = {
        "agent": "configs/agent.yaml",
        "logging": "configs/agent.yaml",
        "context": "configs/agent.yaml",
        "diagnostics": "configs/agent.yaml",
        "performance": "configs/agent.yaml",
        "memory": "configs/memory.yaml",
        "session": "configs/memory.yaml",
        "workspace": "configs/workspace.yaml",
        "environment": "configs/environment.yaml",
        "runtime_state": "configs/environment.yaml",
        "skills": "configs/skills.yaml",
        "tts": "configs/tts.yaml",
        "rag": "configs/rag.yaml",
        "tools": "configs/tools.yaml",
        "tool_runtime": "configs/tools.yaml",
        "screen": "configs/screen.yaml",
    }
    file_sections: Dict[str, Dict[str, Any]] = {}
    for section, rel in section_to_file.items():
        if section in config and rel in includes:
            file_sections.setdefault(rel, {})[section] = config.pop(section)
    for rel, data in file_sections.items():
        path = PROJECT_ROOT / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding="utf-8")
    (PROJECT_ROOT / "config.yaml").write_text(yaml.safe_dump(config, allow_unicode=True, sort_keys=False), encoding="utf-8")
