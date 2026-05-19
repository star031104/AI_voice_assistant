from __future__ import annotations
from typing import Any, Dict
from app.clients.tts import check_tts_service
from app.clients.tts_cache_manager import cache_stats
from app.tools.core.schema import Tool

def tts_status_handler(args: Dict[str, Any], context: Dict[str, Any]) -> Dict[str, Any]:
    config=context["config"]
    available=check_tts_service(config.get("tts",{}))
    stats=cache_stats(config.get("tts",{}), config=config)
    return {"ok":True,"tool":"tts_status","available":available,"cache":stats,"summary":"TTS 可用" if available else "TTS 服务不可用"}
TTS_STATUS_TOOL=Tool("tts_status","检查 GPT-SoVITS 服务状态和 TTS 缓存统计。", {"type":"object","properties":{},"required":[]}, tts_status_handler, group="voice")
