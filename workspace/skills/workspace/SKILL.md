---
name: workspace
version: 1.1.0
description: 读取或写入长期工作区资料，例如项目背景、任务、知识库和技术笔记；只有用户明确要求保存时才写入。
user-invocable: true
metadata:
  openclaw:
    requires:
      tools:
      - workspace_read
      - workspace_note
      - workspace_edit
  local_agent:
    execution_mode: prompt
    recommended_format: pure_skill_md
---

# Workspace Memory Skill

Use workspace files for long-term project memory, not private personal facts.

## When to Use

Use this skill when the user asks to:

- read project background
- save a project note
- record a task
- update a knowledge base
- keep technical decisions for future work

## When NOT to Use

Do not use workspace for QQ, 微信, phone numbers, home location, private identity facts, or ordinary “remember this” personal preferences. Those belong to the memory system.

## Tool Guidance

- Use `workspace_read` to read existing project notes.
- Use `workspace_note` only when the user clearly asks to save project/work notes.
- Use `workspace_edit` only for explicit modifications.

## Response Requirements

- Confirm what section or file will be affected before write operations.
- If a write action requires confirmation, ask the user to confirm instead of pretending it happened.

## Safety Boundaries

Do not expose private workspace contents unless the user asks for them. Do not write hidden chain-of-thought or internal tool JSON to workspace.
