from __future__ import annotations

import contextlib
import io
import os
import tempfile
from pathlib import Path
from typing import Any

import numpy as np
import soundfile as sf

from app.voice_input.audio_utils import normalize_float_audio, rms_energy


class VoiceActivityGate:
    """人声二次确认。

    主触发仍用 RMS，保证低延迟；候选阶段再用可选 FSMN-VAD 或谱特征二次过滤，
    减少吹风、碰麦克风、键盘声进入声纹验证/ASR。
    """

    def __init__(self, cfg: Any, *, device: str = "cpu") -> None:
        self.cfg = cfg
        self.device = device
        self.model = None
        self.model_failed = False

    def preload(self) -> None:
        """Eagerly load the optional FSMN-VAD model to avoid first-utterance stalls."""
        self._load_model()

    def _load_model(self) -> None:
        if self.model is not None or self.model_failed:
            return
        if not bool(getattr(self.cfg, "model_vad_enabled", False)):
            return
        try:
            os.environ["MODELSCOPE_CACHE"] = str(self.cfg.resolve_modelscope_cache())
            from funasr import AutoModel
            self.model = AutoModel(
                model=str(getattr(self.cfg, "vad_model", "fsmn-vad") or "fsmn-vad"),
                model_revision=str(getattr(self.cfg, "model_revision", "v2.0.4") or "v2.0.4"),
                disable_update=True,
                device=self.device,
            )
        except Exception:
            self.model_failed = True
            self.model = None

    @staticmethod
    def _has_vad_segments(res: Any) -> bool:
        if not res:
            return False
        if isinstance(res, list):
            for item in res:
                if VoiceActivityGate._has_vad_segments(item):
                    return True
        if isinstance(res, dict):
            for key in ("value", "segments", "timestamp"):
                val = res.get(key)
                if isinstance(val, list) and len(val) > 0:
                    return True
            for val in res.values():
                if VoiceActivityGate._has_vad_segments(val):
                    return True
        return False

    def _model_accepts(self, audio: np.ndarray) -> bool | None:
        self._load_model()
        if self.model is None:
            return None
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as f:
            temp_path = f.name
        try:
            sf.write(temp_path, normalize_float_audio(audio), int(self.cfg.sample_rate))
            try:
                with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                    res = self.model.generate(input=temp_path, disable_pbar=True, disable_log=True)
            except TypeError:
                with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                    res = self.model.generate(input=temp_path)
            return self._has_vad_segments(res)
        except Exception:
            self.model_failed = True
            return None
        finally:
            try:
                os.remove(temp_path)
            except Exception:
                pass

    def _spectral_accepts(self, audio: np.ndarray) -> bool:
        audio = normalize_float_audio(audio)
        if audio.size < int(self.cfg.sample_rate * 0.25):
            return False
        if rms_energy(audio) < float(getattr(self.cfg, "min_verify_energy", 0.002)):
            return False
        # 简单语音谱带比例：人声通常在 100~3800Hz 有较多能量；吹风/碰撞在极低频或宽带噪声更突出。
        n = min(len(audio), int(self.cfg.sample_rate * 2.0))
        x = audio[-n:] * np.hanning(n)
        spec = np.abs(np.fft.rfft(x)) ** 2
        freqs = np.fft.rfftfreq(n, d=1.0 / float(self.cfg.sample_rate))
        total = float(spec[(freqs >= 50) & (freqs <= 7600)].sum()) + 1e-9
        speech = float(spec[(freqs >= 120) & (freqs <= 3800)].sum())
        low = float(spec[freqs < 80].sum())
        ratio = speech / total
        low_ratio = low / total
        return ratio >= float(getattr(self.cfg, "spectral_vad_min_ratio", 0.45)) and low_ratio <= float(getattr(self.cfg, "spectral_vad_max_low_ratio", 0.50))

    def accepts(self, audio: np.ndarray) -> bool:
        model_result = self._model_accepts(audio)
        if model_result is not None:
            return bool(model_result)
        return self._spectral_accepts(audio)
