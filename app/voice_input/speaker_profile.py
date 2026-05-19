from __future__ import annotations

from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Any, Iterable, List
import json
import time
import uuid

import numpy as np

from app.voice_input.speaker_embedding import cosine, l2_normalize


@dataclass
class SpeakerScore:
    accepted: bool
    score: float
    score_base: float
    score_adaptive: float
    reason: str = ""


@dataclass
class EnrollmentCheck:
    ok: bool
    accepted_indices: list[int]
    rejected_indices: list[int]
    mean_similarity: float
    min_similarity: float
    reason: str = ""


@dataclass
class SpeakerEntry:
    """声纹画像中的一条 embedding 记录。"""

    entry_id: str
    kind: str  # base / adaptive
    created_at: float
    enabled: bool = True
    score: float = 0.0
    score_base: float = 0.0
    score_adaptive: float = 0.0
    energy: float = 0.0
    duration_ms: float = 0.0
    note: str = ""

    def to_dict(self, *, index: int | None = None) -> dict[str, Any]:
        data = asdict(self)
        if index is not None:
            data["index"] = index
        data["created_at_text"] = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(float(self.created_at or 0.0)))
        return data


@dataclass
class ProfileDeleteResult:
    kind: str
    removed_ids: list[str]
    missing: list[str]
    remaining: int
    reason: str = ""


def _now_id(prefix: str) -> str:
    return f"{prefix}_{int(time.time() * 1000)}_{uuid.uuid4().hex[:8]}"


def _as_str_array(values: Iterable[Any], fallback_prefix: str, count: int) -> np.ndarray:
    vals = list(values) if values is not None else []
    if len(vals) < count:
        vals.extend([f"{fallback_prefix}_{i + 1:03d}" for i in range(len(vals), count)])
    return np.asarray([str(x) for x in vals[:count]], dtype="U128")


def _as_float_array(values: Iterable[Any] | None, count: int, default: float = 0.0) -> np.ndarray:
    if values is None:
        return np.full((count,), float(default), dtype=np.float64)
    arr = np.asarray(values, dtype=np.float64).reshape(-1)
    if arr.size < count:
        arr = np.concatenate([arr, np.full((count - arr.size,), float(default), dtype=np.float64)])
    return arr[:count]


def _as_bool_array(values: Iterable[Any] | None, count: int, default: bool = True) -> np.ndarray:
    if values is None:
        return np.full((count,), bool(default), dtype=bool)
    arr = np.asarray(values, dtype=bool).reshape(-1)
    if arr.size < count:
        arr = np.concatenate([arr, np.full((count - arr.size,), bool(default), dtype=bool)])
    return arr[:count]


def _empty_embeddings(dim: int = 0) -> np.ndarray:
    return np.zeros((0, int(dim)), dtype=np.float32)


def _stack_or_empty(items: list[np.ndarray], dim: int = 0) -> np.ndarray:
    if not items:
        return _empty_embeddings(dim)
    return np.stack([l2_normalize(x) for x in items]).astype(np.float32)


def check_enrollment_consistency(
    embeddings: List[np.ndarray],
    *,
    min_count: int = 3,
    outlier_margin: float = 0.16,
    min_mean_similarity: float = 0.18,
) -> EnrollmentCheck:
    """检查注册样本是否一致，避免初始 base 被异常样本污染。"""
    if len(embeddings) < min_count:
        return EnrollmentCheck(False, [], list(range(len(embeddings))), 0.0, 0.0, "not_enough_segments")
    embs = np.stack([l2_normalize(x) for x in embeddings]).astype(np.float32)
    sim_matrix = embs @ embs.T
    per_item = []
    for i in range(len(embs)):
        others = [float(sim_matrix[i, j]) for j in range(len(embs)) if j != i]
        per_item.append(float(np.mean(others)) if others else 0.0)
    median = float(np.median(per_item))
    floor = max(float(min_mean_similarity), median - float(outlier_margin))
    accepted = [i for i, s in enumerate(per_item) if s >= floor]
    rejected = [i for i in range(len(embs)) if i not in accepted]
    pairwise = [sim_matrix[i, j] for i in range(len(embs)) for j in range(i + 1, len(embs))]
    mean_sim = float(np.mean(pairwise)) if pairwise else 0.0
    min_sim = float(np.min(pairwise)) if pairwise else 0.0
    if len(accepted) < min_count:
        return EnrollmentCheck(False, accepted, rejected, mean_sim, min_sim, "too_many_inconsistent_segments")
    return EnrollmentCheck(True, accepted, rejected, mean_sim, min_sim, "ok")


class IncrementalSpeakerProfile:
    """只保存 embedding 的增量声纹画像。

    v3 设计目标：
    - 不保存历史音频，只保存 base / adaptive embedding；
    - base_entries 是首次注册声纹，默认不变；
    - adaptive_entries 是高置信在线样本，可格式化查看、导出、删除；
    - 删除某条 entry 后会自动重建 centroid；
    - adaptive 更新有 base_guard / drift_guard，避免声纹漂移。
    """

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.base_embeddings: np.ndarray | None = None
        self.base_centroid: np.ndarray | None = None
        self.adaptive_centroid: np.ndarray | None = None
        self.adaptive_embeddings: np.ndarray | None = None

        self.base_entry_ids: np.ndarray = np.asarray([], dtype="U128")
        self.base_entry_created_at: np.ndarray = np.asarray([], dtype=np.float64)
        self.base_entry_enabled: np.ndarray = np.asarray([], dtype=bool)
        self.base_entry_energy: np.ndarray = np.asarray([], dtype=np.float64)
        self.base_entry_duration_ms: np.ndarray = np.asarray([], dtype=np.float64)
        self.base_entry_notes: np.ndarray = np.asarray([], dtype="U256")

        self.adaptive_entry_ids: np.ndarray = np.asarray([], dtype="U128")
        self.adaptive_entry_created_at: np.ndarray = np.asarray([], dtype=np.float64)
        self.adaptive_entry_enabled: np.ndarray = np.asarray([], dtype=bool)
        self.adaptive_entry_score: np.ndarray = np.asarray([], dtype=np.float64)
        self.adaptive_entry_score_base: np.ndarray = np.asarray([], dtype=np.float64)
        self.adaptive_entry_score_adaptive: np.ndarray = np.asarray([], dtype=np.float64)
        self.adaptive_entry_energy: np.ndarray = np.asarray([], dtype=np.float64)
        self.adaptive_entry_duration_ms: np.ndarray = np.asarray([], dtype=np.float64)
        self.adaptive_entry_notes: np.ndarray = np.asarray([], dtype="U256")

        self.accept_threshold: float = 0.64
        self.update_threshold: float = 0.74
        self.base_guard_threshold: float = 0.55
        self.update_count: int = 0
        self.created_at: float = time.time()
        self.updated_at: float = time.time()
        self.last_update_ts: float = 0.0
        self.embedding_backend: str = "unknown"
        self.embedding_dim: int = 0
        self.profile_version: int = 3
        self.max_adaptive_weight: float = 0.45
        self.base_anchor_weight: float = 6.0
        self.adaptive_frozen: bool = False
        self.adaptive_decay_half_life_days: float = 14.0

    @property
    def exists(self) -> bool:
        return self.path.exists()

    @property
    def ready(self) -> bool:
        return self.base_centroid is not None and self.adaptive_centroid is not None

    @property
    def active_base_count(self) -> int:
        return int(np.sum(self.base_entry_enabled)) if self.base_entry_enabled is not None else 0

    @property
    def active_adaptive_count(self) -> int:
        return int(np.sum(self.adaptive_entry_enabled)) if self.adaptive_entry_enabled is not None else 0

    def _npz_get(self, data, key: str, default=None):
        try:
            if key in data.files:
                return data[key]
        except Exception:
            pass
        return default

    def load(self) -> bool:
        if not self.path.exists():
            return False
        data = np.load(str(self.path), allow_pickle=True)
        self.base_embeddings = self._npz_get(data, "base_embeddings", _empty_embeddings()).astype(np.float32)
        self.base_centroid = self._npz_get(data, "base_centroid", None)
        if self.base_centroid is not None:
            self.base_centroid = self.base_centroid.astype(np.float32)
        self.adaptive_centroid = self._npz_get(data, "adaptive_centroid", None)
        if self.adaptive_centroid is not None:
            self.adaptive_centroid = self.adaptive_centroid.astype(np.float32)
        self.adaptive_embeddings = self._npz_get(data, "adaptive_embeddings", _empty_embeddings(self.base_embeddings.shape[1] if self.base_embeddings.ndim == 2 and self.base_embeddings.size else 0)).astype(np.float32)

        b_count = int(self.base_embeddings.shape[0]) if self.base_embeddings is not None and self.base_embeddings.ndim == 2 else 0
        a_count = int(self.adaptive_embeddings.shape[0]) if self.adaptive_embeddings is not None and self.adaptive_embeddings.ndim == 2 else 0
        self.base_entry_ids = _as_str_array(self._npz_get(data, "base_entry_ids", []), "base", b_count)
        self.base_entry_created_at = _as_float_array(self._npz_get(data, "base_entry_created_at", None), b_count, float(self._npz_get(data, "created_at", time.time())))
        self.base_entry_enabled = _as_bool_array(self._npz_get(data, "base_entry_enabled", None), b_count, True)
        self.base_entry_energy = _as_float_array(self._npz_get(data, "base_entry_energy", None), b_count, 0.0)
        self.base_entry_duration_ms = _as_float_array(self._npz_get(data, "base_entry_duration_ms", None), b_count, 0.0)
        self.base_entry_notes = _as_str_array(self._npz_get(data, "base_entry_notes", []), "", b_count)

        self.adaptive_entry_ids = _as_str_array(self._npz_get(data, "adaptive_entry_ids", []), "adaptive", a_count)
        self.adaptive_entry_created_at = _as_float_array(self._npz_get(data, "adaptive_entry_created_at", None), a_count, float(self._npz_get(data, "updated_at", time.time())))
        self.adaptive_entry_enabled = _as_bool_array(self._npz_get(data, "adaptive_entry_enabled", None), a_count, True)
        self.adaptive_entry_score = _as_float_array(self._npz_get(data, "adaptive_entry_score", None), a_count, 0.0)
        self.adaptive_entry_score_base = _as_float_array(self._npz_get(data, "adaptive_entry_score_base", None), a_count, 0.0)
        self.adaptive_entry_score_adaptive = _as_float_array(self._npz_get(data, "adaptive_entry_score_adaptive", None), a_count, 0.0)
        self.adaptive_entry_energy = _as_float_array(self._npz_get(data, "adaptive_entry_energy", None), a_count, 0.0)
        self.adaptive_entry_duration_ms = _as_float_array(self._npz_get(data, "adaptive_entry_duration_ms", None), a_count, 0.0)
        self.adaptive_entry_notes = _as_str_array(self._npz_get(data, "adaptive_entry_notes", []), "", a_count)

        self.accept_threshold = float(self._npz_get(data, "accept_threshold", self.accept_threshold))
        self.update_threshold = float(self._npz_get(data, "update_threshold", self.update_threshold))
        self.base_guard_threshold = float(self._npz_get(data, "base_guard_threshold", self.base_guard_threshold))
        self.update_count = int(self._npz_get(data, "update_count", 0))
        self.created_at = float(self._npz_get(data, "created_at", time.time()))
        self.updated_at = float(self._npz_get(data, "updated_at", time.time()))
        self.last_update_ts = float(self._npz_get(data, "last_update_ts", 0.0))
        self.embedding_backend = str(self._npz_get(data, "embedding_backend", "unknown"))
        self.embedding_dim = int(self._npz_get(data, "embedding_dim", self.base_embeddings.shape[1] if b_count else 0))
        self.profile_version = int(self._npz_get(data, "profile_version", 1))
        self.max_adaptive_weight = float(self._npz_get(data, "max_adaptive_weight", self.max_adaptive_weight))
        self.base_anchor_weight = float(self._npz_get(data, "base_anchor_weight", self.base_anchor_weight))
        self.adaptive_frozen = bool(self._npz_get(data, "adaptive_frozen", self.adaptive_frozen))
        self.adaptive_decay_half_life_days = float(self._npz_get(data, "adaptive_decay_half_life_days", self.adaptive_decay_half_life_days))

        # 兼容旧版 profile：v2 只有 adaptive_centroid，没有 adaptive 条目。
        # 如果旧画像已经有增量更新，就把旧 adaptive_centroid 迁移成一条可查看/可删除的增量条目。
        if a_count == 0 and self.adaptive_centroid is not None and self.base_centroid is not None and int(self.update_count) > 0:
            migrated = l2_normalize(self.adaptive_centroid).astype(np.float32)
            if cosine(migrated, self.base_centroid) < 0.999:
                self.adaptive_embeddings = migrated.reshape(1, -1)
                self.adaptive_entry_ids = np.asarray([_now_id("adaptive_migrated")], dtype="U128")
                self.adaptive_entry_created_at = np.asarray([self.updated_at], dtype=np.float64)
                self.adaptive_entry_enabled = np.asarray([True], dtype=bool)
                self.adaptive_entry_score = np.asarray([0.0], dtype=np.float64)
                self.adaptive_entry_score_base = np.asarray([cosine(migrated, self.base_centroid)], dtype=np.float64)
                self.adaptive_entry_score_adaptive = np.asarray([1.0], dtype=np.float64)
                self.adaptive_entry_energy = np.asarray([0.0], dtype=np.float64)
                self.adaptive_entry_duration_ms = np.asarray([0.0], dtype=np.float64)
                self.adaptive_entry_notes = np.asarray(["migrated_from_v2_adaptive_centroid"], dtype="U256")

        # 兼容旧版 profile：没有条目元数据也能加载，并统一升级成 v3。
        self.rebuild_centroids(save=False)
        self.profile_version = 3
        return True

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        np.savez_compressed(
            str(self.path),
            base_embeddings=np.asarray(self.base_embeddings, dtype=np.float32),
            base_centroid=np.asarray(self.base_centroid, dtype=np.float32),
            adaptive_centroid=np.asarray(self.adaptive_centroid, dtype=np.float32),
            adaptive_embeddings=np.asarray(self.adaptive_embeddings, dtype=np.float32),
            base_entry_ids=np.asarray(self.base_entry_ids, dtype="U128"),
            base_entry_created_at=np.asarray(self.base_entry_created_at, dtype=np.float64),
            base_entry_enabled=np.asarray(self.base_entry_enabled, dtype=bool),
            base_entry_energy=np.asarray(self.base_entry_energy, dtype=np.float64),
            base_entry_duration_ms=np.asarray(self.base_entry_duration_ms, dtype=np.float64),
            base_entry_notes=np.asarray(self.base_entry_notes, dtype="U256"),
            adaptive_entry_ids=np.asarray(self.adaptive_entry_ids, dtype="U128"),
            adaptive_entry_created_at=np.asarray(self.adaptive_entry_created_at, dtype=np.float64),
            adaptive_entry_enabled=np.asarray(self.adaptive_entry_enabled, dtype=bool),
            adaptive_entry_score=np.asarray(self.adaptive_entry_score, dtype=np.float64),
            adaptive_entry_score_base=np.asarray(self.adaptive_entry_score_base, dtype=np.float64),
            adaptive_entry_score_adaptive=np.asarray(self.adaptive_entry_score_adaptive, dtype=np.float64),
            adaptive_entry_energy=np.asarray(self.adaptive_entry_energy, dtype=np.float64),
            adaptive_entry_duration_ms=np.asarray(self.adaptive_entry_duration_ms, dtype=np.float64),
            adaptive_entry_notes=np.asarray(self.adaptive_entry_notes, dtype="U256"),
            accept_threshold=np.float32(self.accept_threshold),
            update_threshold=np.float32(self.update_threshold),
            base_guard_threshold=np.float32(self.base_guard_threshold),
            update_count=np.int32(self.update_count),
            created_at=np.float64(self.created_at),
            updated_at=np.float64(self.updated_at),
            last_update_ts=np.float64(self.last_update_ts),
            embedding_backend=np.asarray(self.embedding_backend),
            embedding_dim=np.int32(self.embedding_dim),
            profile_version=np.int32(self.profile_version),
            max_adaptive_weight=np.float32(self.max_adaptive_weight),
            base_anchor_weight=np.float32(self.base_anchor_weight),
            adaptive_frozen=np.asarray(self.adaptive_frozen, dtype=bool),
            adaptive_decay_half_life_days=np.float32(self.adaptive_decay_half_life_days),
        )

    def initialize(
        self,
        embeddings: List[np.ndarray],
        *,
        accept_threshold: float = 0.0,
        update_threshold: float = 0.0,
        base_guard_threshold: float = 0.0,
        embedding_backend: str = "unknown",
        qualities: list[Any] | None = None,
        notes: list[str] | None = None,
    ) -> None:
        if len(embeddings) < 2:
            raise ValueError("至少需要 2 段注册语音，建议 5 段。")
        embs = np.stack([l2_normalize(x) for x in embeddings]).astype(np.float32)
        centroid = l2_normalize(embs.mean(axis=0))
        sims = [cosine(embs[i], embs[j]) for i in range(len(embs)) for j in range(i + 1, len(embs))]
        mean_sim = float(np.mean(sims)) if sims else 0.72
        self.accept_threshold = float(accept_threshold or max(0.35, min(0.78, mean_sim - 0.12)))
        self.update_threshold = float(update_threshold or max(self.accept_threshold + 0.07, min(0.88, mean_sim - 0.04)))
        self.base_guard_threshold = float(base_guard_threshold or max(0.28, self.accept_threshold - 0.10))
        self.base_embeddings = embs
        self.adaptive_embeddings = _empty_embeddings(embs.shape[1])
        self.base_centroid = centroid.astype(np.float32)
        self.adaptive_centroid = centroid.astype(np.float32).copy()
        self.update_count = 0
        self.created_at = time.time()
        self.updated_at = self.created_at
        self.last_update_ts = 0.0
        self.embedding_backend = str(embedding_backend or "unknown")
        self.embedding_dim = int(embs.shape[1])
        self.profile_version = 3
        self.base_entry_ids = np.asarray([_now_id("base") for _ in range(len(embs))], dtype="U128")
        self.base_entry_created_at = np.asarray([self.created_at for _ in range(len(embs))], dtype=np.float64)
        self.base_entry_enabled = np.ones((len(embs),), dtype=bool)
        self.base_entry_energy = np.asarray([float(getattr(q, "energy", 0.0)) for q in (qualities or [])] + [0.0] * len(embs), dtype=np.float64)[:len(embs)]
        self.base_entry_duration_ms = np.asarray([float(getattr(q, "duration_ms", 0.0)) for q in (qualities or [])] + [0.0] * len(embs), dtype=np.float64)[:len(embs)]
        self.base_entry_notes = np.asarray((notes or [f"enroll_{i + 1}" for i in range(len(embs))])[:len(embs)], dtype="U256")
        self.adaptive_entry_ids = np.asarray([], dtype="U128")
        self.adaptive_entry_created_at = np.asarray([], dtype=np.float64)
        self.adaptive_entry_enabled = np.asarray([], dtype=bool)
        self.adaptive_entry_score = np.asarray([], dtype=np.float64)
        self.adaptive_entry_score_base = np.asarray([], dtype=np.float64)
        self.adaptive_entry_score_adaptive = np.asarray([], dtype=np.float64)
        self.adaptive_entry_energy = np.asarray([], dtype=np.float64)
        self.adaptive_entry_duration_ms = np.asarray([], dtype=np.float64)
        self.adaptive_entry_notes = np.asarray([], dtype="U256")
        self.save()

    def _active_base_embeddings(self) -> np.ndarray:
        if self.base_embeddings is None or self.base_embeddings.size == 0:
            return _empty_embeddings(self.embedding_dim)
        mask = np.asarray(self.base_entry_enabled, dtype=bool)
        return self.base_embeddings[mask]

    def _active_adaptive_embeddings(self) -> np.ndarray:
        if self.adaptive_embeddings is None or self.adaptive_embeddings.size == 0:
            return _empty_embeddings(self.embedding_dim)
        mask = np.asarray(self.adaptive_entry_enabled, dtype=bool)
        return self.adaptive_embeddings[mask]

    def rebuild_centroids(self, *, save: bool = True) -> None:
        base = self._active_base_embeddings()
        if base.shape[0] <= 0:
            raise ValueError("没有可用的 base 声纹条目，无法重建声纹画像。")
        self.base_centroid = l2_normalize(base.mean(axis=0)).astype(np.float32)
        adaptive = self._active_adaptive_embeddings()
        if adaptive.shape[0] <= 0:
            self.adaptive_centroid = self.base_centroid.copy()
        else:
            # 时间衰减权重：越新的高置信样本越能代表当前麦克风/嗓音状态。
            mask = np.asarray(self.adaptive_entry_enabled, dtype=bool)
            created = np.asarray(self.adaptive_entry_created_at, dtype=np.float64)[mask]
            scores = np.asarray(self.adaptive_entry_score, dtype=np.float64)[mask]
            now = time.time()
            half_life_seconds = max(1.0, float(self.adaptive_decay_half_life_days) * 86400.0)
            age_seconds = np.maximum(0.0, now - created)
            time_weights = np.power(0.5, age_seconds / half_life_seconds)
            score_weights = np.clip(scores, 0.05, 1.0)
            weights = (time_weights * score_weights).astype(np.float64)
            if weights.size != adaptive.shape[0] or float(np.sum(weights)) <= 1e-9:
                adaptive_centroid = l2_normalize(adaptive.mean(axis=0))
            else:
                weights = weights / float(np.sum(weights))
                adaptive_centroid = l2_normalize(np.sum(adaptive * weights.reshape(-1, 1), axis=0))
            adaptive_strength = float(np.sum(time_weights)) if time_weights.size else float(adaptive.shape[0])
            weight = min(float(self.max_adaptive_weight), adaptive_strength / (adaptive_strength + float(self.base_anchor_weight)))
            self.adaptive_centroid = l2_normalize((1.0 - weight) * self.base_centroid + weight * adaptive_centroid).astype(np.float32)
        self.updated_at = time.time()
        if save:
            self.save()

    def score_embedding(self, embedding: np.ndarray) -> SpeakerScore:
        if not self.ready:
            return SpeakerScore(False, 0.0, 0.0, 0.0, "profile_not_ready")
        emb = l2_normalize(embedding)
        score_base = cosine(emb, self.base_centroid)
        score_adaptive = cosine(emb, self.adaptive_centroid)
        score = max(score_base, score_adaptive)
        accepted = bool(score >= self.accept_threshold and score_base >= self.base_guard_threshold)
        reason = "accepted" if accepted else "below_threshold"
        return SpeakerScore(accepted, score, score_base, score_adaptive, reason)

    def _append_adaptive_entry(self, embedding: np.ndarray, score: SpeakerScore, *, energy: float = 0.0, duration_ms: float = 0.0, note: str = "online_high_confidence") -> str:
        emb = l2_normalize(embedding).astype(np.float32)
        if self.adaptive_embeddings is None or self.adaptive_embeddings.size == 0:
            self.adaptive_embeddings = emb.reshape(1, -1)
        else:
            self.adaptive_embeddings = np.vstack([self.adaptive_embeddings, emb.reshape(1, -1)]).astype(np.float32)
        entry_id = _now_id("adaptive")
        self.adaptive_entry_ids = np.append(self.adaptive_entry_ids, np.asarray([entry_id], dtype="U128"))
        self.adaptive_entry_created_at = np.append(self.adaptive_entry_created_at, np.asarray([time.time()], dtype=np.float64))
        self.adaptive_entry_enabled = np.append(self.adaptive_entry_enabled, np.asarray([True], dtype=bool))
        self.adaptive_entry_score = np.append(self.adaptive_entry_score, np.asarray([score.score], dtype=np.float64))
        self.adaptive_entry_score_base = np.append(self.adaptive_entry_score_base, np.asarray([score.score_base], dtype=np.float64))
        self.adaptive_entry_score_adaptive = np.append(self.adaptive_entry_score_adaptive, np.asarray([score.score_adaptive], dtype=np.float64))
        self.adaptive_entry_energy = np.append(self.adaptive_entry_energy, np.asarray([float(energy)], dtype=np.float64))
        self.adaptive_entry_duration_ms = np.append(self.adaptive_entry_duration_ms, np.asarray([float(duration_ms)], dtype=np.float64))
        self.adaptive_entry_notes = np.append(self.adaptive_entry_notes, np.asarray([str(note or "")], dtype="U256"))
        return entry_id

    def _prune_adaptive_entries(self, max_entries: int) -> None:
        max_entries = int(max_entries)
        if max_entries <= 0 or self.adaptive_embeddings is None:
            return
        count = int(self.adaptive_embeddings.shape[0])
        if count <= max_entries:
            return
        # 优先保留 enabled 且分数高、时间新的样本。
        indices = list(range(count))
        indices.sort(key=lambda i: (bool(self.adaptive_entry_enabled[i]), float(self.adaptive_entry_score[i]), float(self.adaptive_entry_created_at[i])), reverse=True)
        keep = sorted(indices[:max_entries])
        self._filter_adaptive_indices(keep)

    def _filter_adaptive_indices(self, keep: list[int]) -> None:
        keep_arr = np.asarray(keep, dtype=int)
        self.adaptive_embeddings = self.adaptive_embeddings[keep_arr] if self.adaptive_embeddings is not None and self.adaptive_embeddings.size else self.adaptive_embeddings
        self.adaptive_entry_ids = self.adaptive_entry_ids[keep_arr]
        self.adaptive_entry_created_at = self.adaptive_entry_created_at[keep_arr]
        self.adaptive_entry_enabled = self.adaptive_entry_enabled[keep_arr]
        self.adaptive_entry_score = self.adaptive_entry_score[keep_arr]
        self.adaptive_entry_score_base = self.adaptive_entry_score_base[keep_arr]
        self.adaptive_entry_score_adaptive = self.adaptive_entry_score_adaptive[keep_arr]
        self.adaptive_entry_energy = self.adaptive_entry_energy[keep_arr]
        self.adaptive_entry_duration_ms = self.adaptive_entry_duration_ms[keep_arr]
        self.adaptive_entry_notes = self.adaptive_entry_notes[keep_arr]

    def maybe_update(
        self,
        embedding: np.ndarray,
        score: SpeakerScore,
        *,
        alpha: float = 0.035,  # 保留参数兼容旧调用；v3 使用 memory bank 重建 centroid。
        update_threshold: float | None = None,
        base_guard_threshold: float | None = None,
        drift_guard: float = 0.58,
        max_updates: int = 500,
        min_interval_seconds: float = 8.0,
        max_adaptive_entries: int = 80,
        duplicate_threshold: float = 0.985,
        energy: float = 0.0,
        duration_ms: float = 0.0,
    ) -> bool:
        if not self.ready or not score.accepted:
            return False
        if self.adaptive_frozen:
            return False
        now = time.time()
        if self.update_count >= int(max_updates):
            return False
        if now - self.last_update_ts < float(min_interval_seconds):
            return False
        update_thr = float(update_threshold or self.update_threshold)
        base_guard = float(base_guard_threshold or self.base_guard_threshold)
        if score.score < update_thr or score.score_base < base_guard:
            return False
        emb = l2_normalize(embedding)
        # 避免大量保存几乎一样的 embedding；声纹画像需要覆盖变化，而不是重复样本。
        adaptive = self._active_adaptive_embeddings()
        if adaptive.shape[0] > 0 and float(np.max(adaptive @ emb)) >= float(duplicate_threshold):
            return False
        old_adaptive = self.adaptive_embeddings.copy() if self.adaptive_embeddings is not None else _empty_embeddings(len(emb))
        old_meta = (
            self.adaptive_entry_ids.copy(), self.adaptive_entry_created_at.copy(), self.adaptive_entry_enabled.copy(),
            self.adaptive_entry_score.copy(), self.adaptive_entry_score_base.copy(), self.adaptive_entry_score_adaptive.copy(),
            self.adaptive_entry_energy.copy(), self.adaptive_entry_duration_ms.copy(), self.adaptive_entry_notes.copy(),
        )
        self._append_adaptive_entry(emb, score, energy=energy, duration_ms=duration_ms)
        self._prune_adaptive_entries(max_adaptive_entries)
        self.rebuild_centroids(save=False)
        if cosine(self.adaptive_centroid, self.base_centroid) < float(drift_guard):
            self.adaptive_embeddings = old_adaptive
            (
                self.adaptive_entry_ids, self.adaptive_entry_created_at, self.adaptive_entry_enabled,
                self.adaptive_entry_score, self.adaptive_entry_score_base, self.adaptive_entry_score_adaptive,
                self.adaptive_entry_energy, self.adaptive_entry_duration_ms, self.adaptive_entry_notes,
            ) = old_meta
            self.rebuild_centroids(save=False)
            return False
        self.update_count += 1
        self.last_update_ts = now
        self.updated_at = now
        self.save()
        return True

    def list_entries(self, kind: str = "all") -> list[SpeakerEntry]:
        kind = str(kind or "all").lower()
        entries: list[SpeakerEntry] = []
        if kind in {"all", "base"}:
            for i, entry_id in enumerate(self.base_entry_ids):
                entries.append(SpeakerEntry(
                    entry_id=str(entry_id), kind="base", created_at=float(self.base_entry_created_at[i]),
                    enabled=bool(self.base_entry_enabled[i]), energy=float(self.base_entry_energy[i]),
                    duration_ms=float(self.base_entry_duration_ms[i]), note=str(self.base_entry_notes[i]),
                ))
        if kind in {"all", "adaptive", "incremental"}:
            for i, entry_id in enumerate(self.adaptive_entry_ids):
                entries.append(SpeakerEntry(
                    entry_id=str(entry_id), kind="adaptive", created_at=float(self.adaptive_entry_created_at[i]),
                    enabled=bool(self.adaptive_entry_enabled[i]), score=float(self.adaptive_entry_score[i]),
                    score_base=float(self.adaptive_entry_score_base[i]), score_adaptive=float(self.adaptive_entry_score_adaptive[i]),
                    energy=float(self.adaptive_entry_energy[i]), duration_ms=float(self.adaptive_entry_duration_ms[i]),
                    note=str(self.adaptive_entry_notes[i]),
                ))
        return entries

    def _resolve_indices(self, kind: str, identifiers: Iterable[str | int]) -> tuple[list[int], list[str]]:
        kind = str(kind).lower()
        ids = self.base_entry_ids if kind == "base" else self.adaptive_entry_ids
        count = len(ids)
        found: list[int] = []
        missing: list[str] = []
        for raw in identifiers:
            token = str(raw).strip()
            idx = None
            if token.isdigit():
                n = int(token)
                if 1 <= n <= count:
                    idx = n - 1
                elif 0 <= n < count:
                    idx = n
            if idx is None:
                matches = [i for i, entry_id in enumerate(ids) if str(entry_id) == token or str(entry_id).startswith(token)]
                if len(matches) == 1:
                    idx = matches[0]
            if idx is None:
                missing.append(token)
            elif idx not in found:
                found.append(idx)
        return sorted(found), missing

    def delete_entries(self, kind: str, identifiers: Iterable[str | int]) -> ProfileDeleteResult:
        kind = str(kind or "").lower()
        if kind not in {"base", "adaptive"}:
            raise ValueError("kind 必须是 base 或 adaptive")
        indices, missing = self._resolve_indices(kind, identifiers)
        if not indices:
            return ProfileDeleteResult(kind, [], missing, self.active_base_count if kind == "base" else self.active_adaptive_count, "nothing_to_delete")
        removed_ids: list[str] = []
        if kind == "base":
            if len(self.base_entry_ids) - len(indices) < 2:
                raise ValueError("base 声纹至少保留 2 条，避免画像失效。需要重录请使用 reset/force-enroll。")
            keep = [i for i in range(len(self.base_entry_ids)) if i not in set(indices)]
            removed_ids = [str(self.base_entry_ids[i]) for i in indices]
            keep_arr = np.asarray(keep, dtype=int)
            self.base_embeddings = self.base_embeddings[keep_arr]
            self.base_entry_ids = self.base_entry_ids[keep_arr]
            self.base_entry_created_at = self.base_entry_created_at[keep_arr]
            self.base_entry_enabled = self.base_entry_enabled[keep_arr]
            self.base_entry_energy = self.base_entry_energy[keep_arr]
            self.base_entry_duration_ms = self.base_entry_duration_ms[keep_arr]
            self.base_entry_notes = self.base_entry_notes[keep_arr]
        else:
            keep = [i for i in range(len(self.adaptive_entry_ids)) if i not in set(indices)]
            removed_ids = [str(self.adaptive_entry_ids[i]) for i in indices]
            self._filter_adaptive_indices(keep)
        self.rebuild_centroids(save=True)
        return ProfileDeleteResult(kind, removed_ids, missing, self.active_base_count if kind == "base" else self.active_adaptive_count, "ok")

    def reset_adaptive(self) -> int:
        count = int(self.adaptive_embeddings.shape[0]) if self.adaptive_embeddings is not None and self.adaptive_embeddings.ndim == 2 else 0
        self.adaptive_embeddings = _empty_embeddings(self.embedding_dim)
        self.adaptive_entry_ids = np.asarray([], dtype="U128")
        self.adaptive_entry_created_at = np.asarray([], dtype=np.float64)
        self.adaptive_entry_enabled = np.asarray([], dtype=bool)
        self.adaptive_entry_score = np.asarray([], dtype=np.float64)
        self.adaptive_entry_score_base = np.asarray([], dtype=np.float64)
        self.adaptive_entry_score_adaptive = np.asarray([], dtype=np.float64)
        self.adaptive_entry_energy = np.asarray([], dtype=np.float64)
        self.adaptive_entry_duration_ms = np.asarray([], dtype=np.float64)
        self.adaptive_entry_notes = np.asarray([], dtype="U256")
        self.rebuild_centroids(save=True)
        return count


    def set_adaptive_frozen(self, frozen: bool, *, save: bool = True) -> None:
        self.adaptive_frozen = bool(frozen)
        self.updated_at = time.time()
        if save:
            self.save()

    def set_adaptive_decay_half_life_days(self, days: float, *, save: bool = True) -> None:
        self.adaptive_decay_half_life_days = max(0.1, float(days))
        self.rebuild_centroids(save=save)

    def to_dict(self, *, include_vectors: bool = False, section: str = "all") -> dict[str, Any]:
        section = str(section or "all").lower()
        data: dict[str, Any] = {
            "profile_path": str(self.path),
            "profile_version": self.profile_version,
            "embedding_backend": self.embedding_backend,
            "embedding_dim": self.embedding_dim,
            "created_at": self.created_at,
            "created_at_text": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(self.created_at)),
            "updated_at": self.updated_at,
            "updated_at_text": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(self.updated_at)),
            "thresholds": {
                "accept_threshold": self.accept_threshold,
                "update_threshold": self.update_threshold,
                "base_guard_threshold": self.base_guard_threshold,
            },
            "counts": {
                "base_total": int(len(self.base_entry_ids)),
                "base_active": self.active_base_count,
                "adaptive_total": int(len(self.adaptive_entry_ids)),
                "adaptive_active": self.active_adaptive_count,
                "update_count": self.update_count,
            },
            "drift": {
                "adaptive_to_base": cosine(self.adaptive_centroid, self.base_centroid) if self.ready else 0.0,
                "max_adaptive_weight": self.max_adaptive_weight,
                "base_anchor_weight": self.base_anchor_weight,
                "adaptive_frozen": self.adaptive_frozen,
                "adaptive_decay_half_life_days": self.adaptive_decay_half_life_days,
            },
        }
        if section in {"all", "base"}:
            base_entries = [entry.to_dict(index=i + 1) for i, entry in enumerate(self.list_entries("base"))]
            if include_vectors and self.base_embeddings is not None:
                for item, vec in zip(base_entries, self.base_embeddings):
                    item["embedding"] = [float(x) for x in vec]
            data["base_entries"] = base_entries
        if section in {"all", "adaptive", "incremental"}:
            adaptive_entries = [entry.to_dict(index=i + 1) for i, entry in enumerate(self.list_entries("adaptive"))]
            if include_vectors and self.adaptive_embeddings is not None:
                for item, vec in zip(adaptive_entries, self.adaptive_embeddings):
                    item["embedding"] = [float(x) for x in vec]
            data["adaptive_entries"] = adaptive_entries
        return data

    def to_json(self, *, include_vectors: bool = False, section: str = "all", indent: int = 2) -> str:
        return json.dumps(self.to_dict(include_vectors=include_vectors, section=section), ensure_ascii=False, indent=indent)

    def format_text(self, *, section: str = "all") -> str:
        data = self.to_dict(include_vectors=False, section=section)
        lines = [
            f"声纹画像：{data['profile_path']}",
            f"版本：v{data['profile_version']} | 后端：{data['embedding_backend']} | 维度：{data['embedding_dim']}",
            f"创建：{data['created_at_text']} | 更新：{data['updated_at_text']}",
            f"阈值：accept={self.accept_threshold:.4f}, update={self.update_threshold:.4f}, base_guard={self.base_guard_threshold:.4f}",
            f"数量：base {self.active_base_count}/{len(self.base_entry_ids)}, adaptive {self.active_adaptive_count}/{len(self.adaptive_entry_ids)}, updates={self.update_count}",
            f"漂移：adaptive_to_base={data['drift']['adaptive_to_base']:.4f} | 增量冻结={self.adaptive_frozen} | 衰减半衰期={self.adaptive_decay_half_life_days:.1f}天",
        ]
        if section in {"all", "base"}:
            lines.append("\n[基础声纹 base_entries]")
            for i, e in enumerate(self.list_entries("base"), 1):
                lines.append(f"  {i:02d}. id={e.entry_id} enabled={e.enabled} energy={e.energy:.5f} duration={e.duration_ms:.0f}ms note={e.note}")
        if section in {"all", "adaptive", "incremental"}:
            lines.append("\n[增量声纹 adaptive_entries]")
            entries = self.list_entries("adaptive")
            if not entries:
                lines.append("  <暂无增量声纹>")
            for i, e in enumerate(entries, 1):
                lines.append(
                    f"  {i:02d}. id={e.entry_id} enabled={e.enabled} score={e.score:.4f} base={e.score_base:.4f} "
                    f"adaptive={e.score_adaptive:.4f} energy={e.energy:.5f} duration={e.duration_ms:.0f}ms note={e.note}"
                )
        return "\n".join(lines)
