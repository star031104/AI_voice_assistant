---
name: planning
version: 1.1.0
description: 为复杂任务生成轻量计划，拆分目标、信息收集、工具调用、检查点和最终交付。
user-invocable: true
metadata:
  openclaw:
    requires:
      tools:
      - task_plan
      - task_continue
  local_agent:
    execution_mode: prompt
    recommended_format: pure_skill_md
---

# Planning Skill

Create lightweight plans for multi-step work.

## When to Use

Use this skill when the user asks for:

- a complex implementation
- project analysis
- multi-step troubleshooting
- writing plus verification
- repeated work that should be tracked
- “继续”, “下一步”, or “按计划来” after a plan exists

## When NOT to Use

Do not plan ordinary greetings, short Q&A, or simple one-step edits.

## Tool Guidance

Use `task_plan` for a new plan.
Use `task_continue` when the user wants to continue an existing task.
Use tools only as needed; do not plan endlessly.

## Response Requirements

- Make the plan short and actionable.
- Identify what can be done now and what needs confirmation.
- After tools run, update the answer with concrete results, not just the plan.

## Safety Boundaries

Planning does not override tool permissions. Write, delete, shell, and network actions must follow runtime policy.
