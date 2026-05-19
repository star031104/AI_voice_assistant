from __future__ import annotations

import queue
import time
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from typing import Callable

import numpy as np
import sounddevice as sd

from app.audio.tts_state import is_tts_recently_speaking
from app.voice_input.asr_engine import FunASRAutoModelEngine
from app.voice_input.audio_utils import concat_blocks, normalize_float_audio, rms_energy
from app.voice_input.config import VoiceInputConfig
from app.voice_input.events import VoiceEvent
from app.voice_input.speaker_verifier import SpeakerVerifier, VerifyResult
from app.voice_input.text_filter import (
    is_invalid_short_text,
    is_valid_final_text,
    normalize_partial_text,
    normalize_text,
    strip_soft_wake_word,
)
from app.voice_input.voice_vad import VoiceActivityGate


class VoiceInputManager:
    def __init__(self, cfg: VoiceInputConfig, *, on_event: Callable[[VoiceEvent], None] | None = None) -> None:
        self.cfg = cfg
        self.on_event = on_event or (lambda _event: None)
        self.audio_queue: "queue.Queue[np.ndarray]" = queue.Queue(maxsize=100)
        self.asr = FunASRAutoModelEngine(cfg)
        self.speaker = SpeakerVerifier(cfg, emit=self.on_event, device=self.asr.device)
        self.voice_gate = VoiceActivityGate(cfg, device=self.asr.device)
        self.final_executor = ThreadPoolExecutor(max_workers=1)
        self._stop = False
        self._last_partial_emit_ts = 0.0
        self._last_partial_emit_text = ""

    def emit(self, event_type: str, text: str = "", **extra) -> None:
        score = extra.pop("score", None) if "score" in extra else None
        self.on_event(VoiceEvent(event_type, text=text, extra=extra, score=score))

    def audio_callback(self, indata, frames, time_info, status) -> None:
        block = normalize_float_audio(indata.copy().reshape(-1))
        try:
            self.audio_queue.put_nowait(block)
        except queue.Full:
            try:
                self.audio_queue.get_nowait()
            except queue.Empty:
                pass
            try:
                self.audio_queue.put_nowait(block)
            except queue.Full:
                pass

    def stop(self) -> None:
        self._stop = True

    def _normalize_asr_text(self, text: str) -> str:
        return normalize_text(text) if bool(getattr(self.cfg, "normalize_asr_text", True)) else str(text or "").strip()

    def _prepare_final_text(self, text: str) -> tuple[str, str]:
        text = self._normalize_asr_text(text)
        wake_word = ""
        if bool(getattr(self.cfg, "soft_wake_enabled", True)):
            text, wake_word = strip_soft_wake_word(text, list(getattr(self.cfg, "soft_wake_words", []) or []))
        return text, wake_word

    def _emit_partial_if_needed(self, text: str, *, force: bool = False) -> str:
        partial = normalize_partial_text(text) if bool(getattr(self.cfg, "normalize_asr_text", True)) else str(text or "").strip()
        if not partial:
            return self._last_partial_emit_text
        if bool(getattr(self.cfg, "partial_filter_invalid_short", True)) and is_invalid_short_text(partial, min_len=1):
            return self._last_partial_emit_text
        if partial == self._last_partial_emit_text:
            return self._last_partial_emit_text
        now = time.time()
        min_interval = float(getattr(self.cfg, "partial_debounce_ms", 120) or 0) / 1000.0
        min_delta = int(getattr(self.cfg, "partial_min_chars_delta", 2) or 0)
        pure_delta = abs(len(partial) - len(self._last_partial_emit_text))
        if not force and self._last_partial_emit_ts > 0:
            if now - self._last_partial_emit_ts < min_interval and pure_delta < min_delta:
                self._last_partial_emit_text = partial
                return partial
        self._last_partial_emit_ts = now
        self._last_partial_emit_text = partial
        if self.cfg.print_partial:
            self.on_event(VoiceEvent("partial", text=partial))
        return partial

    def _flush_streaming(self, streaming_buffer: np.ndarray, stream_cache: dict, last_partial_text: str) -> str:
        if len(streaming_buffer) <= 0:
            return last_partial_text
        try:
            tail_text = self.asr.stream_generate(streaming_buffer, cache=stream_cache, is_final=True)
            if tail_text:
                return self._emit_partial_if_needed(tail_text, force=True)
        except Exception:
            pass
        return last_partial_text

    def _process_final(self, full_audio: np.ndarray, verify_result: VerifyResult, embedding) -> None:
        try:
            raw_text = self.asr.final_recognize(full_audio)
            final_text, wake_word = self._prepare_final_text(raw_text)
            if bool(getattr(self.cfg, "require_wake_word", False)) and not wake_word:
                self.on_event(VoiceEvent("ignored", text=final_text, reason="wake_word_required"))
                return
            if is_valid_final_text(final_text, min_len=self.cfg.min_final_text_len):
                updated = self.speaker.maybe_update(embedding, verify_result, audio=full_audio)
                self.on_event(VoiceEvent(
                    "final",
                    text=final_text,
                    score=verify_result.score,
                    extra={
                        "speaker_score": verify_result.score,
                        "score_base": verify_result.score_base,
                        "score_adaptive": verify_result.score_adaptive,
                        "speaker_updated": updated,
                        "wake_word": wake_word,
                        "raw_text": raw_text,
                    },
                ))
            else:
                self.on_event(VoiceEvent("ignored", text=final_text, reason="invalid_final_text"))
        except Exception as exc:
            self.on_event(VoiceEvent("error", reason=f"final_recognize_failed: {exc}"))

    def run_forever(self) -> None:
        self.on_event(VoiceEvent("status", text="正在加载语音输入模型..."))
        self.asr.load()
        self.asr.warm_up()
        self.on_event(VoiceEvent("status", text=f"ASR 模型加载完成，设备：{self.asr.device}"))
        self.speaker.ensure_enrolled(force=self.cfg.force_enroll)
        try:
            self.voice_gate.preload()
        except Exception:
            pass

        pre_roll_blocks = max(1, int(self.cfg.pre_roll_ms / self.cfg.block_ms))
        pre_roll: deque[np.ndarray] = deque(maxlen=pre_roll_blocks)

        state = "idle"
        calibration_start = time.time()
        noise_samples: list[float] = []
        calibrated = False
        energy_threshold = float(self.cfg.min_energy_threshold)

        candidate_start_time: float | None = None
        candidate_buffer: list[np.ndarray] = []
        candidate_tts_barge = False
        candidate_verified = False

        speech_start_time: float | None = None
        last_voice_time: float | None = None
        utterance_buffer: list[np.ndarray] = []
        streaming_buffer = np.zeros((0,), dtype=np.float32)
        stream_cache: dict = {}
        last_partial_text = ""
        ending = False
        ending_start_time: float | None = None
        final_futures = []

        self.on_event(VoiceEvent("status", text="启动后前几秒请保持安静，用于环境噪声校准。"))
        with sd.InputStream(
            samplerate=self.cfg.sample_rate,
            channels=self.cfg.channels,
            dtype="float32",
            blocksize=self.cfg.block_size,
            callback=self.audio_callback,
            device=self.cfg.mic_device,
        ):
            while not self._stop:
                try:
                    block = self.audio_queue.get(timeout=float(self.cfg.queue_get_timeout_seconds))
                except queue.Empty:
                    continue
                now = time.time()

                still_running = []
                for future in final_futures:
                    if future.done():
                        try:
                            future.result()
                        except Exception as exc:
                            self.on_event(VoiceEvent("error", reason=f"final_future_failed: {exc}"))
                    else:
                        still_running.append(future)
                final_futures = still_running

                energy = rms_energy(block)
                if not calibrated:
                    noise_samples.append(energy)
                    if now - calibration_start >= float(self.cfg.calibration_seconds):
                        noise_level = float(np.percentile(noise_samples, 90)) if noise_samples else 0.0
                        calculated_threshold = max(float(self.cfg.min_energy_threshold), noise_level * float(self.cfg.noise_multiplier))
                        max_threshold = float(getattr(self.cfg, "max_energy_threshold", 0.015) or 0.015)
                        energy_threshold = min(calculated_threshold, max_threshold)
                        calibrated = True
                        self.on_event(VoiceEvent("status", text="语音输入已就绪。", extra={"noise_rms": noise_level, "energy_threshold": energy_threshold}))
                    continue

                pre_roll.append(block)
                tts_speaking = False
                if bool(self.cfg.tts_suppression_enabled):
                    tts_speaking = is_tts_recently_speaking(
                        self.cfg.tts_state_file,
                        recent_seconds=float(self.cfg.tts_recent_seconds),
                    )
                current_threshold = energy_threshold * (float(self.cfg.tts_barge_in_energy_multiplier) if tts_speaking else 1.0)
                voice_active = energy >= current_threshold

                if state == "idle":
                    if voice_active:
                        state = "candidate"
                        candidate_start_time = now
                        candidate_buffer = list(pre_roll)
                        candidate_tts_barge = bool(tts_speaking)
                        candidate_verified = False

                elif state == "candidate":
                    candidate_buffer.append(block)
                    candidate_ms = (now - candidate_start_time) * 1000 if candidate_start_time else 0.0
                    candidate_audio = concat_blocks(candidate_buffer)
                    required_verify_ms = float(self.cfg.candidate_verify_ms)
                    if candidate_tts_barge:
                        required_verify_ms = max(required_verify_ms, float(getattr(self.cfg, "tts_barge_in_min_ms", 350)))

                    if not candidate_verified and candidate_ms >= required_verify_ms:
                        if not self.voice_gate.accepts(candidate_audio):
                            if candidate_ms >= float(self.cfg.candidate_timeout_ms):
                                self.on_event(VoiceEvent("ignored", reason="not_human_voice_or_noise"))
                                state = "idle"
                                candidate_buffer = []
                            continue
                        verify_result, emb = self.speaker.verify_audio(candidate_audio)
                        if verify_result.accepted:
                            candidate_verified = True
                            state = "speaking"
                            if candidate_tts_barge and bool(getattr(self.cfg, "tts_emit_barge_in_event", True)):
                                self.on_event(VoiceEvent("barge_in", text="检测到本人插话，建议停止当前 TTS。", score=verify_result.score, extra={"score_base": verify_result.score_base, "score_adaptive": verify_result.score_adaptive}))
                            self.on_event(VoiceEvent("speech_start", score=verify_result.score, extra={"score_base": verify_result.score_base, "score_adaptive": verify_result.score_adaptive}))
                            utterance_buffer = candidate_buffer.copy()
                            streaming_buffer = concat_blocks(candidate_buffer)
                            stream_cache = {}
                            speech_start_time = candidate_start_time
                            last_voice_time = now
                            last_partial_text = ""
                            self._last_partial_emit_text = ""
                            self._last_partial_emit_ts = 0.0
                            while len(streaming_buffer) >= self.cfg.asr_chunk_stride:
                                speech_chunk = streaming_buffer[:self.cfg.asr_chunk_stride]
                                streaming_buffer = streaming_buffer[self.cfg.asr_chunk_stride:]
                                try:
                                    partial = self.asr.stream_generate(speech_chunk, cache=stream_cache, is_final=False)
                                    if partial:
                                        last_partial_text = self._emit_partial_if_needed(partial)
                                except Exception as exc:
                                    self.on_event(VoiceEvent("error", reason=f"stream_failed: {exc}"))
                        elif candidate_ms >= float(self.cfg.candidate_timeout_ms):
                            self.on_event(VoiceEvent("ignored", reason="speaker_rejected_or_noise", score=verify_result.score, extra={"detail": verify_result.reason, "score_base": verify_result.score_base, "score_adaptive": verify_result.score_adaptive}))
                            state = "idle"
                            candidate_buffer = []
                    elif candidate_ms >= float(self.cfg.candidate_timeout_ms):
                        self.on_event(VoiceEvent("ignored", reason="candidate_timeout"))
                        state = "idle"
                        candidate_buffer = []

                elif state == "speaking":
                    utterance_buffer.append(block)
                    streaming_buffer = np.concatenate([streaming_buffer, block])
                    if voice_active:
                        last_voice_time = now
                        ending = False
                        ending_start_time = None

                    while len(streaming_buffer) >= self.cfg.asr_chunk_stride:
                        speech_chunk = streaming_buffer[:self.cfg.asr_chunk_stride]
                        streaming_buffer = streaming_buffer[self.cfg.asr_chunk_stride:]
                        try:
                            partial = self.asr.stream_generate(speech_chunk, cache=stream_cache, is_final=False)
                            if partial:
                                last_partial_text = self._emit_partial_if_needed(partial)
                        except Exception as exc:
                            self.on_event(VoiceEvent("error", reason=f"stream_failed: {exc}"))

                    speech_ms = (now - speech_start_time) * 1000 if speech_start_time else 0.0
                    silence_ms = (now - last_voice_time) * 1000 if last_voice_time else 0.0
                    if not ending and speech_ms >= float(self.cfg.min_speech_ms) and silence_ms >= float(self.cfg.end_silence_ms):
                        ending = True
                        ending_start_time = now

                    should_end = False
                    if ending and ending_start_time is not None:
                        should_end = ((now - ending_start_time) * 1000) >= float(self.cfg.post_roll_ms)
                    if speech_ms >= float(self.cfg.max_utterance_ms):
                        should_end = True

                    if should_end:
                        last_partial_text = self._flush_streaming(streaming_buffer, stream_cache, last_partial_text)
                        full_audio = concat_blocks(utterance_buffer)
                        if not self.voice_gate.accepts(full_audio):
                            self.on_event(VoiceEvent("ignored", reason="not_human_voice_final"))
                            verify_result, emb = VerifyResult(False, reason="not_human_voice_final"), None
                        else:
                            verify_result, emb = self.speaker.verify_audio(full_audio)
                        if verify_result.accepted:
                            if self.cfg.async_final:
                                final_futures.append(self.final_executor.submit(self._process_final, full_audio, verify_result, emb))
                            else:
                                self._process_final(full_audio, verify_result, emb)
                        else:
                            self.on_event(VoiceEvent("ignored", reason="speaker_rejected_final", score=verify_result.score, extra={"detail": verify_result.reason, "score_base": verify_result.score_base, "score_adaptive": verify_result.score_adaptive}))

                        state = "idle"
                        candidate_start_time = None
                        candidate_buffer = []
                        candidate_tts_barge = False
                        candidate_verified = False
                        speech_start_time = None
                        last_voice_time = None
                        utterance_buffer = []
                        streaming_buffer = np.zeros((0,), dtype=np.float32)
                        stream_cache = {}
                        last_partial_text = ""
                        self._last_partial_emit_text = ""
                        self._last_partial_emit_ts = 0.0
                        ending = False
                        ending_start_time = None

        self.final_executor.shutdown(wait=False)
