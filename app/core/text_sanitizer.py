import re


def sanitize_for_tts(text: str) -> str:
    if not text:
        return ""

    text = re.sub(r"```[\s\S]*?```", "", text)
    text = re.sub(r"`([^`]*)`", r"\1", text)

    text = re.sub(r"[\[【(（]\s*S\d+(\s*[,，、]\s*S\d+)*\s*[\]】)）]", "", text, flags=re.I)
    text = re.sub(r"(参考来源|证据来源|来源|引用|出处)\s*[:：]?\s*S?\d+", "", text, flags=re.I)
    text = re.sub(r"(?<![A-Za-z0-9])S\d+(?![A-Za-z0-9])", "", text, flags=re.I)

    text = re.sub(r"https?://\S+", "", text)
    text = re.sub(r"www\.\S+", "", text)
    text = re.sub(r"!\[[^\]]*\]\([^)]+\)", "", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)

    text = re.sub(r"^[\s>*#\-+]+", "", text, flags=re.MULTILINE)
    text = re.sub(r"[*_~#>]+", "", text)
    text = re.sub(r"[\U00010000-\U0010ffff]", "", text)
    text = re.sub(r"[๑•̀ᴗㅂو✧★☆♡♥❤💕💖😂🤣😭🥺😊😄😅😆😉😘🤔😎]+", "", text)

    text = re.sub(r"[^\u4e00-\u9fffA-Za-z0-9，。！？、,.!?：:；;（）()\n ]+", "", text)
    text = re.sub(r"[。]{2,}", "。", text)
    text = re.sub(r"[，]{2,}", "，", text)
    text = re.sub(r"[！]{2,}", "！", text)
    text = re.sub(r"[？]{2,}", "？", text)
    text = re.sub(r"\s+", " ", text)

    return text.strip()
