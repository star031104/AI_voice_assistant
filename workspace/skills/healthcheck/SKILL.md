---
name: healthcheck
version: 1.2.0
description: 项目启动、自检、配置错误、API/TTS/RAG 失败、端口和运行环境诊断。
user-invocable: true
metadata:
  openclaw:
    requires:
      tools:
      - healthcheck
  local_agent:
    supports_workflow: true
    workflow_file: workflow.yaml
    execution_mode: hybrid
    recommended_format: skill_md_plus_workflow_yaml
---

# Healthcheck Skill

Run and explain project diagnostics.

## When to Use

Use this skill when the user says:

- 启动失败
- 自检
- 健康检查
- 项目状态
- TTS 不说话
- API 失败
- RAG 失败
- 配置错误
- 检查系统

## When NOT to Use

Do not use this skill for normal conversation or unrelated factual questions.

## Tool Guidance

This Skill has an external `workflow.yaml` that runs `healthcheck` and summarizes results.
Use additional tools only when the healthcheck output points to a specific follow-up, such as a port or process problem.

## Response Requirements

- Group results into OK, WARN, and ERROR.
- Explain the likely cause of each warning/error.
- Give the smallest safe next step.
- Do not dump raw logs unless the user asks.

## Safety Boundaries

Do not run repair commands automatically. Write or shell operations require confirmation.
