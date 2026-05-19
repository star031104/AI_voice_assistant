import os
from pathlib import Path
from typing import Any, Dict, Optional

import yaml

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def _deep_merge(base: Dict[str, Any], override: Dict[str, Any]) -> Dict[str, Any]:
    for key, value in (override or {}).items():
        if isinstance(value, dict) and isinstance(base.get(key), dict):
            _deep_merge(base[key], value)
        else:
            base[key] = value
    return base


def _load_yaml_file(path: Path) -> Dict[str, Any]:
    with path.open("r", encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def load_config(config_path: Optional[str] = None) -> Dict[str, Any]:
    path = Path(config_path) if config_path else PROJECT_ROOT / "config.yaml"
    if not path.is_absolute():
        path = PROJECT_ROOT / path

    config = _load_yaml_file(path)

    # Optional layered config. Main config stays authoritative; included files fill or override
    # sections such as tts/rag/tools. Paths are relative to project root.
    includes = config.get("include_configs", []) or []
    if isinstance(includes, str):
        includes = [includes]
    merged: Dict[str, Any] = {}
    for include in includes:
        include_path = Path(str(include))
        if not include_path.is_absolute():
            include_path = PROJECT_ROOT / include_path
        if include_path.exists():
            _deep_merge(merged, _load_yaml_file(include_path))
    _deep_merge(merged, config)
    config = merged

    ensure_runtime_dirs(config)
    return config


def resolve_path(path_like: str | Path) -> Path:
    path = Path(path_like)
    if path.is_absolute():
        return path
    return PROJECT_ROOT / path


def ensure_runtime_dirs(config: Dict[str, Any]) -> None:
    data_dir = resolve_path(config.get("paths", {}).get("data_dir", "data"))
    required = [
        data_dir,
        data_dir / "cache" / "pages",
        data_dir / "memory",
        data_dir / "sessions",
        data_dir / "outputs" / "audio",
        data_dir / "cache" / "screen",
        data_dir / "runtime_state",
    ]
    for path in required:
        path.mkdir(parents=True, exist_ok=True)


def get_llm_api_key(llm_config: Dict[str, Any]) -> str:
    inline_key = str(llm_config.get("api_key", "") or "").strip()
    if inline_key:
        return inline_key

    env_name = str(llm_config.get("api_key_env", "SILICONFLOW_API_KEY") or "SILICONFLOW_API_KEY")
    env_key = os.getenv(env_name, "").strip()
    if env_key:
        return env_key

    raise RuntimeError(
        f"缺少 LLM API Key。请设置环境变量 {env_name}，或在 config.yaml 的 llm.api_key 中填写。"
    )


def get_data_dir(config: Dict[str, Any]) -> Path:
    return resolve_path(config.get("paths", {}).get("data_dir", "data"))
