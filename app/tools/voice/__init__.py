from __future__ import annotations

from typing import Any, Dict

from app.tools.core.registry import Tool


def tts_speak_handler(args: Dict[str, Any], context: Dict[str, Any]) -> Dict[str, Any]:
    # 实际播放由 CLI/WebUI 统一处理，工具层只做声明，避免 Agent 内部私自播放造成重复语音。
    text = str(args.get("text") or "").strip()
    if not text:
        return {"ok": False, "tool": "tts_speak", "error": "缺少 text", "summary": "TTS 需要文本。"}
    return {"ok": True, "tool": "tts_speak", "content": {"text": text}, "summary": "已收到语音播报请求；实际播放由运行时统一处理。"}


TTS_SPEAK_TOOL = Tool(
    name="tts_speak",
    description="请求语音播报。通常不需要主动调用，最终回复会由运行时自动 TTS。",
    parameters={"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"]},
    handler=tts_speak_handler,
)

from app.tools.voice.tts_status import TTS_STATUS_TOOL, tts_status_handler

from app.tools.voice.tts_cache_tool import TTS_CACHE_TOOL, tts_cache_handler
