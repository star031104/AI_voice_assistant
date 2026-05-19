from __future__ import annotations

from pathlib import Path
from typing import Any, Dict

from app.config import resolve_path
from app.skills.package import (
    collect_skill_catalog,
    create_skill,
    get_skills_dir,
    inspect_skill,
    install_skill,
    safe_skill_name,
    set_skill_enabled,
    uninstall_skill,
    validate_skill_dir,
)
from app.tools.core.schema import Tool


def _config(context: Dict[str, Any]) -> Dict[str, Any]:
    return context.get("config", {}) if isinstance(context, dict) else {}


def skill_list_handler(args: Dict[str, Any], context: Dict[str, Any]) -> Dict[str, Any]:
    config = _config(context)
    include_disabled = bool(args.get("include_disabled", True))
    items = collect_skill_catalog(config, include_disabled=include_disabled)
    compact = []
    for item in items:
        compact.append({
            "name": item.get("name"),
            "description": item.get("description"),
            "enabled": item.get("enabled"),
            "workflow": item.get("workflow_status"),
            "has_scripts": item.get("has_scripts"),
            "requires": item.get("requires"),
            "warnings": item.get("warnings", [])[:3],
        })
    enabled_count = sum(1 for item in compact if item.get("enabled", True))
    disabled_count = len(compact) - enabled_count
    return {
        "ok": True,
        "tool": "skill_list",
        "skills_dir": str(get_skills_dir(config)),
        "count": len(compact),
        "enabled_count": enabled_count,
        "disabled_count": disabled_count,
        "include_disabled": include_disabled,
        "skills": compact,
        "summary": f"发现 {len(compact)} 个 Skill，其中启用 {enabled_count} 个，禁用 {disabled_count} 个",
    }


def skill_inspect_handler(args: Dict[str, Any], context: Dict[str, Any]) -> Dict[str, Any]:
    return {"tool": "skill_inspect", **inspect_skill(_config(context), str(args.get("name") or ""), int(args.get("max_chars") or 6000))}


def skill_validate_handler(args: Dict[str, Any], context: Dict[str, Any]) -> Dict[str, Any]:
    config = _config(context)
    name = str(args.get("name") or "").strip()
    path_arg = str(args.get("path") or "").strip()
    if path_arg:
        path = resolve_path(path_arg)
    elif name:
        path = get_skills_dir(config) / safe_skill_name(name)
    else:
        return {"ok": False, "tool": "skill_validate", "error": "需要 name 或 path"}
    report = validate_skill_dir(path, config)
    return {"ok": bool(report.get("ok")), "tool": "skill_validate", "report": report, "summary": "Skill 校验通过" if report.get("ok") else "Skill 校验失败"}


def skill_install_handler(args: Dict[str, Any], context: Dict[str, Any]) -> Dict[str, Any]:
    result = install_skill(
        str(args.get("source") or ""),
        _config(context),
        name=str(args.get("name") or ""),
        overwrite=bool(args.get("overwrite", False)),
        enable=bool(args.get("enable", True)),
        trust=str(args.get("trust") or "downloaded"),
    )
    result.setdefault("tool", "skill_install")
    return result


def skill_create_handler(args: Dict[str, Any], context: Dict[str, Any]) -> Dict[str, Any]:
    result = create_skill(
        _config(context),
        name=str(args.get("name") or ""),
        description=str(args.get("description") or ""),
        body=str(args.get("body") or ""),
        workflow_yaml=str(args.get("workflow_yaml") or ""),
        overwrite=bool(args.get("overwrite", False)),
        enable=bool(args.get("enable", True)),
    )
    result.setdefault("tool", "skill_create")
    return result



def skill_uninstall_handler(args: Dict[str, Any], context: Dict[str, Any]) -> Dict[str, Any]:
    result = uninstall_skill(_config(context), name=str(args.get("name") or ""), purge=bool(args.get("purge", False)))
    result.setdefault("tool", "skill_uninstall")
    return result

def skill_enable_handler(args: Dict[str, Any], context: Dict[str, Any]) -> Dict[str, Any]:
    result = set_skill_enabled(_config(context), str(args.get("name") or ""), bool(args.get("enabled", True)))
    result.setdefault("tool", "skill_enable")
    return result


SKILL_LIST_TOOL = Tool(
    "skill_list",
    "列出已安装的 Skill 包，包括 Claude/OpenClaw 风格 SKILL.md 和本项目 workflow 扩展。",
    {"type": "object", "properties": {"include_disabled": {"type": "boolean"}}, "required": []},
    skill_list_handler,
    group="skills",
    risk_level="low",
)

SKILL_INSPECT_TOOL = Tool(
    "skill_inspect",
    "查看某个 Skill 的 SKILL.md、workflow.yaml、依赖和校验报告。",
    {"type": "object", "properties": {"name": {"type": "string"}, "max_chars": {"type": "integer"}}, "required": ["name"]},
    skill_inspect_handler,
    group="skills",
    risk_level="low",
)

SKILL_VALIDATE_TOOL = Tool(
    "skill_validate",
    "校验 Skill 包结构是否可安装/可加载，可按 name 或 path 校验。",
    {"type": "object", "properties": {"name": {"type": "string"}, "path": {"type": "string"}}, "required": []},
    skill_validate_handler,
    group="skills",
    risk_level="low",
)

SKILL_INSTALL_TOOL = Tool(
    "skill_install",
    "从本地目录、zip 文件、单个 SKILL.md 文件或 http/https zip/Markdown URL 安装一个 Claude/OpenClaw 风格 Skill 包。写入 workspace/skills，默认需要确认。",
    {"type": "object", "properties": {"source": {"type": "string"}, "name": {"type": "string"}, "overwrite": {"type": "boolean"}, "enable": {"type": "boolean"}, "trust": {"type": "string"}}, "required": ["source"]},
    skill_install_handler,
    group="skills",
    risk_level="medium",
    write=True,
    requires_confirmation=True,
)

SKILL_CREATE_TOOL = Tool(
    "skill_create",
    "根据用户需求创建新的 Skill 包。可写入 SKILL.md 和可选 workflow.yaml。写入前需要确认。",
    {"type": "object", "properties": {"name": {"type": "string"}, "description": {"type": "string"}, "body": {"type": "string"}, "workflow_yaml": {"type": "string"}, "overwrite": {"type": "boolean"}, "enable": {"type": "boolean"}}, "required": ["name", "description"]},
    skill_create_handler,
    group="skills",
    risk_level="medium",
    write=True,
    requires_confirmation=True,
)

SKILL_ENABLE_TOOL = Tool(
    "skill_enable",
    "启用或禁用已安装的 Skill。用于安装后开关 Skill，不执行脚本。写入前需要确认。",
    {"type": "object", "properties": {"name": {"type": "string"}, "enabled": {"type": "boolean"}}, "required": ["name", "enabled"]},
    skill_enable_handler,
    group="skills",
    risk_level="medium",
    write=True,
    requires_confirmation=True,
)


SKILL_UNINSTALL_TOOL = Tool(
    "skill_uninstall",
    "卸载已安装的 Skill。默认移到 workspace/skills/.trash，不直接执行脚本；purge=true 时永久删除。写入前需要确认。",
    {"type": "object", "properties": {"name": {"type": "string"}, "purge": {"type": "boolean"}}, "required": ["name"]},
    skill_uninstall_handler,
    group="skills",
    risk_level="medium",
    write=True,
    requires_confirmation=True,
)
