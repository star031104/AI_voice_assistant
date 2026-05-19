---
name: time
version: 1.2.0
description: 当前时间、日期、星期和时区查询；保留为老格式 frontmatter workflow 的轻量兼容示例。
user-invocable: true
metadata:
  openclaw:
    requires:
      tools:
      - current_time
  local_agent:
    execution_mode: legacy_frontmatter_workflow
    recommended_format: legacy_frontmatter_workflow
    notes: Only for compact built-in one-step workflow compatibility.
workflow:
  enabled: true
  auto_execute: true
  priority: 90
  triggers:
  - 现在几点
  - 当前时间
  - 今天日期
  - 今天星期
  - 几号了
  - 几点了
  - 现在时间
  - 当前日期
  steps:
  - id: get_time
    tool: current_time
    save_as: time
  final:
    type: llm_summary
    instruction: 直接告诉用户当前时间、日期、星期和时区；不要输出内部工具 JSON。
---

# Time Skill

Return current time, date, weekday, and timezone.

## When to Use

Use this skill when the user asks:

- 现在几点
- 今天几号
- 今天星期几
- 当前时间
- 当前日期
- 某个时区现在几点

## When NOT to Use

Do not use this skill for schedule planning, reminders, or calendar creation unless the user explicitly asks for those features.

## Tool Guidance

This built-in Skill intentionally keeps a tiny legacy frontmatter workflow for compatibility testing. It calls `current_time` and then summarizes the result.

New public Skills should generally prefer `SKILL.md + workflow.yaml` for workflow-based behavior.

## Response Requirements

Answer directly and clearly. Include timezone when available.

## Safety Boundaries

Do not expose internal JSON or workflow fields.
