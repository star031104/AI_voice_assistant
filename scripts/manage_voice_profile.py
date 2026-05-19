from __future__ import annotations

import argparse
import json
from pathlib import Path

from app.config import load_config
from app.voice_input.config import load_voice_config
from app.voice_input.speaker_profile import IncrementalSpeakerProfile


def load_profile(config_path: str | None) -> IncrementalSpeakerProfile:
    cfg = load_voice_config(load_config(config_path))
    profile = IncrementalSpeakerProfile(cfg.resolve_profile_path())
    if not profile.load():
        raise SystemExit(f"声纹画像不存在：{profile.path}")
    return profile


def print_result(data, as_json: bool = False) -> None:
    if as_json:
        print(json.dumps(data, ensure_ascii=False, indent=2))
    else:
        if isinstance(data, str):
            print(data)
        else:
            print(json.dumps(data, ensure_ascii=False, indent=2))


def main() -> int:
    parser = argparse.ArgumentParser(description="声纹画像管理：查看、导出、删除坏的基础/增量声纹条目")
    parser.add_argument("--config", default=None, help="项目 config.yaml 路径")
    parser.add_argument("--json", action="store_true", help="输出 JSON")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_show = sub.add_parser("show", help="格式化显示声纹画像")
    p_show.add_argument("--section", choices=["all", "base", "adaptive", "incremental"], default="all")
    p_show.add_argument("--include-vectors", action="store_true")

    p_export = sub.add_parser("export", help="导出格式化后的声纹画像信息")
    p_export.add_argument("--section", choices=["all", "base", "adaptive", "incremental"], default="all")
    p_export.add_argument("--output", required=True, help="输出 JSON 文件")
    p_export.add_argument("--include-vectors", action="store_true", help="包含 embedding 向量")

    p_delete = sub.add_parser("delete", help="删除某条不好的声纹条目；id 可用完整 id、前缀或序号")
    p_delete.add_argument("--kind", choices=["base", "adaptive"], required=True)
    p_delete.add_argument("ids", nargs="+", help="要删除的条目 id 或序号，例如 1 adaptive_abc")

    p_reset = sub.add_parser("reset-adaptive", help="清空所有增量声纹，只保留初始注册声纹")

    p_freeze = sub.add_parser("freeze-adaptive", help="冻结增量学习；仍可验证你的声音，但不再写入 adaptive_entries")

    p_unfreeze = sub.add_parser("unfreeze-adaptive", help="恢复增量学习")

    p_decay = sub.add_parser("set-decay", help="设置 adaptive 时间衰减半衰期，单位天")
    p_decay.add_argument("days", type=float, help="半衰期天数，例如 14")

    p_rebuild = sub.add_parser("rebuild", help="重新计算 base/adaptive centroid，用于手动修改后修复画像")

    args = parser.parse_args()
    profile = load_profile(args.config)

    if args.cmd == "show":
        if args.json:
            print(profile.to_json(include_vectors=args.include_vectors, section=args.section, indent=2))
        else:
            print(profile.format_text(section=args.section))
        return 0

    if args.cmd == "export":
        out = Path(args.output)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(profile.to_json(include_vectors=args.include_vectors, section=args.section, indent=2), encoding="utf-8")
        print_result({"ok": True, "output": str(out)}, args.json)
        return 0

    if args.cmd == "delete":
        result = profile.delete_entries(args.kind, args.ids)
        print_result({"ok": True, **result.__dict__}, args.json)
        return 0

    if args.cmd == "reset-adaptive":
        removed = profile.reset_adaptive()
        print_result({"ok": True, "removed_adaptive_entries": removed}, args.json)
        return 0

    if args.cmd == "freeze-adaptive":
        profile.set_adaptive_frozen(True, save=True)
        print_result({"ok": True, "adaptive_frozen": True}, args.json)
        return 0

    if args.cmd == "unfreeze-adaptive":
        profile.set_adaptive_frozen(False, save=True)
        print_result({"ok": True, "adaptive_frozen": False}, args.json)
        return 0

    if args.cmd == "set-decay":
        profile.set_adaptive_decay_half_life_days(float(args.days), save=True)
        print_result({"ok": True, "adaptive_decay_half_life_days": float(args.days), "adaptive_to_base": profile.to_dict()["drift"]["adaptive_to_base"]}, args.json)
        return 0

    if args.cmd == "rebuild":
        profile.rebuild_centroids(save=True)
        print_result({"ok": True, "profile": str(profile.path), "adaptive_to_base": profile.to_dict()["drift"]["adaptive_to_base"]}, args.json)
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
