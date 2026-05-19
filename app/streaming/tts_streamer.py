from __future__ import annotations

import time
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Dict, Iterable, List

from app.audio.player import play_audio
from app.audio.output_cleanup import cleanup_output_audio, cleanup_paths
from app.clients.tts import generate_tts
from app.config import get_data_dir
from app.core.text_sanitizer import sanitize_for_tts
from app.runtime.interrupts import InterruptController
from app.streaming.sentence_streamer import split_sentences
from app.streaming.tts_queue import TTSQueue
from app.utils.logging import log_event, log_exception


def _generate_segment(segment: str, audio_path: Path, tts_config: Dict[str, Any]) -> Path:
    return generate_tts(segment, audio_path, tts_config)


def _delete_outputs_after_play(config: Dict[str, Any], tts_config: Dict[str, Any], paths: List[Path], *, interrupted: bool = False) -> None:
    output_cfg = (tts_config.get("output_audio", {}) or {}) if isinstance(tts_config, dict) else {}
    delete_after = bool(output_cfg.get("delete_after_play", True))
    cleanup_on_interrupt = bool(output_cfg.get("cleanup_on_interrupt", True))
    if delete_after or (interrupted and cleanup_on_interrupt):
        cleanup_paths(paths, config, reason="interrupted" if interrupted else "after_play")
    try:
        cleanup_output_audio(config, reason="tts_finish")
    except Exception:
        pass


def speak_text_segmented(
    text: str,
    config: Dict[str, Any],
    tts_config: Dict[str, Any],
    interrupt: InterruptController | None = None,
) -> List[Path]:
    """句子级异步 TTS：播放当前句时后台合成下一句。"""

    clean = sanitize_for_tts(text)
    if not clean:
        return []

    segment_max_chars = int(tts_config.get("segment_max_chars", 90))
    segments = split_sentences(clean, max_chars=segment_max_chars)
    if not segments:
        return []

    output_dir = get_data_dir(config) / "outputs" / "audio"
    output_dir.mkdir(parents=True, exist_ok=True)
    generated: List[Path] = []
    controller = interrupt or InterruptController()

    async_enabled = bool(tts_config.get("async_pipeline", True))
    if not async_enabled or len(segments) <= 1:
        interrupted = False
        try:
            for idx, segment in enumerate(segments, 1):
                if controller.should_stop():
                    interrupted = True
                    break
                start = time.perf_counter()
                audio_path = output_dir / f"reply_{int(time.time() * 1000)}_{idx}.wav"
                try:
                    path = generate_tts(segment, audio_path, tts_config)
                    generated.append(path)
                    log_event("tts", "tts_segment_generated", {"idx": idx, "chars": len(segment), "path": str(path), "elapsed_ms": round((time.perf_counter() - start) * 1000, 2)}, config)
                    if controller.should_stop():
                        interrupted = True
                        break
                    play_audio(str(path))
                except KeyboardInterrupt:
                    controller.request_interrupt()
                    interrupted = True
                    print("\n【TTS中断】已停止后续分段播放")
                    break
                except Exception as exc:
                    log_exception("tts", "tts_segment_failed", exc, config=config, extra={"idx": idx, "segment": segment[:120]})
                    raise
        finally:
            _delete_outputs_after_play(config, tts_config, generated, interrupted=interrupted or controller.should_stop())
        return generated

    queue = TTSQueue(tts_config, max_workers=1)
    interrupted = False
    pending_paths: List[Path] = []
    try:
        def submit(idx: int):
            seg = segments[idx]
            path = output_dir / f"reply_{int(time.time() * 1000)}_{idx + 1}.wav"
            pending_paths.append(path)
            return queue.submit(seg, path), path, seg

        future, _, _ = submit(0)
        for idx in range(len(segments)):
            if controller.should_stop():
                interrupted = True
                log_event("tts", "tts_segment_interrupted_before", {"idx": idx + 1}, config)
                break
            start = time.perf_counter()
            try:
                path = future.result()
                generated.append(path)
                log_event("tts", "tts_segment_generated", {"idx": idx + 1, "chars": len(segments[idx]), "path": str(path), "elapsed_ms": round((time.perf_counter() - start) * 1000, 2)}, config)
                next_future = None
                if idx + 1 < len(segments):
                    next_future, _, _ = submit(idx + 1)
                try:
                    if controller.should_stop():
                        interrupted = True
                        break
                    play_audio(str(path))
                except KeyboardInterrupt:
                    controller.request_interrupt()
                    interrupted = True
                    print("\n【TTS中断】已停止后续分段播放")
                    break
                if next_future is not None:
                    future = next_future
            except Exception as exc:
                log_exception("tts", "tts_segment_failed", exc, config=config, extra={"idx": idx + 1, "segment": segments[idx][:120]})
                raise
    finally:
        queue.shutdown()
        # A background synthesis future may have produced a file right as the user
        # interrupted playback. Delete generated and pending output files so
        # data/outputs/audio stays temporary; reusable cache remains in data/cache/tts.
        all_paths = list(dict.fromkeys([*generated, *pending_paths]))
        was_interrupted = interrupted or controller.should_stop()
        _delete_outputs_after_play(config, tts_config, all_paths, interrupted=was_interrupted)
        if was_interrupted:
            # If a GPT-SoVITS request was already in-flight when interrupted, it
            # may write a wav shortly after cancel_futures=True. Run a small
            # delayed sweep to remove those late output files as well.
            def _delayed_sweep() -> None:
                time.sleep(3.0)
                try:
                    _delete_outputs_after_play(config, tts_config, all_paths, interrupted=True)
                except Exception:
                    pass
            threading.Thread(target=_delayed_sweep, name="tts-delayed-output-cleanup", daemon=True).start()
    return generated


def stream_segments_to_tts(
    segments: Iterable[str],
    config: Dict[str, Any],
    tts_config: Dict[str, Any],
    interrupt: InterruptController | None = None,
) -> List[Path]:
    """供未来 LLM token streaming 使用的接口：外部不断 yield 句子片段即可。"""
    return speak_text_segmented("".join(segments), config=config, tts_config=tts_config, interrupt=interrupt)
