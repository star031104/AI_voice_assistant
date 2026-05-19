from __future__ import annotations

import os
import re
import shutil
import tempfile
import time
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path
from typing import Any, Dict, Iterable, List, Tuple

import yaml

from app.config import resolve_path
from app.workspace.loader import get_workspace_dir

SKILL_FILE_NAMES = ("SKILL.md", "Skill.md", "skill.md")
WORKFLOW_FILE_NAMES = ("workflow.yaml", "workflow.yml")
LOCAL_STATE_FILE = "skill.local.yaml"
MAX_INSTALL_BYTES = 20 * 1024 * 1024
RISKY_SUFFIXES = {".py", ".sh", ".bash", ".zsh", ".ps1", ".bat", ".cmd", ".js", ".ts"}
ALLOWED_INSTALL_SUFFIXES = {".zip", ".md", ".markdown"}
IGNORED_DIRS = {".git", "__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache", "node_modules", ".venv", "venv"}


def safe_skill_name(name: str) -> str:
    raw = str(name or "").strip().lower().replace(" ", "_")
    raw = re.sub(r"[^a-z0-9_\-]", "_", raw)
    raw = re.sub(r"_+", "_", raw).strip("_-")
    if not raw:
        raise ValueError("Skill 名称不能为空")
    if raw in {".", ".."} or len(raw) > 80:
        raise ValueError("Skill 名称不合法")
    return raw


def get_skills_dir(config: Dict[str, Any]) -> Path:
    workspace_cfg = config.get("workspace", {}) or {}
    workspace_dir = get_workspace_dir(config)
    skills_dir = workspace_dir / workspace_cfg.get("skills_dir", "skills")
    skills_dir.mkdir(parents=True, exist_ok=True)
    return skills_dir.resolve()


def find_skill_file(skill_dir: Path) -> Path | None:
    for name in SKILL_FILE_NAMES:
        path = skill_dir / name
        if path.exists() and path.is_file():
            return path
    return None


def find_workflow_file(skill_dir: Path, meta: Dict[str, Any] | None = None) -> Path | None:
    meta = meta or {}
    local_agent = ((meta.get("metadata") or {}).get("local_agent") or {}) if isinstance(meta.get("metadata"), dict) else {}
    candidate = local_agent.get("workflow_file") or meta.get("workflow_file")
    if candidate:
        path = (skill_dir / str(candidate)).resolve()
        try:
            path.relative_to(skill_dir.resolve())
        except ValueError:
            return None
        if path.exists() and path.is_file():
            return path
    for name in WORKFLOW_FILE_NAMES:
        path = skill_dir / name
        if path.exists() and path.is_file():
            return path
    return None


def parse_frontmatter(text: str) -> tuple[Dict[str, Any], str]:
    if text.startswith("---"):
        parts = text.split("---", 2)
        if len(parts) >= 3:
            try:
                meta = yaml.safe_load(parts[1]) or {}
                return meta if isinstance(meta, dict) else {}, parts[2].strip()
            except Exception:
                return {}, text
    return {}, text


def read_skill_markdown(skill_dir: Path) -> tuple[Path | None, Dict[str, Any], str, str]:
    path = find_skill_file(skill_dir)
    if not path:
        return None, {}, "", ""
    text = path.read_text(encoding="utf-8", errors="ignore")
    meta, body = parse_frontmatter(text)
    return path, meta, body, text


def read_local_state(skill_dir: Path) -> Dict[str, Any]:
    path = skill_dir / LOCAL_STATE_FILE
    if not path.exists():
        return {}
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8", errors="ignore")) or {}
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def write_local_state(skill_dir: Path, state: Dict[str, Any]) -> None:
    path = skill_dir / LOCAL_STATE_FILE
    merged = read_local_state(skill_dir)
    merged.update(state or {})
    path.write_text(yaml.safe_dump(merged, allow_unicode=True, sort_keys=False), encoding="utf-8")


def iter_skill_dirs(config: Dict[str, Any]) -> Iterable[Path]:
    skills_dir = get_skills_dir(config)
    if not skills_dir.exists():
        return []
    return sorted([p for p in skills_dir.iterdir() if p.is_dir() and find_skill_file(p)])


def _metadata_requires(meta: Dict[str, Any]) -> Dict[str, List[str]]:
    metadata = meta.get("metadata") if isinstance(meta.get("metadata"), dict) else {}
    direct_requires = meta.get("requires") if isinstance(meta.get("requires"), dict) else {}
    generic_requires = metadata.get("requires") if isinstance(metadata.get("requires"), dict) else {}
    openclaw = metadata.get("openclaw") if isinstance(metadata.get("openclaw"), dict) else {}
    openclaw_requires = openclaw.get("requires") if isinstance(openclaw.get("requires"), dict) else {}
    result: Dict[str, List[str]] = {"tools": [], "bins": [], "config": [], "python": []}
    for src in (direct_requires, generic_requires, openclaw_requires):
        for key in result:
            values = src.get(key) or []
            if isinstance(values, str):
                values = [values]
            result[key].extend([str(x) for x in values if str(x).strip()])
    for key in result:
        result[key] = list(dict.fromkeys(result[key]))
    return result


def _detect_files(skill_dir: Path) -> Dict[str, Any]:
    files: List[str] = []
    risky_files: List[str] = []
    has_scripts = False
    has_references = (skill_dir / "references").exists()
    has_assets = (skill_dir / "assets").exists()
    for path in skill_dir.rglob("*"):
        if any(part in IGNORED_DIRS for part in path.parts):
            continue
        if path.is_file():
            rel = path.relative_to(skill_dir).as_posix()
            files.append(rel)
            if path.suffix.lower() in RISKY_SUFFIXES:
                risky_files.append(rel)
            if "scripts" in path.parts:
                has_scripts = True
    return {
        "files": sorted(files),
        "risky_files": sorted(risky_files),
        "has_scripts": has_scripts or bool(risky_files),
        "has_references": has_references,
        "has_assets": has_assets,
    }


def validate_skill_dir(skill_dir: str | Path, config: Dict[str, Any] | None = None) -> Dict[str, Any]:
    skill_dir = Path(skill_dir).resolve()
    skill_file, meta, body, _text = read_skill_markdown(skill_dir)
    errors: List[str] = []
    warnings: List[str] = []
    if not skill_file:
        errors.append("缺少 SKILL.md / Skill.md / skill.md")
        name = skill_dir.name
        description = ""
    else:
        name = str(meta.get("name") or skill_dir.name)
        description = str(meta.get("description") or "")
        try:
            safe_skill_name(name)
        except Exception as exc:
            errors.append(f"name 不合法：{exc}")
        if not description:
            warnings.append("缺少 description；Claude/OpenClaw 风格 Skill 依赖 description 进行选择")
        if not body.strip():
            warnings.append("SKILL.md 正文为空；建议写清 When to Use、Tool Guidance、Response Requirements")

    workflow_file = find_workflow_file(skill_dir, meta)
    workflow_status = "none"
    if workflow_file:
        try:
            raw = yaml.safe_load(workflow_file.read_text(encoding="utf-8", errors="ignore")) or {}
            raw_workflow = raw.get("workflow") if isinstance(raw, dict) and isinstance(raw.get("workflow"), dict) else raw
            if not isinstance(raw_workflow, dict):
                errors.append(f"{workflow_file.name} 不是 YAML 对象")
            elif not raw_workflow.get("steps"):
                warnings.append(f"{workflow_file.name} 没有 steps，可能不会自动执行")
            workflow_status = "external"
            if isinstance(meta.get("workflow"), dict):
                warnings.append("同时存在 workflow.yaml 和 frontmatter workflow；运行时优先使用 workflow.yaml")
        except Exception as exc:
            errors.append(f"{workflow_file.name} 解析失败：{exc}")
    elif isinstance(meta.get("workflow"), dict):
        workflow_status = "frontmatter"

    file_info = _detect_files(skill_dir)
    if file_info["risky_files"]:
        warnings.append("包含脚本或可执行文件；下载来源的脚本不会自动执行，启用前应人工审查")

    metadata = meta.get("metadata") if isinstance(meta.get("metadata"), dict) else {}
    openclaw = metadata.get("openclaw") if isinstance(metadata.get("openclaw"), dict) else {}
    if openclaw.get("install"):
        warnings.append("包含 OpenClaw install 声明；本项目只记录依赖，不会自动执行安装命令")

    requires = _metadata_requires(meta)
    missing_bins: List[str] = []
    for bin_name in requires.get("bins", []):
        if shutil.which(bin_name) is None:
            missing_bins.append(bin_name)
    if missing_bins:
        warnings.append("当前环境缺少命令依赖：" + ", ".join(missing_bins))

    state = read_local_state(skill_dir)
    enabled = state.get("enabled")
    if enabled is None:
        enabled = True

    return {
        "ok": not errors,
        "errors": errors,
        "warnings": warnings,
        "name": name,
        "description": description,
        "path": str(skill_dir),
        "skill_file": str(skill_file) if skill_file else "",
        "workflow_file": str(workflow_file) if workflow_file else "",
        "workflow_status": workflow_status,
        "requires": requires,
        "state": state,
        "enabled": bool(enabled),
        **file_info,
    }


def collect_skill_catalog(config: Dict[str, Any], include_disabled: bool = True) -> List[Dict[str, Any]]:
    items: List[Dict[str, Any]] = []
    for skill_dir in iter_skill_dirs(config):
        report = validate_skill_dir(skill_dir, config)
        if not include_disabled and not report.get("enabled", True):
            continue
        items.append(report)
    return items


def _copy_skill_tree(src: Path, dest: Path) -> None:
    def ignore(_dir: str, names: List[str]) -> set[str]:
        ignored = set()
        for name in names:
            if name in IGNORED_DIRS or name == LOCAL_STATE_FILE or name.endswith(".pyc") or name.endswith(".pyo"):
                ignored.add(name)
        return ignored
    shutil.copytree(src, dest, ignore=ignore)


def _safe_extract_zip(zip_path: Path, dest: Path) -> None:
    with zipfile.ZipFile(zip_path) as zf:
        total = sum(i.file_size for i in zf.infolist())
        if total > MAX_INSTALL_BYTES:
            raise ValueError(f"Skill 压缩包过大：{total} bytes，最大允许 {MAX_INSTALL_BYTES} bytes")
        dest_resolved = dest.resolve()
        for info in zf.infolist():
            target = (dest / info.filename).resolve()
            try:
                target.relative_to(dest_resolved)
            except ValueError:
                raise ValueError(f"压缩包包含路径穿越条目：{info.filename}")
        zf.extractall(dest)


def _find_skill_root(path: Path) -> Path:
    if find_skill_file(path):
        return path
    candidates = [p for p in path.rglob("*") if p.is_dir() and find_skill_file(p)]
    if not candidates:
        raise ValueError("没有找到 SKILL.md / Skill.md / skill.md")
    candidates.sort(key=lambda p: len(p.relative_to(path).parts))
    return candidates[0]


def _max_install_bytes(config: Dict[str, Any] | None = None) -> int:
    cfg = (((config or {}).get("skills", {}) or {}).get("package_manager", {}) or {})
    try:
        return max(1024 * 1024, int(cfg.get("max_install_bytes", MAX_INSTALL_BYTES) or MAX_INSTALL_BYTES))
    except Exception:
        return MAX_INSTALL_BYTES


def _download_to_temp(url: str, tmp: Path, config: Dict[str, Any] | None = None) -> Path:
    if not re.match(r"^https?://", url, flags=re.I):
        raise ValueError("仅支持 http/https URL")
    limit = _max_install_bytes(config)
    parsed = urllib.parse.urlparse(url)
    suffix = Path(urllib.parse.unquote(parsed.path or "")).suffix.lower()
    if suffix not in ALLOWED_INSTALL_SUFFIXES:
        suffix = ".zip"
    req = urllib.request.Request(url, headers={"User-Agent": "local-agent-skill-installer/1.1"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        content_type = str(resp.headers.get("Content-Type") or "").lower()
        if "markdown" in content_type or "text/plain" in content_type:
            suffix = ".md"
        length = int(resp.headers.get("Content-Length") or 0)
        if length and length > limit:
            raise ValueError(f"下载文件过大：{length} bytes，最大允许 {limit} bytes")
        data = resp.read(limit + 1)
        if len(data) > limit:
            raise ValueError(f"下载文件超过大小限制：最大允许 {limit} bytes")
    target = tmp / f"downloaded_skill{suffix}"
    target.write_bytes(data)
    return target


def install_skill(source: str, config: Dict[str, Any], *, name: str = "", overwrite: bool = False, enable: bool = True, trust: str = "downloaded") -> Dict[str, Any]:
    skills_dir = get_skills_dir(config)
    tmp_obj = tempfile.TemporaryDirectory(prefix="skill_install_")
    tmp = Path(tmp_obj.name)
    try:
        src_text = str(source or "").strip()
        if not src_text:
            raise ValueError("source 不能为空")
        if re.match(r"^https?://", src_text, flags=re.I):
            pkg_cfg = (((config or {}).get("skills", {}) or {}).get("package_manager", {}) or {})
            if pkg_cfg.get("allow_url_install", True) is False:
                raise PermissionError("当前配置禁止通过 URL 安装 Skill")
            downloaded = _download_to_temp(src_text, tmp, config)
            if downloaded.suffix.lower() == ".md":
                single_dir = tmp / "single_skill"
                single_dir.mkdir(parents=True, exist_ok=True)
                shutil.copy2(downloaded, single_dir / "SKILL.md")
                skill_root = single_dir
                source_type = "url_markdown"
            else:
                extract_dir = tmp / "extract"
                extract_dir.mkdir(parents=True, exist_ok=True)
                _safe_extract_zip(downloaded, extract_dir)
                skill_root = _find_skill_root(extract_dir)
                source_type = "url_zip"
        else:
            src = resolve_path(src_text).resolve()
            if not src.exists():
                raise FileNotFoundError(f"source 不存在：{src}")
            if src.is_file() and src.suffix.lower() == ".zip":
                extract_dir = tmp / "extract"
                extract_dir.mkdir(parents=True, exist_ok=True)
                _safe_extract_zip(src, extract_dir)
                skill_root = _find_skill_root(extract_dir)
                source_type = "zip"
            elif src.is_dir():
                skill_root = _find_skill_root(src)
                source_type = "directory"
            elif src.is_file() and (src.name in SKILL_FILE_NAMES or src.suffix.lower() in {".md", ".markdown"}):
                single_dir = tmp / "single_skill"
                single_dir.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, single_dir / "SKILL.md")
                skill_root = single_dir
                source_type = "markdown"
            else:
                raise ValueError("source 只支持目录、zip 文件、单个 SKILL.md 文件或 http/https zip/Markdown URL")

        _skill_file, meta, _body, _text = read_skill_markdown(skill_root)
        target_name = safe_skill_name(name or str(meta.get("name") or skill_root.name))
        dest = (skills_dir / target_name).resolve()
        dest.relative_to(skills_dir)
        if dest.exists():
            if not overwrite:
                return {"ok": False, "error": f"Skill 已存在：{target_name}，如需覆盖请设置 overwrite=true", "name": target_name}
            shutil.rmtree(dest)
        _copy_skill_tree(skill_root, dest)
        report = validate_skill_dir(dest, config)
        write_local_state(dest, {
            "enabled": bool(enable and report.get("ok")),
            "trust": trust,
            "source": src_text,
            "source_type": source_type,
            "installed_at": time.strftime("%Y-%m-%d %H:%M:%S"),
            "risk_review_required": bool(report.get("risky_files")),
        })
        report = validate_skill_dir(dest, config)
        return {"ok": bool(report.get("ok")), "name": target_name, "path": str(dest), "report": report, "summary": f"已安装 Skill：{target_name}"}
    finally:
        tmp_obj.cleanup()


def create_skill(config: Dict[str, Any], *, name: str, description: str, body: str = "", workflow_yaml: str = "", overwrite: bool = False, enable: bool = True) -> Dict[str, Any]:
    skill_name = safe_skill_name(name)
    skills_dir = get_skills_dir(config)
    dest = (skills_dir / skill_name).resolve()
    dest.relative_to(skills_dir)
    if dest.exists() and not overwrite:
        return {"ok": False, "error": f"Skill 已存在：{skill_name}，如需覆盖请设置 overwrite=true", "name": skill_name}
    if dest.exists():
        shutil.rmtree(dest)
    dest.mkdir(parents=True, exist_ok=True)
    body = str(body or "").strip() or f"# {skill_name}\n\n## When to Use\n\nUse this skill when the user request matches: {description}\n\n## When NOT to Use\n\nDo not use this skill for unrelated requests or when another more specific Skill applies.\n\n## Tool Guidance\n\nPrefer existing low-risk tools. Use write, shell, install, or code execution tools only after explicit confirmation.\n\n## Response Requirements\n\nAnswer naturally and do not expose internal JSON. Mention uncertainty when information is insufficient.\n\n## Safety Boundaries\n\nDownloaded scripts or install commands must not run automatically.\n"
    if body.startswith("---"):
        skill_text = body
    else:
        meta = {"name": skill_name, "version": "1.0.0", "description": description, "user-invocable": True}
        skill_text = "---\n" + yaml.safe_dump(meta, allow_unicode=True, sort_keys=False).strip() + "\n---\n\n" + body + "\n"
    (dest / "SKILL.md").write_text(skill_text, encoding="utf-8")
    if workflow_yaml.strip():
        # Validate before writing as much as possible.
        parsed = yaml.safe_load(workflow_yaml) or {}
        if not isinstance(parsed, dict):
            raise ValueError("workflow_yaml 必须是 YAML 对象")
        (dest / "workflow.yaml").write_text(workflow_yaml.strip() + "\n", encoding="utf-8")
    write_local_state(dest, {"enabled": bool(enable), "trust": "local", "created_at": time.strftime("%Y-%m-%d %H:%M:%S"), "created_by": "skill_create_tool"})
    report = validate_skill_dir(dest, config)
    return {"ok": bool(report.get("ok")), "name": skill_name, "path": str(dest), "report": report, "summary": f"已创建 Skill：{skill_name}"}


def set_skill_enabled(config: Dict[str, Any], name: str, enabled: bool) -> Dict[str, Any]:
    skill_name = safe_skill_name(name)
    skill_dir = get_skills_dir(config) / skill_name
    if not skill_dir.exists() or not find_skill_file(skill_dir):
        return {"ok": False, "error": f"Skill 不存在：{skill_name}", "name": skill_name}
    write_local_state(skill_dir, {"enabled": bool(enabled), "updated_at": time.strftime("%Y-%m-%d %H:%M:%S")})
    return {"ok": True, "name": skill_name, "enabled": bool(enabled), "summary": f"已{'启用' if enabled else '禁用'} Skill：{skill_name}"}



def uninstall_skill(config: Dict[str, Any], *, name: str, purge: bool = False) -> Dict[str, Any]:
    """Uninstall a Skill package.

    Default behavior is safe-uninstall: move the Skill directory into
    workspace/skills/.trash so it no longer loads but can still be restored
    manually. Set purge=True to permanently delete it.
    """
    skill_name = safe_skill_name(name)
    skills_dir = get_skills_dir(config)
    skill_dir = (skills_dir / skill_name).resolve()
    try:
        skill_dir.relative_to(skills_dir)
    except ValueError:
        return {"ok": False, "name": skill_name, "error": "Skill 路径越界，已拒绝卸载。"}
    if not skill_dir.exists() or not find_skill_file(skill_dir):
        return {"ok": False, "name": skill_name, "error": f"Skill 不存在：{skill_name}"}

    if purge:
        shutil.rmtree(skill_dir)
        return {"ok": True, "name": skill_name, "purged": True, "summary": f"已永久删除 Skill：{skill_name}"}

    trash_dir = (skills_dir / ".trash").resolve()
    trash_dir.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d_%H%M%S")
    target = (trash_dir / f"{skill_name}_{stamp}").resolve()
    try:
        target.relative_to(trash_dir)
    except ValueError:
        return {"ok": False, "name": skill_name, "error": "回收站路径越界，已拒绝卸载。"}
    shutil.move(str(skill_dir), str(target))
    return {
        "ok": True,
        "name": skill_name,
        "purged": False,
        "trash_path": str(target),
        "summary": f"已卸载 Skill：{skill_name}，已移到 .trash，可手动恢复。",
    }

def inspect_skill(config: Dict[str, Any], name: str, max_chars: int = 6000) -> Dict[str, Any]:
    skill_name = safe_skill_name(name)
    skill_dir = get_skills_dir(config) / skill_name
    report = validate_skill_dir(skill_dir, config)
    if not report.get("skill_file"):
        return {"ok": False, "error": f"Skill 不存在或缺少 SKILL.md：{skill_name}", "name": skill_name}
    skill_file = Path(report["skill_file"])
    content = skill_file.read_text(encoding="utf-8", errors="ignore")[:max_chars]
    workflow_content = ""
    if report.get("workflow_file"):
        workflow_content = Path(report["workflow_file"]).read_text(encoding="utf-8", errors="ignore")[:max_chars]
    return {"ok": report.get("ok"), "name": skill_name, "report": report, "content": content, "workflow": workflow_content, "summary": f"已读取 Skill：{skill_name}"}
