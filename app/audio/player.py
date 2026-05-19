from __future__ import annotations

import sys
from pathlib import Path


def play_audio(audio_path: str) -> None:
    """播放音频。

    Windows + WAV 优先使用内置 winsound，避免 playsound 在中文路径或 GBK 控制台
    输出下偶发 UnicodeDecodeError（例如 0xd5 不是合法 UTF-8）。
    非 WAV 或非 Windows 再回退到 playsound。
    """
    path = Path(audio_path)
    if not path.exists():
        raise FileNotFoundError(f"音频文件不存在：{path}")

    if sys.platform.startswith("win") and path.suffix.lower() == ".wav":
        import winsound

        winsound.PlaySound(str(path), winsound.SND_FILENAME)
        return

    try:
        from playsound import playsound

        playsound(str(path))
    except UnicodeDecodeError as exc:
        # playsound 在某些系统/中文路径/本地编码输出下会把非 UTF-8 数据当文本解码。
        # WAV 在 Windows 上走 winsound；其他情况保留明确错误，避免静默失败。
        if sys.platform.startswith("win") and path.suffix.lower() == ".wav":
            import winsound

            winsound.PlaySound(str(path), winsound.SND_FILENAME)
            return
        raise RuntimeError(f"音频播放失败：播放器输出编码异常：{exc}") from exc


def stop_audio_playback() -> None:
    """Best-effort stop for currently playing audio.

    On Windows winsound.PlaySound is process-global, so SND_PURGE stops the
    current WAV playback when the user sends a new message. Other playback
    backends may not support cancellation; they will finish naturally.
    """
    if sys.platform.startswith("win"):
        try:
            import winsound
            winsound.PlaySound(None, winsound.SND_PURGE)
        except Exception:
            pass
