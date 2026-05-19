from __future__ import annotations

import re

_PUNCS = "。，？！,.!?、：:；; \t\r\n"
_INVALID_SHORT = {"啊", "嗯", "呃", "哦", "诶", "他", "额"}
_CHINESE_RE = re.compile(r"[\u4e00-\u9fff]")


def normalize_text(text: str) -> str:
    """Normalize ASR text for Chinese assistant commands.

    FunASR streaming/final outputs can contain token-level spaces such as
    "这 应 该 可 以 了 吧".  For Chinese-to-Chinese boundaries we remove
    those spaces, while preserving useful spaces around English words,
    numbers, model names, and punctuation.
    """
    text = str(text or "").strip()
    if not text:
        return ""
    # Normalize all whitespace first.
    text = re.sub(r"\s+", " ", text)
    # Remove spaces between CJK chars: "可 以" -> "可以".
    text = re.sub(r"(?<=[\u4e00-\u9fff])\s+(?=[\u4e00-\u9fff])", "", text)
    # Remove spaces between CJK and Chinese punctuation.
    text = re.sub(r"(?<=[\u4e00-\u9fff])\s+(?=[，。！？、：；])", "", text)
    text = re.sub(r"(?<=[，。！？、：；])\s+(?=[\u4e00-\u9fff])", "", text)
    # Remove spaces around ASCII punctuation when adjacent to Chinese.
    text = re.sub(r"(?<=[\u4e00-\u9fff])\s+([,.!?;:])", r"\1", text)
    text = re.sub(r"([,.!?;:])\s+(?=[\u4e00-\u9fff])", r"\1", text)
    return text.strip()


def normalize_partial_text(text: str) -> str:
    text = normalize_text(text)
    # Partial often produces short filler/noise; leave real fragments intact.
    return text


def pure_text(text: str) -> str:
    return str(normalize_text(text)).translate(str.maketrans("", "", _PUNCS)).strip()


def is_invalid_short_text(text: str, min_len: int = 2) -> bool:
    text = normalize_text(text)
    if not text:
        return True
    pure = pure_text(text)
    if len(pure) < int(min_len):
        return True
    if pure in _INVALID_SHORT:
        return True
    if len(set(pure)) == 1 and len(pure) <= 3:
        return True
    return False


def is_valid_final_text(text: str, min_len: int = 2) -> bool:
    return not is_invalid_short_text(text, min_len=min_len)


def strip_soft_wake_word(text: str, wake_words: list[str] | tuple[str, ...] | None = None) -> tuple[str, str]:
    """Strip a soft wake word at the start of a sentence.

    Returns (cleaned_text, matched_wake_word).  This is intentionally soft:
    it never blocks text by itself unless caller enables require_wake_word.
    """
    raw = normalize_text(text)
    if not raw:
        return "", ""
    words = [str(w or "").strip() for w in (wake_words or []) if str(w or "").strip()]
    words.sort(key=len, reverse=True)
    for word in words:
        # Allow punctuation/space after the wake word.
        pattern = r"^" + re.escape(word) + r"[，,。.!！?？\s]*"
        m = re.match(pattern, raw, flags=re.IGNORECASE)
        if m:
            cleaned = raw[m.end():].strip()
            return cleaned or raw, word
    return raw, ""


def looks_like_stop_tts_command(text: str) -> bool:
    raw = normalize_text(text)
    if not raw:
        return False
    return bool(re.search(r"^(停|停止|暂停|别说了|先别说了|闭嘴|暂停语音|停止语音|别读了)", raw))
