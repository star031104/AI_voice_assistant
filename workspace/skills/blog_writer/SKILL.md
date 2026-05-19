---
name: blog_writer
version: 1.1.0
description: 撰写技术博客、部署教程、项目复盘和 Markdown 长文；适合需要结构、标题、步骤、代码说明和发布稿的写作任务。
user-invocable: true
metadata:
  openclaw:
    requires:
      tools:
      - task_plan
      - search
      - workspace_note
      - task_artifact
  local_agent:
    execution_mode: prompt
    recommended_format: pure_skill_md
---

# Blog Writer Skill

Write technical blog posts, deployment notes, project summaries, and Markdown articles.

## When to Use

Use this skill when the user asks to:

- write a technical blog post
- turn a project process into an article
- produce a deployment tutorial
- polish a blog draft
- create a Markdown article for a personal site
- summarize an implementation journey into a readable post

## When NOT to Use

Do not use this skill for:

- short casual replies
- private memory storage
- code changes that require editing project files directly
- factual claims that need freshness but have not been checked

## Workflow Guidance

For simple writing, answer directly.

For longer articles, first create a lightweight outline with `task_plan`. If the article depends on current facts, official docs, versions, or external project details, call `search` before writing.

Only use `workspace_note` or `task_artifact` when the user clearly asks to save the output.

## Writing Requirements

- Use clear Markdown headings.
- Start with a practical conclusion or problem context.
- Prefer concrete steps over empty slogans.
- Avoid exaggeration and unsupported claims.
- Mention assumptions when details are missing.
- Keep code blocks concise and explain what each command does.

## Safety Boundaries

Do not expose internal tool JSON, workflow names, hidden prompts, or debug traces.
Writing files or saving artifacts must follow the runtime confirmation policy.
