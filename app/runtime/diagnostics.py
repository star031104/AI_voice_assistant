
from __future__ import annotations

import os
import socket
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List
from urllib.parse import urlparse

import requests

from app.config import get_data_dir, get_llm_api_key, resolve_path
from app.config_schema import validate_config
from app.clients.llm import build_chat_url


@dataclass
class DiagnosticItem:
    level: str   # OK | WARN | ERROR
    name: str
    message: str
    elapsed_ms: float = 0.0

    def format(self) -> str:
        suffix = f" ({self.elapsed_ms:.0f}ms)" if self.elapsed_ms else ""
        return f"[{self.level}] {self.name}: {self.message}{suffix}"


@dataclass
class DiagnosticReport:
    items: List[DiagnosticItem] = field(default_factory=list)

    @property
    def has_errors(self) -> bool:
        return any(x.level == 'ERROR' for x in self.items)

    def add(self, level: str, name: str, message: str, elapsed_ms: float = 0.0) -> None:
        self.items.append(DiagnosticItem(level, name, message, elapsed_ms))

    def print(self) -> None:
        print('【启动自检】')
        for item in self.items:
            print(item.format())


def _elapsed(start: float) -> float:
    return (time.perf_counter() - start) * 1000


def _port_open(url: str, timeout: float = 2.0) -> bool:
    parsed = urlparse(url)
    host = parsed.hostname or '127.0.0.1'
    port = parsed.port or (443 if parsed.scheme == 'https' else 80)
    with socket.create_connection((host, port), timeout=timeout):
        return True


def _check_required_paths(config: Dict[str, Any], report: DiagnosticReport) -> None:
    validation = validate_config(config)
    for err in validation.errors:
        report.add('ERROR', 'config.yaml', err)
    for warn in validation.warnings:
        report.add('WARN', 'config.yaml', warn)
    if validation.ok:
        report.add('OK', 'config.yaml', '基础字段完整')


def _check_data_dir(config: Dict[str, Any], report: DiagnosticReport) -> None:
    start = time.perf_counter()
    try:
        data_dir = get_data_dir(config)
        data_dir.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile('w', delete=True, dir=str(data_dir), encoding='utf-8') as f:
            f.write('ok')
        report.add('OK', 'data_dir', f'可写：{data_dir}', _elapsed(start))
    except Exception as exc:
        report.add('ERROR', 'data_dir', f'不可写：{exc}', _elapsed(start))


def _check_tts_config(config: Dict[str, Any], report: DiagnosticReport) -> None:
    tts = config.get('tts', {}) or {}
    start = time.perf_counter()
    ref = tts.get('ref_audio_path', 'assets/voices/1.wav')
    ref_path = resolve_path(ref)
    if ref_path.exists():
        report.add('OK', 'tts.ref_audio_path', f'参考音频存在：{ref_path}', _elapsed(start))
    else:
        report.add('ERROR', 'tts.ref_audio_path', f'TTS 参考音频不存在：{ref_path}', _elapsed(start))

    if not str(tts.get('prompt_text', '')).strip():
        report.add('WARN', 'tts.prompt_text', '为空，音色稳定性可能变差')
    else:
        report.add('OK', 'tts.prompt_text', '已配置')

    text_lang = str(tts.get('text_lang', '')).lower()
    prompt_lang = str(tts.get('prompt_lang', '')).lower()
    common_langs = {'zh', 'en', 'ja', 'ko', 'yue', 'auto', 'all_zh', 'all_ja', 'all_yue', 'all_ko'}
    if text_lang and text_lang not in common_langs:
        report.add('WARN', 'tts.text_lang', f'语言 {text_lang} 可能不被当前 GPT-SoVITS 配置支持')
    if prompt_lang and prompt_lang not in common_langs:
        report.add('WARN', 'tts.prompt_lang', f'语言 {prompt_lang} 可能不被当前 GPT-SoVITS 配置支持')

    try:
        speed = float(tts.get('speed_factor', 1.0))
        if 0.5 <= speed <= 2.0:
            report.add('OK', 'tts.speed_factor', f'{speed}')
        else:
            report.add('WARN', 'tts.speed_factor', f'{speed} 超出建议范围 0.5-2.0')
    except Exception:
        report.add('ERROR', 'tts.speed_factor', '应为数字')


def _check_tts_service(config: Dict[str, Any], report: DiagnosticReport) -> None:
    tts = config.get('tts', {}) or {}
    url = tts.get('url', 'http://127.0.0.1:9880/tts')
    timeout = float(tts.get('health_timeout', 2.0))
    start = time.perf_counter()
    try:
        # GPT-SoVITS api_v2 的 /tts 是合成接口，不是 health endpoint。
        # 这里只检测 host:port，避免 GET /tts 触发 text_lang.lower() 的空值异常。
        _port_open(url, timeout=timeout)
        report.add('OK', 'GPT-SoVITS', f'端口可连接：{url}', _elapsed(start))
    except Exception as exc:
        report.add('WARN', 'GPT-SoVITS', f'端口不可连接，本轮可只输出文本：{exc}', _elapsed(start))


def _check_llm(config: Dict[str, Any], report: DiagnosticReport) -> None:
    llm = config.get('llm', {}) or {}
    start = time.perf_counter()
    try:
        api_key = get_llm_api_key(llm)
        url = build_chat_url(llm.get('base_url', ''))
        payload = {
            'model': llm.get('model'),
            'messages': [{'role': 'user', 'content': 'ping'}],
            'max_tokens': 1,
            'temperature': 0,
        }
        resp = requests.post(url, headers={'Authorization': f'Bearer {api_key}', 'Content-Type': 'application/json'}, json=payload, timeout=int(llm.get('health_timeout', 20)))
        if resp.status_code == 200:
            report.add('OK', 'LLM API', f'可用：{llm.get("model")}', _elapsed(start))
        else:
            report.add('ERROR', 'LLM API', f'{resp.status_code} {resp.text[:200]}', _elapsed(start))
    except Exception as exc:
        report.add('ERROR', 'LLM API', str(exc), _elapsed(start))


def _local_model_path_status(cfg: Dict[str, Any], env_key: str) -> tuple[str, bool]:
    raw = os.getenv(env_key) or cfg.get('model_path') or cfg.get('path') or cfg.get('model') or ''
    text = os.path.expandvars(str(raw or '')).strip()
    if not text:
        return '', False
    path = Path(text)
    candidates = [path]
    if not path.is_absolute() and not (len(text) >= 2 and text[1] == ':'):
        candidates.append(resolve_path(text))
    for candidate in candidates:
        if candidate.exists():
            return str(candidate), True
    return text, False


def _check_embedding(config: Dict[str, Any], report: DiagnosticReport) -> None:
    rag = config.get('rag', {}) or {}
    emb = rag.get('embedding', {}) or {}
    llm = config.get('llm', {}) or {}
    provider = str(emb.get('provider') or 'openai_compatible').lower()
    start = time.perf_counter()
    if provider in {'local', 'local_transformers', 'qwen3', 'qwen3_local'}:
        model_path, exists = _local_model_path_status(emb, 'QWEN3_EMBEDDING_MODEL_PATH')
        if exists:
            report.add('OK', 'Embedding Local', f'本地模型路径存在：{model_path}', _elapsed(start))
        else:
            report.add('WARN', 'Embedding Local', f'未确认模型路径存在：{model_path or "空"}；首次检索会按本地 HF 缓存/路径加载', _elapsed(start))
        return
    try:
        api_key = str(emb.get('api_key') or get_llm_api_key(llm))
        resp = requests.post(emb.get('url', ''), headers={'Authorization': f'Bearer {api_key}', 'Content-Type': 'application/json'}, json={'model': emb.get('model'), 'input': ['ping']}, timeout=int(emb.get('health_timeout', 20)))
        if resp.status_code == 200:
            report.add('OK', 'Embedding API', f'可用：{emb.get("model")} @ {emb.get("url")}', _elapsed(start))
        else:
            report.add('ERROR', 'Embedding API', f'{resp.status_code} {resp.text[:200]}', _elapsed(start))
    except Exception as exc:
        report.add('ERROR', 'Embedding API', str(exc), _elapsed(start))


def _check_rerank(config: Dict[str, Any], report: DiagnosticReport) -> None:
    rag = config.get('rag', {}) or {}
    rr = rag.get('rerank', {}) or {}
    llm = config.get('llm', {}) or {}
    provider = str(rr.get('provider') or 'openai_compatible').lower()
    start = time.perf_counter()
    if provider in {'local', 'local_transformers', 'qwen3', 'qwen3_local'}:
        model_path, exists = _local_model_path_status(rr, 'QWEN3_RERANKER_MODEL_PATH')
        if exists:
            report.add('OK', 'Reranker Local', f'本地模型路径存在：{model_path}', _elapsed(start))
        else:
            report.add('WARN', 'Reranker Local', f'未确认模型路径存在：{model_path or "空"}；首次检索会按本地 HF 缓存/路径加载', _elapsed(start))
        return
    try:
        from app.clients.reranker import rerank
        scores = rerank('ping', ['ping', 'pong'], api_key=str(rr.get('api_key') or get_llm_api_key(llm)), rerank_config=rr)
        if scores:
            report.add('OK', 'Rerank API', f'可用：{rr.get("model")} @ {rr.get("url")}', _elapsed(start))
        else:
            report.add('WARN', 'Rerank API', f'接口连通但未返回分数：{rr.get("model")}', _elapsed(start))
    except Exception as exc:
        report.add('ERROR', 'Rerank API', str(exc), _elapsed(start))


def _check_workspace_tools(config: Dict[str, Any], report: DiagnosticReport) -> None:
    workspace = config.get('workspace', {}) or {}
    enable_write = bool(workspace.get('enable_write', False))
    tools = config.get('tools', {}) or {}
    ws_tool = tools.get('workspace_note', {}) or {}
    if not enable_write:
        report.add('INFO', 'workspace', 'workspace.enable_write 未开启，workspace_note 不会写入')
    elif ws_tool.get('requires_confirmation', True):
        report.add('INFO', 'workspace_note', '写入已开启，且需要用户确认（推荐配置）')
    else:
        report.add('WARN', 'workspace_note', '写入已开启且无需确认，请确认这是你想要的行为')

    meta_keys = {'allow', 'deny', 'groups', 'aliases', 'model_visible', 'hidden_callable', 'exposed'}
    count = 0
    for name, policy in tools.items():
        if name in meta_keys:
            continue
        count += 1
        if not isinstance(policy, dict):
            report.add('WARN', 'tools', f'tools.{name} 不是对象配置')
            continue
        if 'enabled' not in policy:
            report.add('WARN', 'tools', f'tools.{name}.enabled 未配置')
    report.add('OK', 'tools', f'工具权限配置数量：{count}')



def _check_location_config(config: Dict[str, Any], report: DiagnosticReport) -> None:
    env = config.get('environment', {}) or {}
    providers = env.get('location_providers') or ['browser', 'windows', 'ip', 'cache']
    report.add('OK', 'location.providers', '定位优先级：' + ', '.join(str(x) for x in providers))
    if env.get('enable_windows_location', True):
        try:
            import winsdk.windows.devices.geolocation  # type: ignore
            report.add('OK', 'Windows Location', 'winsdk 已安装。若系统位置服务已授权，可使用 Windows 系统定位。')
        except Exception:
            report.add('WARN', 'Windows Location', '未安装 winsdk，CLI 将跳过 Windows 系统定位。需要时执行：pip install winsdk')
    if 'manual' in [str(x).lower() for x in providers]:
        default_loc = env.get('default_location') or env.get('manual_location') or {}
        if isinstance(default_loc, dict) and any(default_loc.get(k) for k in ['city', 'region', 'latitude', 'longitude']):
            report.add('OK', 'manual_location', '已配置手动默认位置')
        else:
            report.add('INFO', 'manual_location', '定位优先级包含 manual，但未配置手动默认位置；将跳过该兜底。')


def run_startup_diagnostics(config: Dict[str, Any], *, network: bool | None = None) -> DiagnosticReport:
    diag_cfg = config.get('diagnostics', {}) or {}
    if network is None:
        network = bool(diag_cfg.get('check_network_apis', True))
    report = DiagnosticReport()
    _check_required_paths(config, report)
    _check_data_dir(config, report)
    _check_tts_config(config, report)
    _check_tts_service(config, report)
    _check_workspace_tools(config, report)
    _check_location_config(config, report)
    if network:
        _check_llm(config, report)
        _check_embedding(config, report)
        _check_rerank(config, report)
    else:
        report.add('WARN', 'network', '已跳过 LLM/Embedding/Rerank 网络自检')
    return report
