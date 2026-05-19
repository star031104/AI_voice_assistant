---
name: gptsovits
version: 1.2.0
description: GPT-SoVITS 部署、API、端口、参考音频、TTS 配置、语音合成失败和本地服务排障。
user-invocable: true
metadata:
  openclaw:
    requires:
      tools:
      - healthcheck
      - port_checker
      - tts_status
      - search
  local_agent:
    supports_workflow: true
    workflow_file: workflow.yaml
    execution_mode: hybrid
    recommended_format: skill_md_plus_workflow_yaml
---

# GPT-SoVITS Skill

Troubleshoot GPT-SoVITS and local TTS integration.

## When to Use

Use this skill for:

- GPT-SoVITS API startup issues
- `/tts` errors
- reference audio path or language settings
- port `9880` connectivity
- text synthesis succeeds but no playback
- wrong media type, empty audio, or non-audio error body
- pending TTS retry and cache issues

## When NOT to Use

Do not use this skill for unrelated audio editing or voice conversion unless GPT-SoVITS API integration is involved.

## Tool Guidance

The external workflow starts with `healthcheck` to collect runtime status.
Use `port_checker` for specific port checks and `tts_status` for TTS cache/service state when needed.
Do not use GET `/tts` as a health check; GPT-SoVITS api_v2 can return confusing errors for incorrect methods.

## Response Requirements

- Separate service startup, config, request body, reference audio, and playback problems.
- Give exact files or config keys to inspect when possible.
- Do not claim the service is working unless the health result supports it.

## Safety Boundaries

Do not run server commands or edit config without explicit confirmation.
