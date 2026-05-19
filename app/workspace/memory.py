from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List

from app.config import resolve_path
from app.workspace.loader import get_workspace_dir

WORKSPACE_MEMORY_FILES = ["USER.md", "SOUL.md", "PROJECT.md", "TASKS.md", "KNOWLEDGE.md"]


def ensure_workspace_memory_files(config: Dict[str, Any]) -> None:
    workspace_dir = get_workspace_dir(config)
    workspace_dir.mkdir(parents=True, exist_ok=True)
    (workspace_dir / "HISTORY").mkdir(parents=True, exist_ok=True)

    defaults = {
        "PROJECT.md": "# PROJECT\n\n记录当前项目目标、架构、重要决策和后续计划。\n",
        "TASKS.md": "# TASKS\n\n- [ ] 这里记录长期待办事项。\n",
        "KNOWLEDGE.md": "# KNOWLEDGE\n\n记录项目相关的稳定知识、环境信息和长期参考。\n",
    }
    for name, content in defaults.items():
        path = workspace_dir / name
        if not path.exists():
            path.write_text(content, encoding="utf-8")


def read_workspace_file(config: Dict[str, Any], file_name: str, max_chars: int | None = None) -> str:
    workspace_dir = get_workspace_dir(config)
    path = (workspace_dir / file_name).resolve()
    if workspace_dir.resolve() not in path.parents and path != workspace_dir.resolve():
        raise ValueError("不允许读取工作区之外的文件。")
    if not path.exists() or not path.is_file():
        return ""
    text = path.read_text(encoding="utf-8", errors="ignore")
    if max_chars and len(text) > max_chars:
        return text[:max_chars] + "\n...（内容过长，已截断）"
    return text


def append_workspace_note(config: Dict[str, Any], section: str, content: str) -> Path:
    workspace_config = config.get("workspace", {})
    if not workspace_config.get("enable_write", False):
        raise RuntimeError("workspace.enable_write 未开启，拒绝写入工作区。")

    ensure_workspace_memory_files(config)
    workspace_dir = get_workspace_dir(config)
    section = str(section or "HISTORY").strip().upper()
    content = str(content or "").strip()
    if not content:
        raise ValueError("写入内容不能为空。")

    if section in {"USER", "PROJECT", "TASKS", "KNOWLEDGE"}:
        path = workspace_dir / f"{section}.md"
    else:
        day = datetime.now().strftime("%Y-%m-%d")
        path = workspace_dir / "HISTORY" / f"{day}.md"

    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with path.open("a", encoding="utf-8") as f:
        f.write(f"\n\n## {timestamp}\n\n{content}\n")
    return path


def build_workspace_memory_prompt(config: Dict[str, Any]) -> str:
    workspace_config = config.get("workspace", {})
    if not workspace_config.get("enable_memory", True):
        return ""
    ensure_workspace_memory_files(config)
    max_chars = int(workspace_config.get("max_chars_per_memory_file", 2500))
    parts: List[str] = []
    for name in workspace_config.get("memory_files", WORKSPACE_MEMORY_FILES):
        text = read_workspace_file(config, name, max_chars=max_chars).strip()
        if text:
            parts.append(f"# Workspace Memory: {name}\n{text}")
    return "\n\n".join(parts).strip()
