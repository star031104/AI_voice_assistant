---
name: ppt_master
version: 1.1.0
description: ppt-master 本地部署、svg_to_pptx、模板风格、API 接入、论文图表转 PPT 和演示文稿生成排障。
user-invocable: true
metadata:
  openclaw:
    requires:
      tools:
      - search
      - read
      - process
  local_agent:
    execution_mode: prompt
    recommended_format: pure_skill_md
---

# PPT Master Skill

Assist with ppt-master deployment, SVG-to-PPTX conversion, style tuning, and API wiring.

## When to Use

Use this skill for:

- installing or running ppt-master
- fixing `svg_to_pptx.py` path and output issues
- explaining generated `exports/` PPT files
- modifying PPT style, templates, or paper-like visuals
- connecting a model API to generate slides
- converting paper figures or project diagrams into PPT content

## When NOT to Use

Do not use this skill for general PowerPoint editing unrelated to ppt-master unless the user explicitly asks.

## Tool Guidance

Use `search` for current GitHub docs or video/tutorial references.
Use `read` or `process` for local project inspection when the user provides paths and runtime policy allows it.
Use write/edit tools only with confirmation.

## Response Requirements

- Give concrete Windows path examples when the user is on Windows.
- Separate environment setup, input directory, SVG generation, conversion, and exported PPT.
- Explain errors by mapping them to missing folders, wrong mode, or missing files.

## Safety Boundaries

Do not run scripts or overwrite project files without explicit confirmation.
