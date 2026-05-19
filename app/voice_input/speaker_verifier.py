from __future__ import annotations

from dataclasses import dataclass
from typing import List
import time

import numpy as np
import sounddevice as sd

from app.voice_input.audio_utils import normalize_float_audio, rms_energy
from app.voice_input.config import VoiceInputConfig
from app.voice_input.events import VoiceEvent
from app.voice_input.speaker_embedding import (
    AudioQuality,
    SpeakerEmbeddingBackend,
    build_speaker_embedding_backend,
    check_audio_quality,
)
from app.voice_input.speaker_profile import (
    IncrementalSpeakerProfile,
    SpeakerScore,
    check_enrollment_consistency,
)


@dataclass
class VerifyResult:
    accepted: bool
    score: float = 0.0
    score_base: float = 0.0
    score_adaptive: float = 0.0
    reason: str = ""
    updated: bool = False


class SpeakerVerifier:
    def __init__(self, cfg: VoiceInputConfig, emit=None, *, device: str = "cpu") -> None:
        self.cfg = cfg
        self.emit = emit
        self.profile = IncrementalSpeakerProfile(cfg.resolve_profile_path())
        self.embedding_backend: SpeakerEmbeddingBackend = build_speaker_embedding_backend(
            cfg,
            device=device,
            emit=lambda msg: self._emit("status", msg),
        )
        if self.profile.exists:
            self.profile.load()
            self._apply_profile_runtime_options()

    @property
    def ready(self) -> bool:
        return self.profile.ready

    def _emit(self, event_type: str, text: str = "", **extra) -> None:
        if self.emit:
            self.emit(VoiceEvent(event_type, text=text, extra=extra))

    def _apply_profile_runtime_options(self) -> None:
        # 配置项可在不重录声纹的情况下控制 adaptive 学习策略。
        try:
            self.profile.adaptive_frozen = bool(getattr(self.cfg, "adaptive_frozen", False))
            self.profile.adaptive_decay_half_life_days = float(getattr(self.cfg, "adaptive_decay_half_life_days", 14.0) or 14.0)
            # 仅内存中应用；有新增/重建时会自然保存进 npz。
        except Exception:
            pass

    def load_backend(self) -> None:
        self.embedding_backend.load()
        self._emit("status", f"声纹后端已加载：{getattr(self.embedding_backend, 'active', self.embedding_backend).name}")

    def ensure_enrolled(self, *, force: bool = False) -> None:
        if not self.cfg.speaker_enabled:
            return
        self.load_backend()
        if self.ready and not force and not self.cfg.force_enroll:
            self._apply_profile_runtime_options()
            self._emit(
                "status",
                "已加载你的声纹画像。",
                profile=str(self.profile.path),
                updates=self.profile.update_count,
                backend=self.profile.embedding_backend,
            )
            return
        if not self.cfg.auto_enroll and not self.cfg.allow_without_profile:
            raise RuntimeError("未找到声纹画像，请先运行声纹注册。")
        self.enroll_interactively()

    def _record_once(self, seconds: float) -> np.ndarray:
        audio = sd.rec(
            int(seconds * self.cfg.sample_rate),
            samplerate=self.cfg.sample_rate,
            channels=1,
            dtype="float32",
            device=self.cfg.mic_device,
        )
        sd.wait()
        return normalize_float_audio(audio.reshape(-1))

    def _segment_quality(self, audio: np.ndarray) -> AudioQuality:
        return check_audio_quality(
            audio,
            sample_rate=self.cfg.sample_rate,
            min_duration_ms=int(self.cfg.min_enroll_duration_ms),
            min_energy=float(self.cfg.min_enroll_energy),
            max_clipped_ratio=float(self.cfg.max_enroll_clipped_ratio),
        )

    def enroll_interactively(self) -> None:
        prompts = [
            "请用正常音量说一句：这是我的声音，用来启动语音助手。",
            "请再自然说一句：帮我看一下当前屏幕。",
            "请稍微小声说一句：暂停语音输出。",
            "请说一句计算机相关内容：transformer、prompt、token。",
            "请用平时说话方式自由说几秒钟。",
        ]
        count = max(3, int(self.cfg.enroll_count))
        seconds = float(self.cfg.enroll_seconds)
        max_retry = max(1, int(self.cfg.enroll_max_retry_per_segment))
        embeddings: List[np.ndarray] = []
        qualities: List[AudioQuality] = []
        self._emit("enroll_start", f"开始注册你的声音，需要录 {count} 段。")
        idx = 0
        while idx < count:
            prompt = prompts[idx % len(prompts)]
            accepted_this_segment = False
            last_reason = ""
            for attempt in range(1, max_retry + 1):
                self._emit(
                    "enroll_prompt",
                    f"第 {idx + 1}/{count} 段：{prompt}",
                    index=idx + 1,
                    count=count,
                    seconds=seconds,
                    attempt=attempt,
                )
                time.sleep(float(self.cfg.enroll_countdown_seconds))
                audio = self._record_once(seconds)
                quality = self._segment_quality(audio)
                if not quality.ok:
                    last_reason = quality.reason
                    self._emit(
                        "enroll_retry",
                        f"这段录音质量不够：{quality.reason}，请重录。",
                        index=idx + 1,
                        energy=quality.energy,
                        duration_ms=quality.duration_ms,
                        clipped_ratio=quality.clipped_ratio,
                    )
                    time.sleep(0.6)
                    continue
                try:
                    emb = self.embedding_backend.extract(audio, self.cfg.sample_rate)
                except Exception as exc:
                    last_reason = f"embedding_failed:{exc}"
                    self._emit("enroll_retry", f"声纹向量提取失败，请重录：{exc}", index=idx + 1)
                    time.sleep(0.6)
                    continue
                embeddings.append(emb)
                qualities.append(quality)
                self._emit(
                    "enroll_segment_done",
                    f"第 {idx + 1}/{count} 段已记录声纹向量。",
                    index=idx + 1,
                    energy=quality.energy,
                    backend=getattr(getattr(self.embedding_backend, "active", self.embedding_backend), "name", "unknown"),
                )
                accepted_this_segment = True
                break
            if not accepted_this_segment:
                raise RuntimeError(f"第 {idx + 1} 段声纹注册失败：{last_reason or 'unknown'}")
            idx += 1

        check = check_enrollment_consistency(
            embeddings,
            min_count=max(3, int(self.cfg.enroll_min_consistent_segments)),
            outlier_margin=float(self.cfg.enroll_outlier_margin),
            min_mean_similarity=float(self.cfg.enroll_min_mean_similarity),
        )
        if not check.ok:
            raise RuntimeError(f"注册样本一致性不足：{check.reason}，请使用 --force-enroll 重新注册。")
        if check.rejected_indices:
            self._emit(
                "enroll_quality",
                f"检测到 {len(check.rejected_indices)} 段注册样本偏离较大，已自动剔除。",
                rejected=check.rejected_indices,
                mean_similarity=check.mean_similarity,
                min_similarity=check.min_similarity,
            )
        final_embeddings = [embeddings[i] for i in check.accepted_indices]
        backend_name = getattr(getattr(self.embedding_backend, "active", self.embedding_backend), "name", "unknown")
        final_qualities = [qualities[i] for i in check.accepted_indices]
        final_notes = [f"enroll_{i + 1}" for i in check.accepted_indices]
        self.profile.initialize(
            final_embeddings,
            accept_threshold=float(self.cfg.accept_threshold or 0.0),
            update_threshold=float(self.cfg.update_threshold or 0.0),
            base_guard_threshold=float(self.cfg.base_guard_threshold or 0.0),
            embedding_backend=backend_name,
            qualities=final_qualities,
            notes=final_notes,
        )
        self._apply_profile_runtime_options()
        self.profile.save()
        self._emit(
            "enroll_done",
            "声纹注册完成。后续只接受你的声音，并用高置信样本增量更新声纹画像。",
            profile=str(self.profile.path),
            accept_threshold=self.profile.accept_threshold,
            update_threshold=self.profile.update_threshold,
            base_guard_threshold=self.profile.base_guard_threshold,
            embedding_backend=backend_name,
            mean_similarity=check.mean_similarity,
        )

    def verify_audio(self, audio: np.ndarray) -> tuple[VerifyResult, np.ndarray | None]:
        if not self.cfg.speaker_enabled:
            return VerifyResult(True, reason="speaker_disabled"), None
        if not self.ready:
            if self.cfg.allow_without_profile:
                return VerifyResult(True, reason="profile_missing_allowed"), None
            return VerifyResult(False, reason="profile_missing"), None
        audio = normalize_float_audio(audio)
        quality = check_audio_quality(
            audio,
            sample_rate=self.cfg.sample_rate,
            min_duration_ms=int(self.cfg.min_verify_duration_ms),
            min_energy=float(self.cfg.min_verify_energy),
            max_clipped_ratio=0.05,
        )
        if not quality.ok:
            return VerifyResult(False, reason=quality.reason), None
        try:
            emb = self.embedding_backend.extract(audio, self.cfg.sample_rate)
        except Exception as exc:
            return VerifyResult(False, reason=f"embedding_failed:{exc}"), None
        score: SpeakerScore = self.profile.score_embedding(emb)
        return VerifyResult(score.accepted, score.score, score.score_base, score.score_adaptive, score.reason), emb

    def maybe_update(self, embedding: np.ndarray | None, verify_result: VerifyResult, *, audio: np.ndarray | None = None) -> bool:
        if embedding is None or not verify_result.accepted:
            return False
        score = SpeakerScore(
            accepted=verify_result.accepted,
            score=verify_result.score,
            score_base=verify_result.score_base,
            score_adaptive=verify_result.score_adaptive,
            reason=verify_result.reason,
        )
        duration_ms = float(len(audio) / self.cfg.sample_rate * 1000.0) if audio is not None and self.cfg.sample_rate else 0.0
        energy = float(np.sqrt(np.mean(np.square(audio)))) if audio is not None and getattr(audio, "size", 0) else 0.0
        return bool(self.profile.maybe_update(
            embedding,
            score,
            alpha=float(self.cfg.update_alpha),
            update_threshold=float(self.cfg.update_threshold or self.profile.update_threshold),
            base_guard_threshold=float(self.cfg.base_guard_threshold or self.profile.base_guard_threshold),
            drift_guard=float(self.cfg.adaptive_drift_guard),
            max_updates=int(self.cfg.max_profile_updates),
            min_interval_seconds=float(self.cfg.min_update_interval_seconds),
            max_adaptive_entries=int(self.cfg.max_adaptive_entries),
            duplicate_threshold=float(self.cfg.adaptive_duplicate_threshold),
            energy=energy,
            duration_ms=duration_ms,
        ))
