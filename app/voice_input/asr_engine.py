from __future__ import annotations

import contextlib
import io
import os
import tempfile
from pathlib import Path
from typing import Any

import numpy as np
import soundfile as sf

from app.voice_input.audio_utils import normalize_float_audio
from app.voice_input.config import VoiceInputConfig


class FunASRAutoModelEngine:
    def __init__(self, cfg: VoiceInputConfig) -> None:
        self.cfg = cfg
        os.environ["MODELSCOPE_CACHE"] = str(cfg.resolve_modelscope_cache())
        self.stream_model = None
        self.final_model = None
        self.device = self._resolve_device()

    def _resolve_device(self) -> str:
        if str(self.cfg.device).lower() not in {"", "auto"}:
            return str(self.cfg.device)
        try:
            import torch
            return "cuda:0" if torch.cuda.is_available() else "cpu"
        except Exception:
            return "cpu"

    def load(self) -> None:
        from funasr import AutoModel

        self.stream_model = AutoModel(
            model=self.cfg.streaming_model,
            model_revision=self.cfg.model_revision,
            disable_update=True,
            device=self.device,
        )
        self.final_model = AutoModel(
            model=self.cfg.final_model,
            model_revision=self.cfg.model_revision,
            punc_model=self.cfg.punc_model,
            punc_model_revision=self.cfg.model_revision,
            disable_update=True,
            device=self.device,
        )

    def warm_up(self) -> None:
        if self.stream_model is None or self.final_model is None:
            self.load()
        try:
            cache: dict[str, Any] = {}
            silence = np.zeros(self.cfg.asr_chunk_stride, dtype=np.float32)
            self.stream_generate(silence, cache=cache, is_final=True)
        except Exception:
            pass
        try:
            silence = np.zeros(self.cfg.sample_rate, dtype=np.float32)
            self.final_recognize(silence)
        except Exception:
            pass

    @staticmethod
    def extract_text(res) -> str:
        if not res:
            return ""
        if isinstance(res, list) and len(res) > 0:
            item = res[0]
            if isinstance(item, dict):
                return item.get("text", "") or ""
        if isinstance(res, dict):
            return res.get("text", "") or ""
        return ""

    def _generate_silent(self, model, **kwargs):
        # FunASR 的 tqdm/log 可能写 stdout，语音服务需要 JSON 行输出，所以这里尽量吞掉模型噪声。
        try:
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                return model.generate(**kwargs)
        except TypeError:
            kwargs.pop("disable_pbar", None)
            kwargs.pop("disable_log", None)
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                return model.generate(**kwargs)

    def stream_generate(self, audio_chunk: np.ndarray, *, cache: dict, is_final: bool = False) -> str:
        if self.stream_model is None:
            self.load()
        res = self._generate_silent(
            self.stream_model,
            input=normalize_float_audio(audio_chunk),
            cache=cache,
            is_final=bool(is_final),
            chunk_size=self.cfg.asr_chunk_size,
            encoder_chunk_look_back=self.cfg.encoder_chunk_look_back,
            decoder_chunk_look_back=self.cfg.decoder_chunk_look_back,
            disable_pbar=True,
            disable_log=True,
        )
        return self.extract_text(res).strip()

    def final_recognize(self, audio: np.ndarray) -> str:
        if self.final_model is None:
            self.load()
        audio = normalize_float_audio(audio)
        if audio.size == 0:
            return ""
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as f:
            temp_path = f.name
        sf.write(temp_path, audio, self.cfg.sample_rate)
        try:
            res = self._generate_silent(
                self.final_model,
                input=temp_path,
                batch_size_s=300,
                disable_pbar=True,
                disable_log=True,
            )
            return self.extract_text(res).strip()
        finally:
            try:
                os.remove(temp_path)
            except Exception:
                pass
