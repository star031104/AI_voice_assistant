from __future__ import annotations

from pathlib import Path

from app.config import load_config
from app.voice_input.config import load_voice_config

cfg = load_voice_config(load_config())
path = cfg.resolve_profile_path()
if path.exists():
    backup = path.with_suffix(".npz.bak")
    path.replace(backup)
    print(f"已备份并重置声纹画像：{backup}")
else:
    print(f"声纹画像不存在：{path}")
