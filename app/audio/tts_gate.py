from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Dict, Any

from app.core.final_reply import looks_like_internal_json


@dataclass
class TTSGateResult:
    should_tts: bool
    reason: str
    speak_text: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {"should_tts": self.should_tts, "reason": self.reason, "speak_text": self.speak_text}


def _strip_tts_metadata(text: str) -> str:
    cleaned = str(text or "")
    metadata_patterns = [
        r"\n{1,3}补充说明：.*$",
        r"\n{1,3}证据说明：.*$",
        r"\n{1,3}调试信息：.*$",
        r"\n{1,3}Debug:.*$",
        r"\n{1,3}Reflection:.*$",
    ]
    for pattern in metadata_patterns:
        cleaned = re.sub(pattern, "", cleaned, flags=re.IGNORECASE | re.DOTALL)
    cleaned = re.sub(r"证据数\s*[：:]\s*\d+[^。\n]*[。\n]?", "", cleaned)
    cleaned = re.sub(r"来源数\s*[：:]\s*\d+[^。\n]*[。\n]?", "", cleaned)
    cleaned = re.sub(r"最高分\s*[：:]\s*[0-9.]+[^。\n]*[。\n]?", "", cleaned)
    cleaned = re.sub(r"confidence\s*[：:]\s*[0-9.]+[^。\n]*[。\n]?", "", cleaned, flags=re.IGNORECASE)
    return cleaned.strip()


def judge_tts_text(text: str, tts_config: Dict[str, Any] | None = None) -> TTSGateResult:
    tts_config = tts_config or {}
    raw = _strip_tts_metadata(str(text or "")).strip()
    if not raw:
        return TTSGateResult(False, "空回复")

    if looks_like_internal_json(raw):
        return TTSGateResult(False, "内部 JSON action，不适合朗读")
    if re.search(r"(执行失败|工具失败|HTTP\s*\d+|Model does not exist|未知错误|Traceback|Read timed out|API Key|缺少.*Key)", raw, re.I):
        return TTSGateResult(False, "技术错误或工具失败信息，不朗读")


    if re.search(r"```[\s\S]*?```", raw):
        return TTSGateResult(True, "包含代码块，只朗读摘要", "我已经把详细代码放在屏幕上啦，你可以直接查看。")

    if re.search(r"Traceback \(most recent call last\)|File \".*\", line \d+|\w+Error:", raw):
        return TTSGateResult(True, "包含报错堆栈，只朗读摘要", "我已经把报错信息显示在屏幕上啦，你可以根据上面的内容继续排查。")

    if raw.count("|") >= 6 and raw.count("\n") >= 2:
        return TTSGateResult(True, "疑似 Markdown 表格，只朗读摘要", "我已经把表格内容显示在屏幕上啦，你可以直接查看。")

    if len(re.findall(r"https?://\S+|www\.\S+", raw)) >= 1:
        # 链接已由 text_sanitizer 清理，但这里先降低朗读负担。
        cleaned = re.sub(r"https?://\S+|www\.\S+", "", raw).strip()
        return TTSGateResult(bool(cleaned), "包含链接，朗读去链接版本", cleaned or "我已经把链接放在屏幕上啦。")

    max_chars = int(tts_config.get("max_tts_chars", 900))
    if len(raw) > max_chars:
        return TTSGateResult(True, "回复较长，只朗读开头摘要", raw[:max_chars] + "。后面的详细内容你可以在屏幕上查看。")

    return TTSGateResult(True, "自然语言回复", raw)
