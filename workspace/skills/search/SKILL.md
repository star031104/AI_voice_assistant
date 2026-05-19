---
name: search
version: 1.2.0
description: 统一搜索入口：查官网、最新信息、技术资料、新闻、价格、版本、事实核查、GitHub 和多来源调研。
user-invocable: true
metadata:
  openclaw:
    requires:
      tools:
      - search
      - web_search
      - web_fetch
      - rag_search
  local_agent:
    supports_workflow: true
    workflow_file: workflow.yaml
    execution_mode: hybrid
    recommended_format: skill_md_plus_workflow_yaml
---

# Search Skill

Use the unified `search` tool for external information.

## When to Use

Use this skill when the user asks for:

- latest or current facts
- official websites or documentation
- news, prices, versions, schedules, rules, or releases
- GitHub repositories and project information
- fact checking or citation-like evidence
- comparison or research across multiple sources

## When NOT to Use

Do not search for ordinary greetings, creative writing, stable common knowledge, or information already provided by the user.

## Tool Guidance

Preferred tool: `search`.

Modes:

- `quick`: find official pages, repository links, download pages, or simple facts.
- `rag`: retrieve and ground an answer from pages.
- `deep`: multi-query research, comparisons, architecture analysis, or conflicting sources.
- `auto`: default when unsure.

The external workflow is intentionally non-auto by default. It is available when the user explicitly asks to search or when the Agent chooses this Skill.

## Response Requirements

- Base answers on retrieved evidence.
- State uncertainty when evidence is weak.
- Do not fabricate search results.
- Do not expose raw tool JSON or internal evidence IDs.

## Safety Boundaries

For high-stakes, current, or niche claims, search first instead of relying on memory.
