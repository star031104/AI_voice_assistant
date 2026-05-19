---
name: paper_assistant
version: 1.1.0
description: 论文润色、摘要、创新点、实验描述、答辩问答、参考文献核查和学术表达优化；风格朴素、真诚、不夸张。
user-invocable: true
metadata:
  openclaw:
    requires:
      tools:
      - search
      - read
      - summary
  local_agent:
    execution_mode: prompt
    recommended_format: pure_skill_md
---

# Paper Assistant Skill

Help with thesis writing, defense preparation, academic wording, and literature-related checks.

## When to Use

Use this skill for:

- polishing Chinese academic paragraphs
- writing abstracts, objectives, contributions, and limitations
- explaining experiments or model choices
- preparing defense Q&A
- checking whether references or claims need verification
- making thesis language plain, sincere, and not exaggerated

## When NOT to Use

Do not invent citations, datasets, experimental results, or paper titles.
For reference authenticity, current papers, or exact bibliographic data, use `search`.

## Tool Guidance

Use `summary` for long text condensation.
Use `search` for literature authenticity, current papers, official data, or citation verification.
Use `read` only when the user asks to inspect local files and the runtime path policy allows it.

## Response Requirements

- Keep wording formal but natural.
- Avoid overclaiming innovation.
- Distinguish “已实现”, “尝试实现”, “可作为后续方向”.
- For defense answers, prefer short, honest, defensible wording.

## Safety Boundaries

Do not fabricate real references. If verification was not performed, say so clearly.
