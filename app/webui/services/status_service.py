from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from app.clients.tts import check_tts_service
from app.clients.tts_cache_manager import cache_stats, clear_cache, list_cache, prune_cache
from app.config import PROJECT_ROOT, load_config
from app.runtime.diagnostics import run_startup_diagnostics
from app.runtime.location_manager import set_browser_location, set_manual_location, refresh_location, get_current_location, location_display
from app.runtime.pending_actions import list_pending_actions, mark_pending_action
from app.runtime.pending_tts import list_pending_tts
from app.runtime.state import load_runtime_state
from app.webui.services.core_service import to_json
from scripts.clean_private_data import clean_private_data
from scripts.export_project import export_project


def pending_text() -> str:
    return to_json(list_pending_actions(load_config()))


def cancel_pending_ui(pending_id: str) -> str:
    config = load_config()
    if pending_id:
        mark_pending_action(config, pending_id, "cancelled")
    return pending_text()


def diagnostics_text(check_network: bool = False) -> str:
    config = load_config()
    config.setdefault("diagnostics", {})["check_network_apis"] = bool(check_network)
    report = run_startup_diagnostics(config, print_report=False)
    return "\n".join(i.format() for i in report.items)


def logs_text(kind: str = "agent", scope: str = "debug") -> str:
    base = PROJECT_ROOT / "logs" / (scope or "debug")
    if scope == "user":
        path = base / "user.log"
    else:
        path = base / f"{kind}.log"
    if not path.exists():
        return f"日志不存在：{path}"
    text = path.read_text(encoding="utf-8", errors="ignore")
    return text[-12000:]


def rag_evidence_text() -> str:
    state = load_runtime_state(load_config())
    return to_json(state.get("last_rag") or state.get("last_tool_results") or {})


def performance_text() -> str:
    state = load_runtime_state(load_config())
    return to_json(state.get("last_performance", {}))


def pending_tts_text() -> str:
    return to_json(list_pending_tts(load_config()))


def tts_cache_text() -> str:
    config = load_config()
    return to_json({"stats": cache_stats(config), "recent": list_cache(config)[:30]})


def clear_tts_cache_ui():
    config = load_config()
    result = clear_cache(config)
    return to_json(result), tts_cache_text()


def prune_tts_cache_ui():
    config = load_config()
    result = prune_cache(config)
    return to_json(result), tts_cache_text()


def tts_status_text() -> str:
    config = load_config()
    tts = config.get("tts", {}) or {}
    return to_json({
        "service_available": check_tts_service(tts),
        "url": tts.get("url"),
        "ref_audio_path": tts.get("ref_audio_path"),
        "cache": cache_stats(config),
    })


def runtime_state_text() -> str:
    return to_json(load_runtime_state(load_config()))


def set_browser_location_json_ui(payload: str):
    config = load_config()
    try:
        data = json.loads(payload or "{}")
        if not data.get("ok"):
            return f"浏览器定位失败：{data.get('error')}", runtime_state_text()
        loc = set_browser_location(config, data)
        return "已写入浏览器定位：" + location_display(loc), runtime_state_text()
    except Exception as exc:
        return f"写入浏览器定位失败：{exc}", runtime_state_text()


def set_manual_location_ui(city: str, region: str, country: str, lat, lon):
    config = load_config()
    loc = set_manual_location(config, city=city, region=region, country_name=country, latitude=lat, longitude=lon)
    return "已保存手动位置：" + location_display(loc), runtime_state_text()


def refresh_location_ui():
    config = load_config()
    loc = refresh_location(config)
    if loc:
        return "已刷新位置：" + location_display(loc), runtime_state_text()
    return "刷新位置失败。", runtime_state_text()


def clean_data_ui() -> str:
    return str(clean_private_data())


def safe_export_ui() -> str:
    return str(export_project())
