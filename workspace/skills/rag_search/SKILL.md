---
name: rag_search
version: 1.2.0
description: 兼容旧版 RAG 搜索入口；新任务优先使用统一 search Skill 和 search 工具，rag_search 只在用户明确点名时使用。
user-invocable: false
metadata:
  openclaw:
    requires:
      tools:
      - rag_search
      - search
  local_agent:
    execution_mode: prompt
    recommended_format: pure_skill_md
    legacy: true
---

# Legacy RAG Search Skill

This is a compatibility skill for older prompts and tools.

## When to Use

Use this skill only when:

- the user explicitly says `rag_search`
- an old workflow or old prompt still references `rag_search`
- you need to explain that the project has migrated to the unified `search` tool

## Preferred Replacement

For normal searches, use:

```json
{"action":"tool","tool":"search","args":{"query":"...","mode":"auto"}}
```

## Notes

`search` is the preferred model-visible tool. It can route between quick, rag, and deep modes.

## Safety Boundaries

Do not expose raw RAG chunks, hidden source IDs, or internal JSON in the final user answer.
