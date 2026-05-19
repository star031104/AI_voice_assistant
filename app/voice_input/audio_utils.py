from __future__ import annotations

import math
from pathlib import Path
from typing import Iterable

import numpy as np
import soundfile as sf
from scipy.signal import resample_poly


def rms_energy(audio: np.ndarray) -> float:
    if audio.size == 0:
        return 0.0
    audio = audio.astype(np.float32, copy=False)
    return float(np.sqrt(np.mean(np.square(audio))))


def normalize_float_audio(audio: np.ndarray) -> np.ndarray:
    audio = np.asarray(audio)
    if audio.ndim > 1:
        audio = audio.mean(axis=1)
    if audio.dtype == np.int16:
        return (audio.astype(np.float32) / 32768.0).clip(-1.0, 1.0)
    if np.issubdtype(audio.dtype, np.integer):
        info = np.iinfo(audio.dtype)
        denom = max(abs(info.min), info.max)
        return (audio.astype(np.float32) / float(denom)).clip(-1.0, 1.0)
    return audio.astype(np.float32).clip(-1.0, 1.0)


def to_int16_pcm(audio: np.ndarray) -> np.ndarray:
    audio = normalize_float_audio(audio)
    return (np.clip(audio, -1.0, 1.0) * 32767).astype(np.int16)


def ensure_sample_rate(audio: np.ndarray, source_sr: int, target_sr: int = 16000) -> np.ndarray:
    audio = normalize_float_audio(audio)
    if int(source_sr) == int(target_sr):
        return audio.astype(np.float32, copy=False)
    gcd = math.gcd(int(source_sr), int(target_sr))
    return resample_poly(audio, int(target_sr) // gcd, int(source_sr) // gcd).astype(np.float32)


def load_audio_16k(path: str | Path, target_sr: int = 16000) -> np.ndarray:
    audio, sr = sf.read(str(path), always_2d=False)
    return ensure_sample_rate(audio, int(sr), target_sr)


def save_wav(path: str | Path, audio: np.ndarray, sample_rate: int = 16000) -> None:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    sf.write(str(path), normalize_float_audio(audio), sample_rate)


def concat_blocks(blocks: Iterable[np.ndarray]) -> np.ndarray:
    items = [normalize_float_audio(x) for x in blocks if x is not None and np.asarray(x).size > 0]
    if not items:
        return np.zeros((0,), dtype=np.float32)
    return np.concatenate(items).astype(np.float32)


def trim_silence_edges(audio: np.ndarray, threshold: float = 0.003, frame_size: int = 400, hop: int = 160, pad: int = 1600) -> np.ndarray:
    audio = normalize_float_audio(audio)
    if len(audio) < frame_size:
        return audio
    energies = []
    positions = []
    for start in range(0, max(1, len(audio) - frame_size + 1), hop):
        frame = audio[start:start + frame_size]
        energies.append(rms_energy(frame))
        positions.append(start)
    active = [pos for pos, e in zip(positions, energies) if e >= threshold]
    if not active:
        return audio
    begin = max(0, active[0] - pad)
    end = min(len(audio), active[-1] + frame_size + pad)
    return audio[begin:end]
