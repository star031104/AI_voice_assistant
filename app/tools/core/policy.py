from __future__ import annotations

"""Centralised tool policy resolution.

DriFox-style agent systems keep tool definitions, permission policy and runtime
budgets separated.  Older versions of this project mixed defaults from the Tool
object with YAML policy too early, so global runtime overrides could never win
and users were forced to edit Python files such as app/tools/search/__init__.py.

This resolver makes precedence explicit and reusable for every tool:
1. tools.<tool_name> in YAML
2. tools.<group_name> defaults in YAML, when present as a policy object
3. tools.defaults in YAML
4. tool_runtime in YAML
5. Tool dataclass defaults

It also accepts a few practical aliases (timeout/request_timeout/max_timeout),
so small config naming mistakes do not silently fall back to hard-coded values.
"""

from dataclasses import dataclass, asdict
from typing import Any, Dict, Mapping


_META_KEYS = {"allow", "deny", "groups", "aliases", "model_visible", "hidden_callable", "exposed"}


@dataclass
class ToolPolicy:
    enabled: bool
    requires_confirmation: bool
    risk_level: str
    write: bool
    allow_after_confirmation: bool
    timeout_seconds: int
    max_retries: int
    result_max_chars: int
    policy_sources: Dict[str, str]

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def _is_mapping(value: Any) -> bool:
    return isinstance(value, Mapping)


def _lookup(policy: Mapping[str, Any], names: list[str]) -> tuple[bool, Any, str]:
    for name in names:
        if name in policy and policy.get(name) not in [None, ""]:
            return True, policy.get(name), name
    return False, None, ""


def _as_bool(value: Any, default: bool) -> bool:
    if value in [None, ""]:
        return default
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() in {"1", "true", "yes", "y", "on", "是", "对", "启用"}
    return bool(value)


def _as_int(value: Any, default: int, *, minimum: int = 0) -> int:
    try:
        out = int(float(value))
        return max(minimum, out)
    except Exception:
        return int(default)


def _merged_layers(tool: Any, config: Dict[str, Any]) -> list[tuple[str, Mapping[str, Any]]]:
    tools_cfg = config.get("tools", {}) if isinstance(config, dict) else {}
    tools_cfg = tools_cfg if isinstance(tools_cfg, dict) else {}
    runtime_cfg = config.get("tool_runtime", {}) if isinstance(config, dict) else {}
    runtime_cfg = runtime_cfg if isinstance(runtime_cfg, dict) else {}

    group = str(getattr(tool, "group", "general") or "general")
    name = str(getattr(tool, "name", "") or "")
    layers: list[tuple[str, Mapping[str, Any]]] = []

    group_policy = tools_cfg.get(group)
    if _is_mapping(group_policy) and group not in _META_KEYS:
        layers.append((f"tools.{group}", group_policy))

    defaults_policy = tools_cfg.get("defaults")
    if _is_mapping(defaults_policy):
        layers.append(("tools.defaults", defaults_policy))

    if runtime_cfg:
        layers.append(("tool_runtime", runtime_cfg))

    tool_policy = tools_cfg.get(name)
    if _is_mapping(tool_policy):
        # Most specific layer must be checked first, so insert at front.
        layers.insert(0, (f"tools.{name}", tool_policy))
    return layers


def _first(layers: list[tuple[str, Mapping[str, Any]]], names: list[str], default: Any) -> tuple[Any, str]:
    for source, layer in layers:
        exists, value, key = _lookup(layer, names)
        if exists:
            return value, f"{source}.{key}"
    return default, "tool_default"


def resolve_tool_policy(tool: Any, context: Dict[str, Any] | None) -> ToolPolicy:
    context = context if isinstance(context, dict) else {}
    config = context.get("config", {}) if isinstance(context, dict) else {}
    config = config if isinstance(config, dict) else {}
    layers = _merged_layers(tool, config)

    enabled_raw, enabled_src = _first(layers, ["enabled"], getattr(tool, "default_enabled", True))
    confirm_raw, confirm_src = _first(layers, ["requires_confirmation", "confirm", "ask"], getattr(tool, "requires_confirmation", False))
    risk_raw, risk_src = _first(layers, ["risk_level", "risk"], getattr(tool, "risk_level", "low"))
    write_raw, write_src = _first(layers, ["write", "is_write"], getattr(tool, "write", False))
    allow_raw, allow_src = _first(layers, ["allow_after_confirmation"], True)
    timeout_raw, timeout_src = _first(
        layers,
        ["timeout_seconds", "timeout", "request_timeout", "max_runtime_seconds", "max_seconds"],
        getattr(tool, "timeout_seconds", 60) or 60,
    )
    retries_raw, retries_src = _first(layers, ["max_retries", "retries"], getattr(tool, "max_retries", 0) or 0)
    chars_raw, chars_src = _first(layers, ["result_max_chars", "max_result_chars", "max_chars"], getattr(tool, "result_max_chars", 8000) or 8000)

    risk = str(risk_raw or "low").strip().lower()
    if risk not in {"low", "medium", "high"}:
        risk = "low"

    return ToolPolicy(
        enabled=_as_bool(enabled_raw, bool(getattr(tool, "default_enabled", True))),
        requires_confirmation=_as_bool(confirm_raw, bool(getattr(tool, "requires_confirmation", False))),
        risk_level=risk,
        write=_as_bool(write_raw, bool(getattr(tool, "write", False))),
        allow_after_confirmation=_as_bool(allow_raw, True),
        timeout_seconds=_as_int(timeout_raw, int(getattr(tool, "timeout_seconds", 60) or 60), minimum=1),
        max_retries=_as_int(retries_raw, int(getattr(tool, "max_retries", 0) or 0), minimum=0),
        result_max_chars=_as_int(chars_raw, int(getattr(tool, "result_max_chars", 8000) or 8000), minimum=100),
        policy_sources={
            "enabled": enabled_src,
            "requires_confirmation": confirm_src,
            "risk_level": risk_src,
            "write": write_src,
            "allow_after_confirmation": allow_src,
            "timeout_seconds": timeout_src,
            "max_retries": retries_src,
            "result_max_chars": chars_src,
        },
    )
