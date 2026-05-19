from pathlib import Path
from typing import Any, Dict, Iterable, List

from app.config import PROJECT_ROOT, resolve_path


DEFAULT_WORKSPACE_FILES = [
    "AGENTS.md",
    "SOUL.md",
    "USER.md",
    "TOOLS.md",
]


def _read_text(path: Path, max_chars: int | None = None) -> str:
    if not path.exists() or not path.is_file():
        return ""
    text = path.read_text(encoding="utf-8", errors="ignore").strip()
    if max_chars and len(text) > max_chars:
        return text[:max_chars] + "\n...（内容过长，已截断）"
    return text


def get_workspace_dir(config: Dict[str, Any]) -> Path:
    workspace_config = config.get("workspace", {})
    workspace_dir = workspace_config.get("dir", "workspace")
    return resolve_path(workspace_dir)


def load_workspace_sections(config: Dict[str, Any], file_names: List[str] | None = None) -> Dict[str, str]:
    workspace_config = config.get("workspace", {})
    workspace_dir = get_workspace_dir(config)
    files: Iterable[str] = file_names or workspace_config.get("files", DEFAULT_WORKSPACE_FILES)
    max_chars = int(workspace_config.get("max_chars_per_file", 4000))

    sections: Dict[str, str] = {}
    for file_name in files:
        path = workspace_dir / file_name
        text = _read_text(path, max_chars=max_chars)
        if text:
            sections[file_name] = text
    return sections



def _parse_frontmatter(text: str) -> tuple[Dict[str, Any], str]:
    if text.startswith("---"):
        parts = text.split("---", 2)
        if len(parts) >= 3:
            try:
                import yaml
                meta = yaml.safe_load(parts[1]) or {}
                return meta if isinstance(meta, dict) else {}, parts[2].strip()
            except Exception:
                return {}, text
    return {}, text


def _skill_enabled(config: Dict[str, Any], name: str, meta: Dict[str, Any]) -> bool:
    skills_cfg = config.get("skills", {}) or {}
    allow = skills_cfg.get("allow") or []
    deny = set(skills_cfg.get("deny") or [])
    entries = skills_cfg.get("entries") or {}
    if name in deny:
        return False
    if allow and name not in allow:
        return False
    entry = entries.get(name, {}) or {}
    if entry.get("enabled") is False:
        return False
    req = meta.get("metadata", {}).get("requires", {}) if isinstance(meta.get("metadata"), dict) else meta.get("requires", {}) or {}
    for cfg_path in req.get("config", []) or []:
        cur: Any = config
        for part in str(cfg_path).split("."):
            if not isinstance(cur, dict) or part not in cur:
                return False
            cur = cur[part]
    return True


def load_skill_texts(config: Dict[str, Any], skill_names: List[str] | None = None) -> Dict[str, str]:
    """Load selected Skill package instructions.

    New behavior: supports SKILL.md / Skill.md / skill.md and external workflow.yaml
    through app.skills.loader. This keeps Claude/OpenClaw-style prompt skills
    compatible while preserving this project's structured workflow extension.
    """
    max_chars = int((config.get("workspace", {}) or {}).get("max_chars_per_skill", 3000))
    try:
        from app.skills.loader import load_skill_definitions
    except Exception:
        return {}

    definitions = load_skill_definitions(config)
    selected = skill_names or list(definitions.keys())
    result: Dict[str, str] = {}
    for name in selected:
        skill = definitions.get(name)
        if not skill:
            # allow folder name lookup when meta.name differs
            for candidate in definitions.values():
                if Path(candidate.root).name == name:
                    skill = candidate
                    break
        if not skill:
            continue
        text = skill.raw_text or _read_text(Path(skill.skill_file or skill.path), max_chars=max_chars)
        if len(text) > max_chars:
            text = text[:max_chars] + "\n...（Skill 内容过长，已截断）"
        header = [f"Skill package: {skill.name} v{skill.version}", f"description: {skill.description}", f"mode: {skill.execution_mode}"]
        if skill.workflow.enabled:
            header.append("runtime_workflow: available")
        if skill.has_scripts:
            header.append("scripts: present but not auto-executed")
        if skill.required_tools:
            header.append("required_tools: " + ", ".join(skill.required_tools))
        if skill.required_bins:
            header.append("required_bins: " + ", ".join(skill.required_bins))
        result[skill.name] = "\n".join(header) + "\n\n" + text
    return result


def build_workspace_prompt(config: Dict[str, Any], skill_names: List[str] | None = None, file_names: List[str] | None = None) -> str:
    sections = load_workspace_sections(config, file_names=file_names)
    skills = load_skill_texts(config, skill_names=skill_names)

    parts: List[str] = []
    for name, text in sections.items():
        parts.append(f"# {name}\n{text}")

    if skills:
        skill_parts = [f"## skill:{name}\n{text}" for name, text in skills.items()]
        parts.append("# Loaded Skills\n" + "\n\n".join(skill_parts))

    return "\n\n".join(parts).strip()
