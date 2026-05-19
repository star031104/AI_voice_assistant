from __future__ import annotations

import contextlib
import io
import os
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Iterable

import numpy as np
import soundfile as sf
from scipy.fftpack import dct

from app.voice_input.audio_utils import normalize_float_audio, rms_energy, trim_silence_edges


class SpeakerEmbeddingError(RuntimeError):
    pass


def l2_normalize(vec: np.ndarray, eps: float = 1e-9) -> np.ndarray:
    vec = np.asarray(vec, dtype=np.float32).reshape(-1)
    norm = float(np.linalg.norm(vec))
    if norm < eps:
        return vec
    return vec / norm


def cosine(a: np.ndarray, b: np.ndarray) -> float:
    return float(np.dot(l2_normalize(a), l2_normalize(b)))


@dataclass
class AudioQuality:
    ok: bool
    duration_ms: float
    energy: float
    peak: float
    clipped_ratio: float
    reason: str = ""


def check_audio_quality(
    audio: np.ndarray,
    *,
    sample_rate: int = 16000,
    min_duration_ms: int = 700,
    min_energy: float = 0.002,
    max_clipped_ratio: float = 0.015,
) -> AudioQuality:
    audio = normalize_float_audio(audio)
    duration_ms = len(audio) / float(sample_rate) * 1000.0 if sample_rate else 0.0
    energy = rms_energy(audio)
    peak = float(np.max(np.abs(audio))) if audio.size else 0.0
    clipped_ratio = float(np.mean(np.abs(audio) >= 0.995)) if audio.size else 0.0
    if duration_ms < float(min_duration_ms):
        return AudioQuality(False, duration_ms, energy, peak, clipped_ratio, "too_short")
    if energy < float(min_energy):
        return AudioQuality(False, duration_ms, energy, peak, clipped_ratio, "too_quiet")
    if clipped_ratio > float(max_clipped_ratio):
        return AudioQuality(False, duration_ms, energy, peak, clipped_ratio, "clipped")
    return AudioQuality(True, duration_ms, energy, peak, clipped_ratio, "ok")


def _mel_filterbank(sr: int, n_fft: int, n_mels: int = 32, fmin: float = 80.0, fmax: float | None = None) -> np.ndarray:
    fmax = float(fmax or sr / 2)

    def hz_to_mel(hz: float) -> float:
        return 2595.0 * np.log10(1.0 + hz / 700.0)

    def mel_to_hz(mel: float) -> float:
        return 700.0 * (10.0 ** (mel / 2595.0) - 1.0)

    mel_points = np.linspace(hz_to_mel(fmin), hz_to_mel(fmax), n_mels + 2)
    hz_points = mel_to_hz(mel_points)
    bins = np.floor((n_fft + 1) * hz_points / sr).astype(int)
    bins = np.clip(bins, 0, n_fft // 2)

    fb = np.zeros((n_mels, n_fft // 2 + 1), dtype=np.float32)
    for m in range(1, n_mels + 1):
        left, center, right = int(bins[m - 1]), int(bins[m]), int(bins[m + 1])
        if center <= left:
            center = left + 1
        if right <= center:
            right = center + 1
        for k in range(left, min(center, fb.shape[1])):
            fb[m - 1, k] = (k - left) / max(1, center - left)
        for k in range(center, min(right, fb.shape[1])):
            fb[m - 1, k] = (right - k) / max(1, right - center)
    return fb


class SpeakerEmbeddingBackend:
    name = "base"

    def load(self) -> None:
        pass

    def extract(self, audio: np.ndarray, sample_rate: int = 16000) -> np.ndarray:
        raise NotImplementedError


class MfccSpeakerEmbeddingBackend(SpeakerEmbeddingBackend):
    """稳定兜底的轻量 embedding 后端。

    它不需要额外声纹模型，适合作为 CAM++ 不可用时的 fallback。
    """

    name = "mfcc"

    def extract(self, audio: np.ndarray, sample_rate: int = 16000) -> np.ndarray:
        audio = trim_silence_edges(normalize_float_audio(audio), threshold=0.0025)
        if audio.size == 0:
            return np.zeros((160,), dtype=np.float32)
        audio = audio - float(np.mean(audio))
        audio = np.append(audio[0], audio[1:] - 0.97 * audio[:-1]).astype(np.float32)

        frame_len = int(0.025 * sample_rate)
        hop = int(0.010 * sample_rate)
        n_fft = 512
        if len(audio) < frame_len:
            audio = np.pad(audio, (0, frame_len - len(audio)))

        frames = []
        for start in range(0, len(audio) - frame_len + 1, hop):
            frame = audio[start:start + frame_len]
            if rms_energy(frame) >= 0.002:
                frames.append(frame * np.hamming(frame_len))
        if not frames:
            frames = [audio[:frame_len] * np.hamming(frame_len)]

        frames_np = np.stack(frames).astype(np.float32)
        spec = np.abs(np.fft.rfft(frames_np, n=n_fft)) ** 2
        fb = _mel_filterbank(sample_rate, n_fft, n_mels=32)
        mel = np.maximum(spec @ fb.T, 1e-10)
        log_mel = np.log(mel)
        mfcc = dct(log_mel, type=2, axis=1, norm="ortho")[:, :20]
        delta = np.gradient(mfcc, axis=0) if len(mfcc) >= 3 else np.zeros_like(mfcc)
        feats = np.concatenate([mfcc, delta], axis=1)
        emb = np.concatenate([
            feats.mean(axis=0),
            feats.std(axis=0),
            np.percentile(feats, 10, axis=0),
            np.percentile(feats, 90, axis=0),
        ]).astype(np.float32)
        return l2_normalize(emb)


class FunASRCampPlusEmbeddingBackend(SpeakerEmbeddingBackend):
    """真正的 CAM++ 声纹 embedding 后端。

    为兼容不同 FunASR 版本，extract 会递归查找 generate 结果中的
    embedding / spk_embedding / speaker_embedding 等常见字段。
    音频只写入系统临时文件，调用结束后立即删除，不长期保存。
    """

    name = "cam++"

    def __init__(
        self,
        *,
        model_name: str = "iic/speech_campplus_sv_zh-cn_16k-common",
        model_revision: str = "v2.0.2",
        device: str = "cpu",
        modelscope_cache: str | Path | None = None,
    ) -> None:
        self.model_name = model_name
        self.model_revision = model_revision
        self.device = device
        self.modelscope_cache = Path(modelscope_cache) if modelscope_cache else None
        self.model = None

    def load(self) -> None:
        if self.model is not None:
            return
        if self.modelscope_cache:
            os.environ["MODELSCOPE_CACHE"] = str(self.modelscope_cache)
        from funasr import AutoModel

        model_name = str(self.model_name or "").strip()
        if model_name.lower() in {"cam++", "campplus", "campp"}:
            model_name = "iic/speech_campplus_sv_zh-cn_16k-common"

        self.model = AutoModel(
            model=model_name,
            model_revision=self.model_revision,
            disable_update=True,
            device=self.device,
        )

    def _generate_silent(self, **kwargs):
        assert self.model is not None
        try:
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                return self.model.generate(**kwargs)
        except TypeError:
            kwargs.pop("disable_pbar", None)
            kwargs.pop("disable_log", None)
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                return self.model.generate(**kwargs)

    def _find_embedding(self, obj: Any) -> np.ndarray | None:
        """Recursively extract a speaker embedding from FunASR/CAM++ outputs.

        FunASR 1.3.x may return CAM++ vectors as torch.Tensor nested inside
        a list/dict, e.g. [{"spk_embedding": tensor(..., device="cuda:0")}].
        This helper accepts torch tensors, numpy arrays, Python numeric lists,
        and common dict field names.
        """
        try:
            import torch
        except Exception:  # pragma: no cover - torch may be unavailable in fallback tests
            torch = None

        if obj is None:
            return None

        if torch is not None and isinstance(obj, torch.Tensor):
            arr = obj.detach().float().cpu().numpy().reshape(-1)
            return arr.astype(np.float32) if arr.size >= 32 else None

        if isinstance(obj, np.ndarray):
            arr = obj.astype(np.float32).reshape(-1)
            return arr if arr.size >= 32 else None

        if isinstance(obj, (list, tuple)):
            # 如果本身就是数值向量。
            if obj and all(isinstance(x, (int, float, np.floating, np.integer)) for x in obj):
                arr = np.asarray(obj, dtype=np.float32).reshape(-1)
                return arr if arr.size >= 32 else None
            for item in obj:
                found = self._find_embedding(item)
                if found is not None:
                    return found

        if isinstance(obj, dict):
            for key in ("embedding", "spk_embedding", "speaker_embedding", "xvector", "vector", "emb"):
                if key in obj:
                    found = self._find_embedding(obj[key])
                    if found is not None:
                        return found
            for value in obj.values():
                found = self._find_embedding(value)
                if found is not None:
                    return found
        return None

    def extract(self, audio: np.ndarray, sample_rate: int = 16000) -> np.ndarray:
        self.load()
        audio = normalize_float_audio(audio)
        if audio.size == 0:
            raise SpeakerEmbeddingError("empty_audio")
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as f:
            temp_path = f.name
        try:
            sf.write(temp_path, audio, sample_rate)
            res = self._generate_silent(input=temp_path, disable_pbar=True, disable_log=True)
            emb = self._find_embedding(res)
            if emb is None:
                raise SpeakerEmbeddingError(f"campp_embedding_not_found: {type(res).__name__}")
            return l2_normalize(emb)
        finally:
            try:
                os.remove(temp_path)
            except Exception:
                pass


class FallbackSpeakerEmbeddingBackend(SpeakerEmbeddingBackend):
    name = "auto"

    def __init__(self, primary: SpeakerEmbeddingBackend, fallback: SpeakerEmbeddingBackend, emit: Callable[[str], None] | None = None) -> None:
        self.primary = primary
        self.fallback = fallback
        self.emit = emit
        self.active = primary
        self._primary_failed = False

    def load(self) -> None:
        if self._primary_failed:
            self.fallback.load()
            self.active = self.fallback
            return
        try:
            self.primary.load()
            self.active = self.primary
        except Exception as exc:
            self._primary_failed = True
            self.active = self.fallback
            if self.emit:
                self.emit(f"CAM++ 声纹后端加载失败，已回退到 MFCC：{exc}")
            self.fallback.load()

    def extract(self, audio: np.ndarray, sample_rate: int = 16000) -> np.ndarray:
        if not self._primary_failed:
            try:
                self.load()
                return self.primary.extract(audio, sample_rate)
            except Exception as exc:
                self._primary_failed = True
                self.active = self.fallback
                if self.emit:
                    self.emit(f"CAM++ 声纹提取失败，已回退到 MFCC：{exc}")
        return self.fallback.extract(audio, sample_rate)


def build_speaker_embedding_backend(cfg: Any, *, device: str = "cpu", emit: Callable[[str], None] | None = None) -> SpeakerEmbeddingBackend:
    backend = str(getattr(cfg, "speaker_embedding_backend", "auto") or "auto").lower().strip()
    fallback = MfccSpeakerEmbeddingBackend()
    if backend in {"mfcc", "light", "fallback"}:
        return fallback
    primary = FunASRCampPlusEmbeddingBackend(
        model_name=str(getattr(cfg, "speaker_embedding_model", "iic/speech_campplus_sv_zh-cn_16k-common") or "iic/speech_campplus_sv_zh-cn_16k-common"),
        model_revision=str(getattr(cfg, "speaker_model_revision", "v2.0.2") or "v2.0.2"),
        device=device,
        modelscope_cache=getattr(cfg, "resolve_modelscope_cache", lambda: None)(),
    )
    if backend in {"cam++", "campplus", "campp"}:
        return primary
    return FallbackSpeakerEmbeddingBackend(primary, fallback, emit=emit)
