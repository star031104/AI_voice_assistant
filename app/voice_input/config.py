from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict

from app.config import PROJECT_ROOT, resolve_path


@dataclass
class VoiceInputConfig:
    enabled: bool = True
    auto_start_popup: bool = True
    python_executable: str = ""

    modelscope_cache: str = "models/funasr"
    profile_path: str = "profiles/my_voice/speaker_profile.npz"
    tts_state_file: str = "data/runtime_state/tts_state.json"

    sample_rate: int = 16000
    channels: int = 1
    block_ms: int = 50
    mic_device: int | str | None = None

    streaming_model: str = "paraformer-zh-streaming"
    final_model: str = "paraformer-zh"
    punc_model: str = "ct-punc-c"
    vad_model: str = "fsmn-vad"
    model_revision: str = "v2.0.4"
    device: str = "auto"

    asr_chunk_size: list[int] = field(default_factory=lambda: [0, 8, 4])
    encoder_chunk_look_back: int = 4
    decoder_chunk_look_back: int = 1

    pre_roll_ms: int = 800
    candidate_min_ms: int = 350
    candidate_timeout_ms: int = 1500
    candidate_verify_ms: int = 750
    min_speech_ms: int = 800
    end_silence_ms: int = 850
    post_roll_ms: int = 250
    max_utterance_ms: int = 15000

    calibration_seconds: float = 2.0
    min_energy_threshold: float = 0.003
    noise_multiplier: float = 1.6
    max_energy_threshold: float = 0.015
    model_vad_enabled: bool = True
    spectral_vad_min_ratio: float = 0.45
    spectral_vad_max_low_ratio: float = 0.50

    min_final_text_len: int = 2
    async_final: bool = True
    print_partial: bool = True
    json_output: bool = True
    normalize_asr_text: bool = True
    partial_debounce_ms: int = 120
    partial_min_chars_delta: int = 2
    partial_filter_invalid_short: bool = True
    soft_wake_enabled: bool = True
    soft_wake_words: list[str] = field(default_factory=lambda: ["小白", "助手", "小助手", "语音助手"])
    require_wake_word: bool = False
    tts_suppression_enabled: bool = True
    tts_recent_seconds: float = 1.0
    tts_barge_in_energy_multiplier: float = 2.8
    tts_barge_in_min_ms: int = 350
    tts_emit_barge_in_event: bool = True
    queue_get_timeout_seconds: float = 0.1

    # 声纹注册 / 验证。默认保存 embedding，不保存历史音频。
    speaker_enabled: bool = True
    auto_enroll: bool = True
    force_enroll: bool = False
    speaker_embedding_backend: str = "auto"   # auto 优先 CAM++，失败回退 MFCC；可设 cam++/mfcc。
    speaker_embedding_model: str = "cam++"
    speaker_model_revision: str = "v2.0.4"
    enroll_count: int = 5
    enroll_seconds: float = 6.0
    enroll_countdown_seconds: float = 1.2
    enroll_max_retry_per_segment: int = 3
    enroll_min_consistent_segments: int = 3
    enroll_outlier_margin: float = 0.16
    enroll_min_mean_similarity: float = 0.18
    min_enroll_duration_ms: int = 2500
    min_enroll_energy: float = 0.002
    max_enroll_clipped_ratio: float = 0.015

    accept_threshold: float = 0.0        # 0 表示根据注册样本自动估计
    update_threshold: float = 0.0        # 0 表示根据注册样本自动估计
    base_guard_threshold: float = 0.0    # 0 表示根据注册样本自动估计
    update_alpha: float = 0.035
    adaptive_frozen: bool = False
    adaptive_decay_half_life_days: float = 14.0
    max_profile_updates: int = 500
    max_adaptive_entries: int = 80
    adaptive_duplicate_threshold: float = 0.985
    adaptive_drift_guard: float = 0.58
    min_update_interval_seconds: float = 8.0
    min_verify_duration_ms: int = 700
    min_verify_energy: float = 0.002
    allow_without_profile: bool = False

    @property
    def block_size(self) -> int:
        return int(self.sample_rate * self.block_ms / 1000)

    @property
    def asr_chunk_stride(self) -> int:
        return int(self.asr_chunk_size[1]) * 960

    @property
    def asr_chunk_bytes(self) -> int:
        return self.asr_chunk_stride * 2

    def resolve_modelscope_cache(self) -> Path:
        return resolve_path(self.modelscope_cache)

    def resolve_profile_path(self) -> Path:
        return resolve_path(self.profile_path)


def load_voice_config(app_config: Dict[str, Any]) -> VoiceInputConfig:
    raw = (app_config.get("voice_input", {}) or {}).copy()
    speaker = raw.pop("speaker", {}) or {}
    asr = raw.pop("asr", {}) or {}
    audio = raw.pop("audio", {}) or {}
    vad = raw.pop("vad", {}) or {}
    runtime = raw.pop("runtime", {}) or {}

    merged: Dict[str, Any] = {}
    merged.update(raw)
    merged.update(audio)
    merged.update(asr)
    merged.update(vad)
    merged.update(runtime)
    for k, v in speaker.items():
        merged[f"speaker_{k}" if k in {"enabled"} else k] = v

    # 兼容更自然的 YAML 命名。
    aliases = {
        "profile": "profile_path",
        "cache_dir": "modelscope_cache",
        "chunk_size": "asr_chunk_size",
        "enabled_speaker": "speaker_enabled",
    }
    for old, new in aliases.items():
        if old in merged and new not in merged:
            merged[new] = merged.pop(old)

    valid = {f.name for f in VoiceInputConfig.__dataclass_fields__.values()}
    kwargs = {k: v for k, v in merged.items() if k in valid}
    cfg = VoiceInputConfig(**kwargs)
    cfg.resolve_modelscope_cache().mkdir(parents=True, exist_ok=True)
    cfg.resolve_profile_path().parent.mkdir(parents=True, exist_ok=True)
    return cfg
