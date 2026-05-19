---
name: memory
version: 1.1.0
description: 读取、解释、更新或删除用户长期记忆、偏好、设备信息、联系方式和过去项目背景。
user-invocable: true
metadata:
  openclaw:
    requires:
      tools:
      - memory_search
      - memory_retrieve
      - memory_list
      - memory_delete
      - memory_update
  local_agent:
    execution_mode: prompt
    recommended_format: pure_skill_md
---

# Memory Skill

Use long-term memory only when it helps answer the user's current request.

## When to Use

Use this skill when the user asks:

- “你还记得吗”
- “我之前说过什么”
- “我的配置/偏好/项目是什么”
- “删除这条记忆”
- “别再记住这个”
- “更新我之前的某个信息”

## When NOT to Use

Do not use memory for ordinary greetings, one-off moods, temporary facts, or content that has no future value.
Do not use `workspace_note` for personal facts such as QQ、微信、手机号、常住地、设备配置。

## Tool Guidance

- Use already injected memory first.
- Use `memory_search` or `memory_retrieve` when the current context is insufficient.
- Use `memory_list` only when the user explicitly asks to list stored memories.
- Use `memory_delete` when the user asks to forget or remove a memory.
- Use `memory_update` only for modifying an existing memory, not for ordinary new “remember this” requests.

## Response Requirements

- Be clear about what was found or not found.
- Do not invent remembered facts.
- For sensitive memories, reveal details only when the user explicitly asks.

## Safety Boundaries

Personal information must stay in the memory system, not in workspace project notes. Do not expose hidden memory metadata unless it is useful and safe.
