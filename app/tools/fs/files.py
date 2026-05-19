from __future__ import annotations

import difflib
from pathlib import Path
from typing import Any, Dict

from app.config import PROJECT_ROOT, resolve_path
from app.tools.core.schema import Tool


def _allowed_roots(config: Dict[str, Any]) -> list[Path]:
    fs_cfg = (config.get("tools_fs") or {})
    roots = fs_cfg.get("allowed_roots") or ["workspace", "data/tasks", "data/exports/tasks"]
    result = []
    for item in roots:
        p = resolve_path(item)
        p.mkdir(parents=True, exist_ok=True)
        result.append(p.resolve())
    return result


def _is_relative_to(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
        return True
    except ValueError:
        return False


def _safe_path(config: Dict[str, Any], path: str) -> Path:
    p = resolve_path(path).resolve()
    roots = _allowed_roots(config)
    if not any(_is_relative_to(p, root) for root in roots):
        raise PermissionError(f"路径不在允许的工作区范围内：{p}")
    return p


def read_handler(args: Dict[str, Any], context: Dict[str, Any]) -> Dict[str, Any]:
    path = _safe_path(context["config"], str(args.get("path") or ""))
    max_chars = int(args.get("max_chars") or 8000)
    if not path.exists() or not path.is_file():
        return {"ok": False, "tool": "read", "error": f"文件不存在：{path}"}
    text = path.read_text(encoding="utf-8", errors="ignore")
    return {"ok": True, "tool": "read", "path": str(path), "content": text[:max_chars], "truncated": len(text)>max_chars, "summary": f"已读取 {path.name}"}


def write_handler(args: Dict[str, Any], context: Dict[str, Any]) -> Dict[str, Any]:
    path = _safe_path(context["config"], str(args.get("path") or ""))
    content = str(args.get("content") or "")
    append = bool(args.get("append", False))
    path.parent.mkdir(parents=True, exist_ok=True)
    mode = "a" if append else "w"
    with path.open(mode, encoding="utf-8") as f:
        f.write(content)
    return {"ok": True, "tool": "write", "path": str(path), "bytes": len(content.encode("utf-8")), "summary": f"已写入 {path.name}"}


def edit_handler(args: Dict[str, Any], context: Dict[str, Any]) -> Dict[str, Any]:
    path = _safe_path(context["config"], str(args.get("path") or ""))
    old = str(args.get("old_text") or "")
    new = str(args.get("new_text") or "")
    if not path.exists():
        return {"ok": False, "tool": "edit", "error": f"文件不存在：{path}"}
    text = path.read_text(encoding="utf-8", errors="ignore")
    if old not in text:
        return {"ok": False, "tool": "edit", "error": "old_text 未在文件中找到"}
    updated = text.replace(old, new, 1)
    path.write_text(updated, encoding="utf-8")
    return {"ok": True, "tool": "edit", "path": str(path), "summary": f"已编辑 {path.name}"}


def apply_patch_handler(args: Dict[str, Any], context: Dict[str, Any]) -> Dict[str, Any]:
    # 简化 patch：支持 path + old_text/new_text；避免实现不安全的通用 patch 解析器。
    return edit_handler(args, context)


READ_TOOL = Tool("read", "读取允许工作区内的文本文件。默认只允许 workspace/ 和 data/tasks/ 等安全目录。", {"type":"object","properties":{"path":{"type":"string"},"max_chars":{"type":"integer"}},"required":["path"]}, read_handler, group="fs")
WRITE_TOOL = Tool("write", "写入允许工作区内的文本文件。写操作默认需要确认。", {"type":"object","properties":{"path":{"type":"string"},"content":{"type":"string"},"append":{"type":"boolean"}},"required":["path","content"]}, write_handler, group="fs", risk_level="medium", write=True, requires_confirmation=True)
EDIT_TOOL = Tool("edit", "替换允许工作区内文件中的一段文本。写操作默认需要确认。", {"type":"object","properties":{"path":{"type":"string"},"old_text":{"type":"string"},"new_text":{"type":"string"}},"required":["path","old_text","new_text"]}, edit_handler, group="fs", risk_level="medium", write=True, requires_confirmation=True)
APPLY_PATCH_TOOL = Tool("apply_patch", "对允许工作区内文件应用简化补丁。当前实现等价于 old_text/new_text 替换，默认需要确认。", {"type":"object","properties":{"path":{"type":"string"},"old_text":{"type":"string"},"new_text":{"type":"string"}},"required":["path","old_text","new_text"]}, apply_patch_handler, group="fs", risk_level="medium", write=True, requires_confirmation=True)
