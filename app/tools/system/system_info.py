from __future__ import annotations

import os
import platform
import shutil
import subprocess
from pathlib import Path
from typing import Any, Dict

from app.tools.core.schema import Tool


def _run_command(cmd: list[str], timeout: int = 4) -> str:
    try:
        out = subprocess.check_output(cmd, stderr=subprocess.STDOUT, timeout=timeout, text=True, encoding="utf-8", errors="ignore")
        return out.strip()
    except Exception:
        return ""


def _gpu_info() -> list[dict[str, Any]]:
    nvidia_smi = shutil.which("nvidia-smi")
    if nvidia_smi:
        out = _run_command([nvidia_smi, "--query-gpu=name,memory.total,memory.used,driver_version", "--format=csv,noheader,nounits"])
        if out:
            gpus: list[dict[str, Any]] = []
            for line in out.splitlines():
                parts = [p.strip() for p in line.split(",")]
                if len(parts) >= 4:
                    gpus.append({"name": parts[0], "memory_total_mb": parts[1], "memory_used_mb": parts[2], "driver_version": parts[3]})
            if gpus:
                return gpus
    return []


def _conda_info() -> Dict[str, Any]:
    return {
        "conda_prefix": os.environ.get("CONDA_PREFIX", ""),
        "conda_default_env": os.environ.get("CONDA_DEFAULT_ENV", ""),
        "python_executable": shutil.which("python") or "",
    }


def _disk_info(path: str | Path = ".") -> Dict[str, Any]:
    try:
        usage = shutil.disk_usage(path)
        return {
            "total_gb": round(usage.total / (1024 ** 3), 2),
            "used_gb": round(usage.used / (1024 ** 3), 2),
            "free_gb": round(usage.free / (1024 ** 3), 2),
        }
    except Exception:
        return {}


def _is_wsl() -> bool:
    try:
        return "microsoft" in Path("/proc/version").read_text(encoding="utf-8", errors="ignore").lower()
    except Exception:
        return False


def collect_system_info(context: Dict[str, Any] | None = None) -> Dict[str, Any]:
    context = context or {}
    project_path = str(Path.cwd())
    info: Dict[str, Any] = {
        "platform": platform.platform(),
        "system": platform.system(),
        "release": platform.release(),
        "machine": platform.machine(),
        "processor": platform.processor(),
        "python_version": platform.python_version(),
        "cpu_count": os.cpu_count(),
        "gpus": _gpu_info(),
        "cuda_available_by_nvidia_smi": bool(shutil.which("nvidia-smi")),
        "is_wsl": _is_wsl(),
        "project_path": project_path,
        "conda": _conda_info(),
        "disk": _disk_info(project_path),
    }
    try:
        import psutil  # type: ignore
        mem = psutil.virtual_memory()
        info["memory_total_gb"] = round(mem.total / (1024 ** 3), 2)
        info["memory_available_gb"] = round(mem.available / (1024 ** 3), 2)
    except Exception:
        info["memory_note"] = "psutil 未安装，无法读取内存详情。"
    return info


def system_info_handler(args: Dict[str, Any], context: Dict[str, Any]) -> Dict[str, Any]:
    info = collect_system_info(context)
    return {"ok": True, "tool": "system_info", "content": info, "summary": "已读取本机 CPU、内存、系统、磁盘、Python/Conda 和 GPU 信息。"}


SYSTEM_INFO_TOOL = Tool(
    name="system_info",
    version="1.0.0",
    description="读取本机系统、CPU、内存、GPU、CUDA、Conda、磁盘和项目路径信息。适合用户问本机配置、本地部署能力或运行环境。",
    parameters={"type": "object", "properties": {}, "required": []},
    handler=system_info_handler,
)
