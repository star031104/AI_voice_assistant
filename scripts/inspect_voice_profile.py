from __future__ import annotations

import argparse
import json
from pathlib import Path

from app.config import load_config
from app.voice_input.config import load_voice_config
from app.voice_input.speaker_profile import IncrementalSpeakerProfile


def main() -> int:
    parser = argparse.ArgumentParser(description="查看/格式化当前声纹画像")
    parser.add_argument("--config", default=None, help="项目 config.yaml 路径")
    parser.add_argument("--section", choices=["all", "base", "adaptive", "incremental"], default="all", help="只显示基础声纹或增量声纹")
    parser.add_argument("--json", action="store_true", help="输出 JSON 格式")
    parser.add_argument("--include-vectors", action="store_true", help="JSON 输出中包含 embedding 向量；一般不建议开启")
    parser.add_argument("--output", default="", help="把格式化信息写入文件")
    args = parser.parse_args()

    cfg = load_voice_config(load_config(args.config))
    profile = IncrementalSpeakerProfile(cfg.resolve_profile_path())
    if not profile.load():
        print(f"声纹画像不存在：{profile.path}")
        return 1

    if args.json:
        text = profile.to_json(include_vectors=bool(args.include_vectors), section=args.section, indent=2)
    else:
        text = profile.format_text(section=args.section)

    if args.output:
        out = Path(args.output)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text, encoding="utf-8")
        print(f"已写入：{out}")
    else:
        print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
