---
name: local_llm
version: 1.1.0
description: 本地大模型、llama.cpp、GGUF、量化、上下文长度、GPU/CPU 推理参数和 Windows/WSL 部署建议。
user-invocable: true
metadata:
  openclaw:
    requires:
      tools:
      - system_info
      - search
  local_agent:
    execution_mode: prompt
    recommended_format: pure_skill_md
---

# Local LLM Skill

Help the user deploy and tune local large language models.

## When to Use

Use this skill for questions about:

- llama.cpp, llama-cli, llama-server
- GGUF model selection
- Q4/Q5/IQ quantization trade-offs
- `-ngl`, `-c`, `-t`, batch and context settings
- Windows plus WSL local model wiring
- VRAM/RAM limits and speed expectations
- local API endpoints for agents such as OpenClaw

## When NOT to Use

Do not use this skill for generic cloud API questions unless the user connects them to local deployment.
Do not recommend turning on thinking/reasoning mode by default; use the user's normal non-thinking preference unless they explicitly request otherwise.

## Tool Guidance

Use `system_info` when the answer depends on the user's actual hardware.
Use `search` when the question depends on latest model files, llama.cpp flags, release changes, or online project documentation.

## Response Requirements

- Give practical settings first.
- Explain the reason for each parameter.
- State performance uncertainty honestly.
- Provide fallback settings if VRAM is insufficient.
- Distinguish Windows terminal, PowerShell, CMD, and WSL quoting when relevant.

## Safety Boundaries

Do not claim a model will definitely run smoothly. Avoid unsafe shell commands unless the user explicitly asks and runtime confirmation is available.
