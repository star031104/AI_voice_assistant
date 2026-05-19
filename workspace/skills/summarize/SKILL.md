---
name: summarize
version: 1.1.0
description: 总结长文本、网页、日志、任务、对话或代码片段，提炼结论、要点、风险和下一步。
user-invocable: true
metadata:
  openclaw:
    requires:
      tools:
      - summary
      - web_fetch
      - session_search
      - read
      - search
  local_agent:
    execution_mode: prompt
    recommended_format: pure_skill_md
---

# Summarize Skill

Summarize long or messy information into useful conclusions.

## When to Use

Use this skill when the user asks to:

- summarize text, logs, articles, conversations, tasks, or code
- extract key points
- compare several sources
- turn long material into a short report
- list problems and next actions

## When NOT to Use

Do not summarize information that has not been provided or retrieved.
Do not invent missing context.

## Tool Guidance

Use `summary` when the material is already available.
Use `web_fetch` for a known URL.
Use `session_search` for previous conversation content.
Use `read` for local files under allowed paths.
Use `search` only when the user wants external information.

## Response Requirements

- Start with the main conclusion.
- Group details by topic.
- Mention uncertainty and missing evidence.
- Keep summaries concise unless the user asks for exhaustive detail.

## Safety Boundaries

Do not expose internal tool traces or hidden source metadata in the final answer.
