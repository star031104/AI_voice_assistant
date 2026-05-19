from __future__ import annotations
from typing import Any, Dict
from app.clients.tts_cache_manager import cache_stats, clear_cache, prune_cache, list_cache
from app.tools.core.schema import Tool

def tts_cache_handler(args: Dict[str, Any], context: Dict[str, Any]) -> Dict[str, Any]:
    action=str(args.get("action") or "stats")
    tts=context["config"].get("tts",{})
    if action=="clear":
        return {"ok":True,"tool":"tts_cache","result":clear_cache(tts, context["config"]),"summary":"已清空 TTS 缓存"}
    if action=="prune":
        return {"ok":True,"tool":"tts_cache","result":prune_cache(tts, context["config"]),"summary":"已清理 TTS 缓存"}
    if action=="list":
        return {"ok":True,"tool":"tts_cache","items":list_cache(tts, context["config"]),"summary":"已列出 TTS 缓存"}
    return {"ok":True,"tool":"tts_cache","stats":cache_stats(tts, context["config"]),"summary":"TTS 缓存统计完成"}
TTS_CACHE_TOOL=Tool("tts_cache","查看、清理或列出 TTS 缓存。", {"type":"object","properties":{"action":{"type":"string","enum":["stats","list","prune","clear"]}},"required":[]}, tts_cache_handler, group="voice", risk_level="medium", write=True, requires_confirmation=True)
