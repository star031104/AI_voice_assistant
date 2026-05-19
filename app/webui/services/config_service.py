from __future__ import annotations

from typing import Any, Dict

import yaml

from app.config import PROJECT_ROOT, load_config
from app.config_schema import validate_config
from app.webui.services.core_service import cfg_get, cfg_set, write_config


def config_status() -> str:
    report = validate_config(load_config())
    return "\n".join(report.to_lines())


def config_yaml_text() -> str:
    path = PROJECT_ROOT / "config.yaml"
    return path.read_text(encoding="utf-8") if path.exists() else ""




def _merged_for_validation(main_config: Dict[str, Any]) -> Dict[str, Any]:
    import copy
    from app.config import _deep_merge, _load_yaml_file
    includes = main_config.get("include_configs", []) or []
    if isinstance(includes, str):
        includes = [includes]
    merged: Dict[str, Any] = {}
    for rel in includes:
        path = PROJECT_ROOT / str(rel)
        if path.exists():
            _deep_merge(merged, _load_yaml_file(path))
    _deep_merge(merged, copy.deepcopy(main_config))
    return merged

def save_config_yaml(text: str) -> str:
    try:
        config = yaml.safe_load(text) or {}
        validate = validate_config(_merged_for_validation(config))
        if validate.has_errors:
            return "配置存在 ERROR，未保存：\n" + "\n".join(validate.to_lines())
        (PROJECT_ROOT / "config.yaml").write_text(yaml.safe_dump(config, allow_unicode=True, sort_keys=False), encoding="utf-8")
        return "已保存主 config.yaml。\n" + "\n".join(validate.to_lines())
    except Exception as exc:
        return f"保存失败：{exc}"


def config_form_values():
    config = load_config()
    llm = config.get("llm", {}) or {}
    tts = config.get("tts", {}) or {}
    rag = config.get("rag", {}) or {}
    runtime = config.get("runtime", {}) or {}
    workspace = config.get("workspace", {}) or {}
    env = config.get("environment", {}) or {}
    role = config.get("role", {}) or {}
    return [
        role.get("name", ""),
        llm.get("model", ""),
        ",".join(llm.get("fallback_models", []) or []),
        float(llm.get("temperature", 0.6)),
        int(llm.get("max_tokens", 500)),
        tts.get("ref_audio_path", ""),
        tts.get("prompt_text", ""),
        float(tts.get("speed_factor", 1.0)),
        bool(tts.get("cache_enabled", True)),
        bool(rag.get("enable_search", True)),
        bool(runtime.get("enable_memory", True)),
        bool(runtime.get("enable_tts", True)),
        bool(workspace.get("enable_write", False)),
        int(env.get("location_ttl_minutes", 30)),
        ",".join(env.get("weather_providers", []) or []),
    ]


def save_config_form(role_name, model, fallback, temp, tokens, ref, prompt, speed, cache_enabled, rag_enabled, memory_enabled, tts_enabled, workspace_write, location_ttl, weather_providers):
    config = load_config()
    cfg_set(config, "role.name", role_name)
    cfg_set(config, "llm.model", model)
    cfg_set(config, "llm.fallback_models", [x.strip() for x in str(fallback or "").split(",") if x.strip()])
    cfg_set(config, "llm.temperature", float(temp))
    cfg_set(config, "llm.max_tokens", int(tokens))
    cfg_set(config, "tts.ref_audio_path", ref)
    cfg_set(config, "tts.prompt_text", prompt)
    cfg_set(config, "tts.speed_factor", float(speed))
    cfg_set(config, "tts.cache_enabled", bool(cache_enabled))
    cfg_set(config, "rag.enable_search", bool(rag_enabled))
    cfg_set(config, "runtime.enable_memory", bool(memory_enabled))
    cfg_set(config, "runtime.enable_tts", bool(tts_enabled))
    cfg_set(config, "workspace.enable_write", bool(workspace_write))
    cfg_set(config, "environment.location_ttl_minutes", int(location_ttl))
    cfg_set(config, "environment.weather_providers", [x.strip() for x in str(weather_providers or "").split(",") if x.strip()])
    report = validate_config(config)
    if report.has_errors:
        return "配置存在 ERROR，未保存：\n" + "\n".join(report.to_lines()), config_yaml_text(), "\n".join(report.to_lines())
    write_config(config)
    return "已保存表单配置。", config_yaml_text(), "\n".join(report.to_lines())
