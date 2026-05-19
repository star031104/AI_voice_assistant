---
name: session_logs
version: 1.2.0
description: 查询最近会话、历史对话、刚才说过的话、之前报错和会话状态；不能编造历史。
user-invocable: true
metadata:
  openclaw:
    requires:
      tools:
      - session_search
      - session_status
      - sessions_history
      - session_context
  local_agent:
    supports_workflow: true
    workflow_file: workflow.yaml
    execution_mode: hybrid
    recommended_format: skill_md_plus_workflow_yaml
---

# Session Logs Skill

Answer questions about recent conversation and session history.

## When to Use

Use this skill when the user asks:

- 刚才我说了什么
- 上次聊到哪了
- 之前我们讨论过什么
- 最近的报错是什么
- 找一下历史会话
- 继续刚才的话题

## When NOT to Use

Do not use this skill to invent missing history. If the session search finds nothing, say so.

## Tool Guidance

The external workflow calls `session_search` with the user's query.
Use `session_status` for current topic/status questions.
Use `sessions_history` only when broader history is needed.

## Response Requirements

- Distinguish directly found history from inference.
- Quote only short relevant snippets when necessary.
- If nothing is found, ask for more detail instead of guessing.

## Safety Boundaries

Do not expose internal message IDs or hidden tool traces.
