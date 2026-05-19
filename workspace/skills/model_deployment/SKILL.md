---
name: model_deployment
version: 1.2.0
description: 根据本机 CPU/GPU/显存/内存/Windows/WSL/CUDA 信息，给出本地大模型、GGUF、量化和 llama.cpp 参数建议。
user-invocable: true
metadata:
  openclaw:
    requires:
      tools:
      - system_info
  local_agent:
    supports_workflow: true
    workflow_file: workflow.yaml
    execution_mode: hybrid
    recommended_format: skill_md_plus_workflow_yaml
---

# Model Deployment Skill

Recommend local model deployment settings based on actual hardware.

## When to Use

Use this skill when the user asks:

- 我的电脑能跑什么大模型
- 本地模型怎么部署
- llama.cpp 参数怎么调
- 显存够不够
- Q4/Q5/IQ 量化怎么选
- 27B、32B、MoE 或 A3B 模型是否适合

## When NOT to Use

Do not use this skill for cloud-only API usage unless the user compares it with local deployment.

## Tool Guidance

This Skill has an external `workflow.yaml` that first calls `system_info`. Use that result as the basis for recommendations.
If the user asks about a newly released model, call `search` after hardware analysis.

## Response Requirements

- Give a recommended model size and quantization.
- Give practical llama.cpp settings such as `-ngl`, `-c`, and `-t` when relevant.
- Explain speed versus quality trade-offs.
- Give fallback settings if the preferred option is too slow.
- Be conservative; do not promise “不卡”.

## Safety Boundaries

Do not recommend unsafe downloads. Avoid shell commands unless the user explicitly requests them.
