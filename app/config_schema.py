
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List


@dataclass
class ConfigValidationResult:
    ok: bool
    errors: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)

    @property
    def has_errors(self) -> bool:
        return bool(self.errors)

    def to_lines(self) -> List[str]:
        lines: List[str] = []
        for item in self.errors:
            lines.append(f"[ERROR] {item}")
        for item in self.warnings:
            lines.append(f"[WARN] {item}")
        if not lines:
            lines.append("[OK] config.yaml 基础字段完整")
        return lines


def _get(config: Dict[str, Any], path: str, default: Any = None) -> Any:
    cur: Any = config
    for part in path.split('.'):
        if not isinstance(cur, dict) or part not in cur:
            return default
        cur = cur[part]
    return cur


def _require(config: Dict[str, Any], path: str, errors: List[str]) -> None:
    value = _get(config, path)
    if value in [None, "", []]:
        errors.append(f"配置错误：缺少 {path}，请检查 config.yaml")


def _warn_if_missing(config: Dict[str, Any], path: str, warnings: List[str]) -> None:
    value = _get(config, path)
    if value in [None, "", []]:
        warnings.append(f"建议补充配置：{path}")


def validate_config(config: Dict[str, Any]) -> ConfigValidationResult:
    errors: List[str] = []
    warnings: List[str] = []

    required_paths = [
        'llm.base_url',
        'llm.model',
        'tts.url',
        'tts.ref_audio_path',
        'tts.text_lang',
        'tts.prompt_lang',
        'rag.embedding.model',
        'rag.rerank.model',
        'runtime.debug',
    ]
    for path in required_paths:
        _require(config, path, errors)


    emb_provider = str(_get(config, 'rag.embedding.provider', 'openai_compatible') or 'openai_compatible').lower()
    rr_provider = str(_get(config, 'rag.rerank.provider', 'openai_compatible') or 'openai_compatible').lower()
    if emb_provider in {'local', 'local_transformers', 'qwen3', 'qwen3_local'}:
        _warn_if_missing(config, 'rag.embedding.model_path', warnings)
    else:
        _require(config, 'rag.embedding.url', errors)
    if rr_provider in {'local', 'local_transformers', 'qwen3', 'qwen3_local'}:
        _warn_if_missing(config, 'rag.rerank.model_path', warnings)
    else:
        _require(config, 'rag.rerank.url', errors)

    if _get(config, 'rag.reranker') is not None and _get(config, 'rag.rerank') is None:
        errors.append('配置错误：发现 rag.reranker，但代码使用 rag.rerank，请改名为 rag.rerank')

    llm = config.get('llm', {}) or {}
    if not llm.get('api_key') and not llm.get('api_key_env'):
        warnings.append('建议设置 llm.api_key_env，避免把 API Key 写进 config.yaml')

    media_type = str(_get(config, 'tts.media_type', 'wav'))
    if media_type not in {'wav', 'raw', 'ogg', 'aac'}:
        errors.append(f'配置错误：tts.media_type={media_type} 不受 GPT-SoVITS api_v2 支持，应为 wav/raw/ogg/aac')

    speed = _get(config, 'tts.speed_factor', 1.0)
    try:
        speed_f = float(speed)
        if not (0.5 <= speed_f <= 2.0):
            warnings.append('tts.speed_factor 建议保持在 0.5 到 2.0 之间')
    except Exception:
        errors.append('配置错误：tts.speed_factor 应为数字')

    streaming = _get(config, 'tts.streaming_mode', False)
    if not isinstance(streaming, (bool, int)):
        errors.append('配置错误：tts.streaming_mode 应为 bool 或 0/1/2/3')
    elif isinstance(streaming, int) and streaming not in {0, 1, 2, 3}:
        errors.append('配置错误：tts.streaming_mode 只能是 false/true 或 0/1/2/3')

    tools = config.get('tools', {}) or {}
    meta_keys = {'allow', 'deny', 'groups', 'aliases', 'model_visible', 'hidden_callable', 'exposed', 'defaults'}
    for name, policy in tools.items():
        if name in meta_keys:
            if name in {'allow', 'deny'} and not isinstance(policy, list):
                errors.append(f'配置错误：tools.{name} 应为列表')
            continue
        if not isinstance(policy, dict):
            errors.append(f'配置错误：tools.{name} 应为对象')
            continue
        if 'enabled' not in policy:
            warnings.append(f'建议补充 tools.{name}.enabled')
        risk = policy.get('risk_level', 'low')
        if risk not in {'low', 'medium', 'high'}:
            errors.append(f'配置错误：tools.{name}.risk_level 只能是 low/medium/high')
        for int_key in ['timeout_seconds', 'timeout', 'max_retries', 'result_max_chars']:
            if int_key in policy and policy.get(int_key) not in [None, '']:
                try:
                    int(float(policy.get(int_key)))
                except Exception:
                    errors.append(f'配置错误：tools.{name}.{int_key} 应为数字')


    workflow_cfg = ((config.get('skills', {}) or {}).get('workflow_engine', {}) or {})
    if workflow_cfg:
        if not isinstance(workflow_cfg.get('enabled', True), bool):
            errors.append('配置错误：skills.workflow_engine.enabled 应为 true/false')
        try:
            int(workflow_cfg.get('max_selected', 1))
        except Exception:
            errors.append('配置错误：skills.workflow_engine.max_selected 应为整数')

    _warn_if_missing(config, 'paths.data_dir', warnings)
    _warn_if_missing(config, 'workspace.dir', warnings)
    _warn_if_missing(config, 'pending_actions.dir', warnings)

    return ConfigValidationResult(ok=not errors, errors=errors, warnings=warnings)
