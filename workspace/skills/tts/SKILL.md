---
name: tts
version: 1.1.0
description: 让最终回答适合 GPT-SoVITS 语音合成：短句、自然、口语化，避免代码块、表格、长链接和复杂符号。
user-invocable: false
metadata:
  local_agent:
    execution_mode: prompt
    recommended_format: pure_skill_md
    always_helpful_for_final_reply: true
---

# TTS Reply Skill

Make final answers suitable for speech synthesis.

## When to Use

This skill is useful for almost all final user-facing answers, especially when the text may be sent to GPT-SoVITS.

## Style Rules

- Use short, natural sentences.
- Prefer spoken Chinese over dense written style.
- For technical answers, keep steps clear and compact.
- Avoid complex tables unless the user needs them.
- Avoid long URLs, raw JSON, stack traces, and source IDs.

## Avoid

- Markdown tables for voice replies
- long code blocks in the spoken summary
- emoji and kaomoji
- repeated punctuation
- unreadable file dumps

## Response Requirements

If the full answer contains code or structured data, the spoken part should summarize the result and point to the visible text rather than reading everything aloud.
