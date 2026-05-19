from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Tuple


JsonDict = Dict[str, Any]
ToolHandler = Callable[[JsonDict, JsonDict], JsonDict]


@dataclass
class ToolCall:
    """标准化后的工具调用。"""

    name: str
    args: JsonDict = field(default_factory=dict)
    raw: JsonDict = field(default_factory=dict)


@dataclass
class Tool:
    """Agent Runtime 可调用工具定义。

    parameters 采用简化 JSON Schema：
    {
      "type": "object",
      "properties": {"query": {"type": "string"}},
      "required": ["query"]
    }
    """

    name: str
    description: str
    parameters: JsonDict
    handler: ToolHandler
    version: str = "1.0.0"
    safe: bool = True
    risk_level: str = "low"          # low | medium | high
    write: bool = False
    requires_confirmation: bool = False
    default_enabled: bool = True
    timeout_seconds: int = 60
    max_retries: int = 0
    result_max_chars: int = 8000
    group: str = "general"

    @property
    def parameters_schema(self) -> JsonDict:
        """Compatibility alias used by plugin-style tool definitions."""
        return self.parameters

    def to_model_spec(self) -> JsonDict:
        return {
            "name": self.name,
            "description": self.description,
            "version": self.version,
            "parameters": self.parameters,
            "risk_level": self.risk_level,
            "requires_confirmation": self.requires_confirmation,
            "group": self.group,
        }

    def validate_args(self, args: JsonDict | None) -> Tuple[bool, List[str], JsonDict]:
        return validate_json_schema(args or {}, self.parameters)


def _coerce_type(value: Any, expected_type: str) -> Any:
    if expected_type == "string" and not isinstance(value, str):
        return str(value)
    if expected_type == "integer" and not isinstance(value, int):
        try:
            return int(value)
        except Exception:
            return value
    if expected_type == "number" and not isinstance(value, (int, float)):
        try:
            return float(value)
        except Exception:
            return value
    if expected_type == "boolean" and not isinstance(value, bool):
        if isinstance(value, str):
            return value.strip().lower() in {"true", "1", "yes", "y", "是", "对"}
        return bool(value)
    if expected_type == "array" and not isinstance(value, list):
        return [value]
    if expected_type == "object" and not isinstance(value, dict):
        return {}
    return value


def _matches_type(value: Any, expected_type: str) -> bool:
    if expected_type == "string":
        return isinstance(value, str)
    if expected_type == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if expected_type == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if expected_type == "boolean":
        return isinstance(value, bool)
    if expected_type == "array":
        return isinstance(value, list)
    if expected_type == "object":
        return isinstance(value, dict)
    return True


def validate_json_schema(args: JsonDict, schema: JsonDict) -> Tuple[bool, List[str], JsonDict]:
    """轻量 JSON Schema 校验。

    不引入 jsonschema 依赖，只校验 Agent 工具最常用的 type / required / enum。
    返回：是否通过、错误列表、尽量纠正后的参数。
    """

    if schema.get("type") != "object":
        return True, [], args

    properties: JsonDict = schema.get("properties", {}) or {}
    required = schema.get("required", []) or []
    errors: List[str] = []
    cleaned: JsonDict = {}

    for key, value in (args or {}).items():
        if key not in properties:
            # 允许额外字段，但不传给工具，避免模型幻觉参数污染 handler。
            continue
        prop = properties[key] or {}
        expected_type = prop.get("type")
        if expected_type:
            value = _coerce_type(value, expected_type)
            if not _matches_type(value, expected_type):
                errors.append(f"参数 {key} 类型应为 {expected_type}，实际为 {type(value).__name__}")
                continue
        if "enum" in prop and value not in prop.get("enum", []):
            errors.append(f"参数 {key} 只能是 {prop.get('enum')} 中的一个")
            continue
        cleaned[key] = value

    for key in required:
        if key not in cleaned or cleaned.get(key) in [None, ""]:
            errors.append(f"缺少必需参数：{key}")

    return len(errors) == 0, errors, cleaned
