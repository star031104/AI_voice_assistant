from __future__ import annotations

import argparse
import shutil
from pathlib import Path
from typing import Iterable, List, Sequence

RUNTIME_TARGETS = {
    "memory": [
        "data/memory",
        "data/action_memory.json",
    ],
    "sessions": [
        "data/sessions",
    ],
    "cache": [
        "data/cache",
        "data/outputs",
        "data/exports",
        "data/pending_tts",
    ],
    "tasks": [
        "data/tasks",
    ],
    "workflow": [
        "data/workflow_runs",
    ],
    "pending": [
        "data/pending_actions",
    ],
    "state": [
        "data/runtime_state.json",
        "data/runtime_state",
    ],
    "logs": [
        "logs",
    ],
    "workspace": [
        "workspace/USER.md",
        "workspace/PROJECT.md",
        "workspace/TASKS.md",
        "workspace/KNOWLEDGE.md",
    ],
}

WORKSPACE_PLACEHOLDERS = {
    "USER.md": "# USER\n\n",
    "PROJECT.md": "# PROJECT\n\n",
    "TASKS.md": "# TASKS\n\n",
    "KNOWLEDGE.md": "# KNOWLEDGE\n\n",
}


def project_root_from_script() -> Path:
    return Path(__file__).resolve().parents[1]


def _resolve(root: Path, rel: str | Path) -> Path:
    p = Path(rel)
    return p if p.is_absolute() else root / p


def remove_path(path: Path) -> bool:
    if not path.exists() and not path.is_symlink():
        return False
    if path.is_dir() and not path.is_symlink():
        shutil.rmtree(path)
    else:
        path.unlink()
    return True


def recreate_runtime_placeholders(root: Path, *, include_workspace: bool = True) -> None:
    # Core runtime dirs expected by the app.
    for rel in [
        "data/memory",
        "data/sessions",
        "data/cache/pages",
        "data/outputs/audio",
        "data/pending_actions",
        "data/tasks",
        "data/workflow_runs",
    ]:
        (root / rel).mkdir(parents=True, exist_ok=True)

    memory_file = root / "data/memory/long_term_memory.json"
    if not memory_file.exists():
        memory_file.write_text("[]", encoding="utf-8")

    if include_workspace:
        workspace_dir = root / "workspace"
        workspace_dir.mkdir(parents=True, exist_ok=True)
        # Keep workspace/skills and static files such as SOUL.md / AGENTS.md / TOOLS.md.
        # Only reset user/project/task/knowledge files that may contain personal or session data.
        for filename, content in WORKSPACE_PLACEHOLDERS.items():
            (workspace_dir / filename).write_text(content, encoding="utf-8")


def collect_targets(categories: Sequence[str]) -> list[str]:
    rels: list[str] = []
    for cat in categories:
        rels.extend(RUNTIME_TARGETS.get(cat, []))
    # Preserve order but remove duplicates.
    return list(dict.fromkeys(rels))


def reset_runtime(
    project_root: str | Path | None = None,
    *,
    categories: Sequence[str] | None = None,
    recreate: bool = True,
) -> List[Path]:
    """Reset runtime data so the agent behaves like a fresh instance.

    By default this removes all user/session/runtime state while preserving code,
    config, assets, and reusable skills.
    """
    root = Path(project_root).resolve() if project_root else project_root_from_script()
    cats = list(categories or RUNTIME_TARGETS.keys())
    removed: List[Path] = []
    for rel in collect_targets(cats):
        path = _resolve(root, rel)
        if remove_path(path):
            removed.append(path)
    if recreate:
        recreate_runtime_placeholders(root, include_workspace=("workspace" in cats))
    return removed


def clean_private_data(project_root: str | Path | None = None) -> List[Path]:
    """Backward-compatible helper used by older scripts.

    It now performs a full privacy/runtime reset, not just memory/session cleanup.
    """
    return reset_runtime(project_root, categories=list(RUNTIME_TARGETS.keys()), recreate=True)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Reset GPT-SoVITS Agent runtime/private data.")
    parser.add_argument("--project-root", default=None, help="项目根目录，默认自动取 scripts/..")
    parser.add_argument("--all", action="store_true", help="清理所有运行时数据，默认行为。")
    parser.add_argument("--memory", action="store_true", help="清理长期记忆和 Action Memory。")
    parser.add_argument("--sessions", action="store_true", help="清理会话历史。")
    parser.add_argument("--cache", action="store_true", help="清理页面/TTS/输出缓存。")
    parser.add_argument("--tasks", action="store_true", help="清理任务和任务产物。")
    parser.add_argument("--workflow", action="store_true", help="清理 workflow runs。")
    parser.add_argument("--pending", action="store_true", help="清理待确认动作。")
    parser.add_argument("--state", action="store_true", help="清理 runtime_state，例如定位缓存。")
    parser.add_argument("--logs", action="store_true", help="清理 logs。")
    parser.add_argument("--workspace", action="store_true", help="清理 USER/PROJECT/TASKS/KNOWLEDGE，保留 workspace/skills。")
    parser.add_argument("--no-recreate", action="store_true", help="只删除，不重建空目录和占位文件。")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    flag_map = {
        "memory": args.memory,
        "sessions": args.sessions,
        "cache": args.cache,
        "tasks": args.tasks,
        "workflow": args.workflow,
        "pending": args.pending,
        "state": args.state,
        "logs": args.logs,
        "workspace": args.workspace,
    }
    selected = [name for name, enabled in flag_map.items() if enabled]
    if args.all or not selected:
        selected = list(RUNTIME_TARGETS.keys())
    removed = reset_runtime(args.project_root, categories=selected, recreate=not args.no_recreate)
    print("已重置运行时数据。")
    print("清理范围：" + ", ".join(selected))
    if removed:
        print("已删除：")
        for p in removed:
            print(" -", p)
    else:
        print("没有发现需要删除的旧数据。")
    if not args.no_recreate:
        print("已重建空目录和基础占位文件。")


if __name__ == "__main__":
    main()
