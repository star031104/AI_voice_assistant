from __future__ import annotations

import argparse
import sys
from pathlib import Path

from app.config import load_config
from app.voice_input.config import load_voice_config
from app.voice_input.events import VoiceEvent, emit_json
from app.voice_input.voice_input_manager import VoiceInputManager


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="AI 语音助手 - 独立语音输入进程")
    parser.add_argument("--config", default=None, help="项目 config.yaml 路径")
    parser.add_argument("--json", action="store_true", help="使用 JSONL 输出事件，供主进程读取")
    parser.add_argument("--no-partial", action="store_true", help="不输出 partial，只输出 final/status/error")
    parser.add_argument("--force-enroll", action="store_true", help="启动时强制重新注册声纹画像")
    parser.add_argument("--allow-without-profile", action="store_true", help="没有声纹画像时允许直接识别，调试用")
    parser.add_argument("--threshold", type=float, default=None, help="覆盖声纹接收阈值")
    parser.add_argument("--update-threshold", type=float, default=None, help="覆盖声纹增量更新阈值")
    parser.add_argument("--mic-device", default=None, help="sounddevice 麦克风设备 ID/名称")
    parser.add_argument("--speaker-backend", default=None, choices=["auto", "cam++", "mfcc"], help="声纹 embedding 后端，auto 优先 CAM++ 失败回退 MFCC")
    parser.add_argument("--no-model-vad", action="store_true", help="禁用 FSMN-VAD 人声二次确认，仅使用谱特征回退")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    app_config = load_config(args.config)
    cfg = load_voice_config(app_config)
    cfg.json_output = bool(args.json or cfg.json_output)
    if args.no_partial:
        cfg.print_partial = False
    if args.force_enroll:
        cfg.force_enroll = True
    if args.allow_without_profile:
        cfg.allow_without_profile = True
    if args.threshold is not None:
        cfg.accept_threshold = float(args.threshold)
    if args.update_threshold is not None:
        cfg.update_threshold = float(args.update_threshold)
    if args.mic_device not in [None, ""]:
        try:
            cfg.mic_device = int(str(args.mic_device))
        except Exception:
            cfg.mic_device = str(args.mic_device)
    if args.speaker_backend:
        cfg.speaker_embedding_backend = str(args.speaker_backend)
    if args.no_model_vad:
        cfg.model_vad_enabled = False

    def on_event(event: VoiceEvent) -> None:
        if cfg.json_output:
            emit_json(event)
        else:
            if event.type == "final":
                print(f"final: {event.text}", flush=True)
            elif event.type == "partial" and cfg.print_partial:
                print(f"partial: {event.text}", flush=True)
            elif event.type in {"status", "enroll_prompt", "enroll_done", "error", "ignored"}:
                msg = event.text or event.reason
                if event.score is not None:
                    msg += f" score={event.score:.3f}"
                print(f"[{event.type}] {msg}", flush=True)

    manager = VoiceInputManager(cfg, on_event=on_event)
    try:
        manager.run_forever()
    except KeyboardInterrupt:
        manager.stop()
        on_event(VoiceEvent("status", text="语音输入进程已退出。"))
        return 0
    except Exception as exc:
        on_event(VoiceEvent("error", reason=str(exc)))
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
