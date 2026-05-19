from __future__ import annotations

import shutil
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Iterable

import yaml

EXCLUDE_DIRS = {
    'data', 'logs', 'docs', '__pycache__', '.git', '.idea', '.venv', 'venv',
    '.pytest_cache', '.mypy_cache', '.ruff_cache',
}
EXCLUDE_FILES = {
    '.env', 'memory.json', 'long_term_memory.json', 'runtime_state.json',
    'action_memory.json', 'skill.local.yaml',
}
EXCLUDE_SUFFIXES = {'.pyc', '.pyo'}
PRIVATE_NAME_HINTS = {
    'sessions', 'pending_actions', 'pending_tts', 'cache', 'outputs', '.trash',
    'workflow_runs', 'tasks', 'runtime_state', 'exports',
}
AUDIO_CACHE_SUFFIXES = {'.wav', '.mp3', '.ogg', '.aac', '.raw'}

# workspace/skills 是项目能力库，应该导出；这些 markdown 是运行期长期记忆/项目沉淀，默认不导出原文。
PRIVATE_WORKSPACE_FILES = {
    'USER.md', 'PROJECT.md', 'TASKS.md', 'KNOWLEDGE.md',
}


def _rel_posix(path: Path, root: Path) -> str:
    return str(path.relative_to(root)).replace('\\', '/')


def should_skip(path: Path, root: Path) -> bool:
    rel = path.relative_to(root)
    rel_posix = str(rel).replace('\\', '/')
    parts = set(rel.parts)
    if parts & EXCLUDE_DIRS:
        return True
    if parts & PRIVATE_NAME_HINTS:
        return True
    if path.name in EXCLUDE_FILES:
        return True
    if path.name == 'config.yaml':
        return True
    if path.name == 'CHANGELOG.md':
        return True
    if path.suffix in EXCLUDE_SUFFIXES:
        return True
    if rel.parts and rel.parts[0] == 'workspace':
        # 保留 skills 和静态说明；排除可能包含个人/项目运行沉淀的文件。
        if len(rel.parts) >= 2 and rel.parts[1] == 'skills':
            return False
        if path.is_file() and path.name in PRIVATE_WORKSPACE_FILES:
            return True
    # 保留 assets/voices 下的示例参考音频；排除其他运行期音频缓存。
    if path.suffix.lower() in AUDIO_CACHE_SUFFIXES and not rel_posix.startswith('assets/voices/'):
        return True
    return False


def make_config_example(root: Path, staging: Path) -> None:
    src = root / 'config.yaml'
    if not src.exists():
        return
    data = yaml.safe_load(src.read_text(encoding='utf-8')) or {}
    data.pop('project', None)
    if 'llm' in data:
        data['llm']['api_key'] = ''
        data['llm'].setdefault('api_key_env', 'SILICONFLOW_API_KEY')
    if data.get('memory', {}).get('file'):
        data['memory']['file'] = 'data/memory/long_term_memory.json'
    out = staging / 'config.example.yaml'
    out.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding='utf-8')


def make_workspace_placeholders(staging: Path) -> None:
    workspace = staging / 'workspace'
    workspace.mkdir(parents=True, exist_ok=True)
    placeholders = {
        'USER.md': '# USER\n\n',
        'PROJECT.md': '# PROJECT\n\n',
        'TASKS.md': '# TASKS\n\n',
        'KNOWLEDGE.md': '# KNOWLEDGE\n\n',
    }
    for name, content in placeholders.items():
        target = workspace / name
        if not target.exists():
            target.write_text(content, encoding='utf-8')


def iter_tree(root: Path, max_lines: int = 800) -> Iterable[str]:
    lines = []
    for path in sorted(root.rglob('*')):
        if should_skip(path, root):
            continue
        rel = path.relative_to(root)
        depth = len(rel.parts) - 1
        prefix = '  ' * depth + ('└─ ' if depth else '')
        suffix = '/' if path.is_dir() else ''
        lines.append(f"{prefix}{path.name}{suffix}")
        if len(lines) >= max_lines:
            lines.append('...（结构过长，已截断）')
            break
    return lines


def make_readme_export(root: Path, staging: Path) -> None:
    readme = f"""# GPT-SoVITS Agent 安全导出包

导出时间：{datetime.now().astimezone().isoformat(timespec='seconds')}

这个压缩包由 `scripts/export_project.py` 生成，已排除私人数据和运行缓存：

- data/
- logs/
- .env
- config.yaml（已替换为 config.example.yaml）
- long_term_memory.json / action_memory.json / sessions / runtime_state / pending_actions / pending_tts / workflow_runs / tasks
- workspace/USER.md、PROJECT.md、TASKS.md、KNOWLEDGE.md 原文（保留空占位；保留 workspace/skills）
- 大部分运行期音频缓存

## 使用方法

1. 复制 `config.example.yaml` 为 `config.yaml`
2. 设置环境变量：`SILICONFLOW_API_KEY`
3. 安装依赖：`pip install -r requirements.txt`
4. CLI：`python main.py`
5. WebUI：`python webui.py`

## 恢复出厂状态

本项目包含：

```bash
python scripts/reset_runtime.py --all
```

它会清空记忆、会话、任务、workflow、缓存、日志和运行时状态，但保留代码、配置、assets 和 workspace/skills。

## 注意

如果你要把项目发给别人或上传 GitHub，请使用本导出包，不要直接压缩本地工作目录。
"""
    (staging / 'README_export.md').write_text(readme, encoding='utf-8')
    (staging / 'PROJECT_TREE.txt').write_text('\n'.join(iter_tree(root)), encoding='utf-8')


def export_project(output: str | None = None) -> Path:
    root = Path(__file__).resolve().parent.parent
    output_path = Path(output) if output else root.parent / f'{root.name}_export_safe.zip'
    staging = root.parent / f'{root.name}_export_staging'
    if staging.exists():
        shutil.rmtree(staging)
    staging.mkdir(parents=True)

    for path in root.rglob('*'):
        if should_skip(path, root):
            continue
        rel = path.relative_to(root)
        dest = staging / rel
        if path.is_dir():
            dest.mkdir(parents=True, exist_ok=True)
        else:
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, dest)

    make_config_example(root, staging)
    make_workspace_placeholders(staging)
    make_readme_export(root, staging)

    if output_path.exists():
        output_path.unlink()
    with zipfile.ZipFile(output_path, 'w', zipfile.ZIP_DEFLATED) as zf:
        for file in staging.rglob('*'):
            if file.is_file():
                zf.write(file, arcname=str(Path(root.name) / file.relative_to(staging)))
    shutil.rmtree(staging)
    return output_path


if __name__ == '__main__':
    path = export_project()
    print(f'已导出安全项目包：{path}')
