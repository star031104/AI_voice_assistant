from pathlib import Path
from typing import Any, Dict
from urllib.parse import urlparse

import requests

from app.config import resolve_path
from app.clients.tts_cache import get_cached_audio, save_cached_audio
from app.clients.tts_cache_manager import prune_cache


class TTSError(RuntimeError):
    """GPT-SoVITS 客户端错误。"""


def check_tts_service(tts_config: Dict[str, Any]) -> bool:
    """检测 GPT-SoVITS 服务是否可达。

    GPT-SoVITS api_v2 的 /tts 是合成接口，不是健康检查接口。
    不能 GET /tts，否则缺少 text_lang/prompt_lang 时部分版本会触发 lower() 空值异常。
    因此这里只检测 host:port 是否可连接。
    """
    import socket
    url = tts_config.get("url", "http://127.0.0.1:9880/tts")
    timeout = float(tts_config.get("health_timeout", 2.0))
    parsed = urlparse(url)
    host = parsed.hostname or "127.0.0.1"
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def _decode_response_bytes(data: bytes, headers: Dict[str, Any] | None = None) -> str:
    """安全解码 GPT-SoVITS 错误响应。

    Windows 环境下部分服务错误信息可能是 GBK/ANSI，不能直接使用 response.text
    或 response.content.decode('utf-8')，否则会出现：
    'utf-8' codec can't decode byte 0xd5 ...
    """
    if not data:
        return ""
    content_type = ""
    try:
        content_type = str((headers or {}).get("content-type") or (headers or {}).get("Content-Type") or "")
    except Exception:
        content_type = ""
    # JSON/文本错误优先尝试 UTF-8，再兼容 Windows 常见编码。
    for enc in ("utf-8", "utf-8-sig", "gbk", "gb18030", "cp936"):
        try:
            return data.decode(enc).strip()
        except UnicodeDecodeError:
            continue
        except Exception:
            continue
    return repr(data[:500]) + ("..." if len(data) > 500 else "")


def _looks_like_audio_bytes(data: bytes, media_type: str, headers: Dict[str, Any] | None = None) -> bool:
    if not data:
        return False
    media_type = str(media_type or "wav").lower()
    content_type = str((headers or {}).get("content-type") or (headers or {}).get("Content-Type") or "").lower()
    if "audio" in content_type:
        return True
    if media_type == "wav":
        return data.startswith(b"RIFF") and b"WAVE" in data[:16]
    if media_type == "ogg":
        return data.startswith(b"OggS")
    if media_type == "aac":
        return data.startswith(b"\xff\xf1") or data.startswith(b"\xff\xf9") or data.startswith(b"ID3")
    if media_type == "raw":
        # raw 没有稳定 magic header。只排除明显文本/JSON/HTML 错误响应。
        return not _looks_like_text_error(data, headers)
    return not _looks_like_text_error(data, headers)


def _looks_like_text_error(data: bytes, headers: Dict[str, Any] | None = None) -> bool:
    content_type = str((headers or {}).get("content-type") or (headers or {}).get("Content-Type") or "").lower()
    if any(x in content_type for x in ["json", "text", "html", "xml"]):
        return True
    head = data[:80].lstrip()
    return head.startswith((b"{", b"[", b"<", b"Traceback", b"ERROR", b"Error", b"error"))


def _validate_cached_audio(path: Path, tts_config: Dict[str, Any]) -> bool:
    try:
        data = path.read_bytes()[:4096]
        return _looks_like_audio_bytes(data, str(tts_config.get("media_type", "wav")), {})
    except Exception:
        return False


def _raise_tts_response_error(response: requests.Response, prefix: str = "TTS生成失败") -> None:
    detail = _decode_response_bytes(response.content, dict(response.headers))
    raise TTSError(f"{prefix}：HTTP {response.status_code} {detail[:800]}")


def generate_tts(text: str, output_path: str | Path, tts_config: Dict[str, Any]) -> Path:
    if not text:
        raise ValueError("TTS 文本不能为空。")

    url = tts_config.get("url", "http://127.0.0.1:9880/tts")
    ref_audio_path = resolve_path(tts_config.get("ref_audio_path", "assets/voices/1.wav"))
    output_path = Path(output_path)
    if not output_path.is_absolute():
        output_path = resolve_path(output_path)

    cached = get_cached_audio(text, tts_config)
    if cached is not None:
        if _validate_cached_audio(cached, tts_config):
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_bytes(cached.read_bytes())
            return output_path
        # 旧缓存可能是错误文本或损坏音频，删除后重新合成。
        try:
            cached.unlink(missing_ok=True)
        except Exception:
            pass

    payload = {
        "text": text,
        "text_lang": tts_config.get("text_lang", "zh"),
        "ref_audio_path": str(ref_audio_path),
        "aux_ref_audio_paths": tts_config.get("aux_ref_audio_paths", None),
        "prompt_text": tts_config.get("prompt_text", ""),
        "prompt_lang": tts_config.get("prompt_lang", "zh"),
        "top_k": tts_config.get("top_k", 15),
        "top_p": tts_config.get("top_p", 1),
        "temperature": tts_config.get("temperature", 1),
        "text_split_method": tts_config.get("text_split_method", "cut5"),
        "batch_size": tts_config.get("batch_size", 1),
        "batch_threshold": tts_config.get("batch_threshold", 0.75),
        "split_bucket": tts_config.get("split_bucket", True),
        "media_type": tts_config.get("media_type", "wav"),
        "streaming_mode": tts_config.get("streaming_mode", False),
        "speed_factor": tts_config.get("speed_factor", 1.0),
        "fragment_interval": tts_config.get("fragment_interval", 0.3),
        "seed": tts_config.get("seed", -1),
        "parallel_infer": tts_config.get("parallel_infer", True),
        "repetition_penalty": tts_config.get("repetition_penalty", 1.35),
        "sample_steps": tts_config.get("sample_steps", 32),
        "super_sampling": tts_config.get("super_sampling", False),
        "overlap_length": tts_config.get("overlap_length", 2),
        "min_chunk_length": tts_config.get("min_chunk_length", 16),
    }
    payload = {k: v for k, v in payload.items() if v is not None}

    try:
        response = requests.post(url, json=payload, timeout=int(tts_config.get("timeout", 120)))
    except requests.RequestException as exc:
        raise TTSError(f"TTS 请求失败：{exc}") from exc

    if response.status_code != 200:
        _raise_tts_response_error(response)

    audio_bytes = response.content or b""
    media_type = str(tts_config.get("media_type", "wav") or "wav")
    if not _looks_like_audio_bytes(audio_bytes, media_type, dict(response.headers)):
        detail = _decode_response_bytes(audio_bytes, dict(response.headers))
        raise TTSError(f"TTS 返回内容不是有效音频：{detail[:800]}")

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_bytes(audio_bytes)
    save_cached_audio(text, output_path, tts_config)
    try:
        prune_cache(tts_config)
    except Exception:
        pass
    return output_path
