---
name: skill_creator
version: 2.1.0
description: 创建、校验、安装、启用、禁用和维护 Claude Code / OpenClaw 风格 Skill 包，也能把旧 workflow Skill 转成 SKILL.md + workflow.yaml。
user-invocable: true
metadata:
  openclaw:
    requires:
      tools:
      - skill_list
      - skill_inspect
      - skill_validate
      - skill_install
      - skill_create
      - skill_enable
  local_agent:
    execution_mode: prompt
    recommended_format: pure_skill_md
---

# Skill Creator Skill

Create and maintain Skill packages for this local Agent runtime.

## When to Use

Use this skill when the user asks to:

- create a new Skill from requirements
- install a Skill from a folder, zip, single `SKILL.md`, or URL
- validate whether a downloaded Skill is usable
- inspect, enable, or disable an installed Skill
- convert an old frontmatter workflow Skill into `SKILL.md + workflow.yaml`
- design Skills compatible with OpenClaw or Claude Code style

## Package Format

Preferred structure:

```text
skill_name/
├── SKILL.md          # required: portable instructions for the Agent
├── workflow.yaml     # optional: deterministic workflow extension for this runtime
├── scripts/          # optional: never auto-executed after install
├── references/       # optional: extra docs read on demand
├── assets/           # optional: templates, icons, media
└── skill.local.yaml  # local runtime state; do not publish
```

## Three Supported Skill Types

1. Pure `SKILL.md`: best for knowledge, style, writing, guidance, and flexible workflows.
2. `SKILL.md + workflow.yaml`: best for deterministic tool chains such as weather, healthcheck, search, model deployment, and GitHub research.
3. Legacy frontmatter workflow: still supported for small built-in one-step workflows, but new public Skills should avoid large workflow YAML in `SKILL.md`.

## Tool Guidance

- Use `skill_list` to see installed Skills.
- Use `skill_inspect` before changing a Skill.
- Use `skill_validate` after creating or installing a Skill.
- Use `skill_install` for local folders, zip files, single markdown files, or URLs.
- Use `skill_create` to generate a new package.
- Use `skill_enable` to enable or disable a package.

## Safety Boundaries

- Installing or creating a Skill writes files and requires confirmation.
- Downloaded scripts must not run automatically.
- OpenClaw `install` metadata is informational only; do not execute it automatically.
- If a Skill contains executable files, clearly warn the user and keep it disabled or confirmation-gated until reviewed.
