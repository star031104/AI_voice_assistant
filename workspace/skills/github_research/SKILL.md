---
name: github_research
version: 1.1.0
description: 调研 GitHub 仓库、源码结构、Tool/Skill/Runtime 架构、README、docs 和可借鉴设计。
user-invocable: true
metadata:
  openclaw:
    requires:
      tools:
      - search
  local_agent:
    supports_workflow: true
    workflow_file: workflow.yaml
    execution_mode: hybrid
    recommended_format: skill_md_plus_workflow_yaml
---

# GitHub Research Skill

Research GitHub repositories and source-code architecture.

## When to Use

Use this skill when the user asks to analyze:

- a GitHub repository
- project source structure
- runtime, Tool, Skill, plugin, or workflow architecture
- README, docs, examples, and implementation details
- what can be borrowed for the current project

## When NOT to Use

Do not use this skill for generic code refactoring of local files unless the user is comparing with an external repository.
Do not summarize a project from memory if current repository information is needed.

## Tool Guidance

This Skill has an external `workflow.yaml` for deterministic research. The workflow performs deep searches for repository docs and architecture terms, then cross-checks Tool/Skill/Runtime concepts.

If the workflow result is insufficient, call `search` again with more specific terms such as repository name, file name, class name, or documentation page.

## Response Requirements

Final answers should include:

- project positioning
- important directories and modules
- execution or registration chain
- Tool and Skill relationship
- permission and safety design
- ideas worth borrowing
- unknown or unverified parts

Avoid generic statements such as “modular” without evidence.
