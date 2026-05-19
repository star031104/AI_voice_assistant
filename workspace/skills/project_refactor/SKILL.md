---
name: project_refactor
version: 1.1.0
description: 分析项目目录、入口、配置、依赖、重复代码和重构风险；适合小步、安全、可回滚的工程化改造。
user-invocable: true
metadata:
  openclaw:
    requires:
      tools:
      - read
      - process
      - search
      - task_plan
  local_agent:
    execution_mode: prompt
    recommended_format: pure_skill_md
---

# Project Refactor Skill

Analyze and improve project structure safely.

## When to Use

Use this skill when the user asks to:

- analyze a project codebase
- identify entry points and runtime chains
- find unused files or duplicate logic
- reorganize modules
- make code safer or more maintainable
- prepare prompts for Cursor or another IDE agent

## When NOT to Use

Do not perform broad rewrites without user approval.
Do not delete files based only on one static clue.

## Tool Guidance

Use `read` or `process` to inspect files when paths are available.
Use `task_plan` before large refactors.
Use `search` only for external docs or third-party project references.
Use `edit` or `apply_patch` only after confirmation.

## Response Requirements

- Start with the current architecture.
- Identify risky changes separately from safe changes.
- Prefer small steps that do not break imports or paths.
- Give Cursor prompts when the user wants IDE-assisted modification.

## Safety Boundaries

Never hide destructive changes. Do not expose internal debug JSON.
