---
name: openclaw
version: 1.1.0
description: OpenClaw 安装、Gateway、token、端口 18789、WSL/Windows 本地模型连接、Skills/Tools 机制和 QQ 控制台接入。
user-invocable: true
metadata:
  openclaw:
    requires:
      tools:
      - search
      - process
      - port_checker
  local_agent:
    execution_mode: prompt
    recommended_format: pure_skill_md
---

# OpenClaw Skill

Assist with OpenClaw deployment, gateway connectivity, and local model integration.

## When to Use

Use this skill for:

- OpenClaw installation and startup
- Gateway token or unauthorized errors
- port `18789` conflicts
- WSL and Windows local model connection
- QQ or Control UI integration
- OpenClaw Skill and Tool architecture
- connecting local llama.cpp or other OpenAI-compatible servers

## When NOT to Use

Do not use this skill for unrelated local LLM tuning unless OpenClaw integration is part of the task.

## Tool Guidance

Use `search` when the user asks about current OpenClaw documentation or GitHub project details.
Use `port_checker` or `process` only when the user is troubleshooting a local running process.
Use `exec` only after explicit confirmation if a shell command is required.

## Response Requirements

- Separate Windows, WSL, and browser-side steps.
- Explain token, gateway, model endpoint, and UI settings as distinct parts.
- For port conflicts, identify the listener before suggesting kill/stop commands.
- Prefer reversible commands and avoid destructive operations.

## Safety Boundaries

Do not expose tokens. Do not run install, kill, or service commands without explicit user confirmation.
