from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List

import yaml

from app.skills.models import SkillDefinition, SkillWorkflow, SkillWorkflowStep
from app.skills.package import (
    find_workflow_file,
    iter_skill_dirs,
    parse_frontmatter,
    read_local_state,
    read_skill_markdown,
    validate_skill_dir,
)


def _requires_from_meta(meta: Dict[str, Any]) -> Dict[str, List[str]]:
    metadata = meta.get("metadata") if isinstance(meta.get("metadata"), dict) else {}
    direct_requires = meta.get("requires") if isinstance(meta.get("requires"), dict) else {}
    generic_requires = metadata.get("requires") if isinstance(metadata.get("requires"), dict) else {}
    openclaw = metadata.get("openclaw") if isinstance(metadata.get("openclaw"), dict) else {}
    openclaw_requires = openclaw.get("requires") if isinstance(openclaw.get("requires"), dict) else {}
    out: Dict[str, List[str]] = {"tools": [], "bins": [], "config": [], "python": []}
    for src in (direct_requires, generic_requires, openclaw_requires):
        for key in out:
            values = src.get(key) or []
            if isinstance(values, str):
                values = [values]
            out[key].extend([str(x) for x in values if str(x).strip()])
    for key in out:
        out[key] = list(dict.fromkeys(out[key]))
    return out


def _skill_enabled(config: Dict[str, Any], name: str, meta: Dict[str, Any], skill_dir: Path | None = None) -> bool:
    state = read_local_state(skill_dir) if skill_dir else {}
    if state.get("enabled") is False:
        return False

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

    req = _requires_from_meta(meta)
    for cfg_path in req.get("config", []) or []:
        cur: Any = config
        for part in str(cfg_path).split("."):
            if not isinstance(cur, dict) or part not in cur:
                return False
            cur = cur[part]
    return True


def _step_from_item(item: Dict[str, Any], idx: int) -> SkillWorkflowStep:
    return SkillWorkflowStep(
        id=str(item.get("id") or f"step_{idx}"),
        tool=str(item.get("tool") or ""),
        args=item.get("args") if isinstance(item.get("args"), dict) else {},
        when=str(item.get("when") or "always"),
        save_as=str(item.get("save_as") or item.get("id") or f"step_{idx}"),
        continue_on_error=bool(item.get("continue_on_error", False)),
        required=bool(item.get("required", True)),
        description=str(item.get("description") or ""),
        action=str(item.get("action") or ("tool" if item.get("tool") else "noop")),
        next=str(item.get("next") or ""),
        on_success=str(item.get("on_success") or ""),
        on_failure=str(item.get("on_failure") or ""),
        retry=int(item.get("retry", 0) or 0),
        loop_until=str(item.get("loop_until") or ""),
        max_loops=int(item.get("max_loops", 1) or 1),
        parallel=item.get("parallel") if isinstance(item.get("parallel"), list) else [],
        subworkflow=str(item.get("subworkflow") or ""),
        merge_as=str(item.get("merge_as") or ""),
        pause_on_completion=bool(item.get("pause_on_completion", False)),
        branches=item.get("branches") if isinstance(item.get("branches"), list) else [],
    )


def _parse_workflow_from_raw(raw: Dict[str, Any], meta: Dict[str, Any] | None = None) -> SkillWorkflow:
    meta = meta or {}
    if not isinstance(raw, dict):
        return SkillWorkflow(enabled=False)
    # workflow.yaml may either be the workflow object itself or {workflow: {...}}
    if isinstance(raw.get("workflow"), dict):
        raw = raw["workflow"]
    steps: List[SkillWorkflowStep] = []
    for idx, item in enumerate(raw.get("steps") or [], 1):
        if isinstance(item, dict):
            steps.append(_step_from_item(item, idx))
    return SkillWorkflow(
        enabled=bool(raw.get("enabled", bool(steps))),
        auto_execute=bool(raw.get("auto_execute", False)),
        priority=int(raw.get("priority", 0) or 0),
        triggers=[str(x) for x in (raw.get("triggers") or meta.get("triggers") or [])],
        steps=steps,
        final=raw.get("final") if isinstance(raw.get("final"), dict) else {},
        max_steps=int(raw.get("max_steps", len(steps) or 6) or 6),
        start=str(raw.get("start") or (steps[0].id if steps else "")),
        graph=bool(raw.get("graph", False) or any((s.next or s.on_success or s.on_failure or s.retry or s.loop_until or s.parallel or s.subworkflow or s.branches) for s in steps)),
        schema_version=str(raw.get("schema_version") or raw.get("version") or "1.0"),
        persist_state=bool(raw.get("persist_state", True)),
        resumable=bool(raw.get("resumable", True)),
        allow_parallel=bool(raw.get("allow_parallel", True)),
        allow_subworkflow=bool(raw.get("allow_subworkflow", True)),
    )


def _load_external_workflow(skill_dir: Path, meta: Dict[str, Any]) -> tuple[SkillWorkflow, str]:
    workflow_file = find_workflow_file(skill_dir, meta)
    if not workflow_file:
        return SkillWorkflow(enabled=False), ""
    try:
        raw = yaml.safe_load(workflow_file.read_text(encoding="utf-8", errors="ignore")) or {}
    except Exception:
        return SkillWorkflow(enabled=False), str(workflow_file)
    return _parse_workflow_from_raw(raw, meta=meta), str(workflow_file)


def _parse_workflow(meta: Dict[str, Any], skill_dir: Path | None = None) -> tuple[SkillWorkflow, str]:
    # New package style: workflow.yaml is preferred. Old frontmatter workflow remains compatible.
    if skill_dir is not None:
        wf, wf_path = _load_external_workflow(skill_dir, meta)
        if wf_path:
            return wf, wf_path
    raw = meta.get("workflow") or {}
    if not isinstance(raw, dict):
        return SkillWorkflow(enabled=False), ""
    return _parse_workflow_from_raw(raw, meta=meta), ""


def load_skill_definitions(config: Dict[str, Any], include_disabled: bool = False) -> Dict[str, SkillDefinition]:
    result: Dict[str, SkillDefinition] = {}
    for skill_dir in iter_skill_dirs(config):
        skill_file, meta, body, raw_text = read_skill_markdown(skill_dir)
        if not skill_file:
            continue
        name = str(meta.get("name") or skill_dir.name)
        if not include_disabled and not _skill_enabled(config, name, meta, skill_dir):
            continue
        workflow, workflow_file = _parse_workflow(meta, skill_dir=skill_dir)
        report = validate_skill_dir(skill_dir, config)
        state = read_local_state(skill_dir)
        requires = report.get("requires") or _requires_from_meta(meta)
        metadata = meta.get("metadata") if isinstance(meta.get("metadata"), dict) else {}
        local_agent = metadata.get("local_agent") if isinstance(metadata.get("local_agent"), dict) else {}
        execution_mode = str(local_agent.get("execution_mode") or ("workflow" if workflow.enabled and workflow_file else "legacy_frontmatter_workflow" if workflow.enabled else "prompt"))
        result[name] = SkillDefinition(
            name=name,
            version=str(meta.get("version") or "1.0.0"),
            description=str(meta.get("description") or ""),
            path=str(skill_file),
            root=str(skill_dir),
            skill_file=str(skill_file),
            workflow_file=workflow_file,
            metadata=meta,
            body=body,
            raw_text=raw_text,
            workflow=workflow,
            source=str(state.get("source_type") or meta.get("source") or "local"),
            trust=str(state.get("trust") or ((meta.get("metadata") or {}).get("trust") if isinstance(meta.get("metadata"), dict) else "local") or "local"),
            enabled=bool(report.get("enabled", True)),
            has_scripts=bool(report.get("has_scripts", False)),
            has_references=bool(report.get("has_references", False)),
            has_assets=bool(report.get("has_assets", False)),
            required_tools=[str(x) for x in requires.get("tools", [])],
            required_bins=[str(x) for x in requires.get("bins", [])],
            validation_warnings=[str(x) for x in report.get("warnings", [])],
            execution_mode=execution_mode,
        )
    return result


def load_workflow_skills(config: Dict[str, Any]) -> Dict[str, SkillDefinition]:
    return {name: skill for name, skill in load_skill_definitions(config).items() if skill.workflow.enabled}
