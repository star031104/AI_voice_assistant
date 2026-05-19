from __future__ import annotations

from typing import List, Tuple

from app.runtime.session_runner import run_user_turn
from app.webui.services.core_service import init_runtime, to_json
from app.webui.services.memory_service import memory_text
from app.webui.services.status_service import pending_text, performance_text, rag_evidence_text, runtime_state_text


def chat_once(message: str, history: List[Tuple[str, str]] | None = None, enable_tts: bool = False):
    history = history or []
    try:
        config, registry = init_runtime()
        result = run_user_turn(message, config=config, registry=registry, enable_tts=bool(enable_tts))
        history.append((message, result.reply))
        debug = to_json({
            "topic": result.topic,
            "tts_reply": result.tts_reply,
            "debug_reply": result.debug_reply,
            "tool_calls": len(result.tool_calls),
            "tools": [{"tool": x.get("tool"), "ok": x.get("ok"), "summary": x.get("summary")} for x in result.tool_calls],
            "plan": result.debug.get("plan"),
            "observations": result.debug.get("observations"),
            "performance": result.performance,
            "tts_status": result.tts_status,
            "pending_actions": result.pending_actions,
        })
        return history, history, debug
    except Exception as exc:
        reply = f"【WebUI错误】{exc}。CLI 不受影响，你可以继续使用 python main.py 调试。"
        history.append((message, reply))
        return history, history, to_json({"error": str(exc), "entry": "webui.chat_once"})
