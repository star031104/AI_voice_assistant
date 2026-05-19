from __future__ import annotations

from pathlib import Path
from typing import List

try:
    from scripts.reset_runtime import clean_private_data as _clean_private_data
except Exception:  # direct script execution: python scripts/clean_private_data.py
    from reset_runtime import clean_private_data as _clean_private_data


def clean_private_data(project_root: str | Path | None = None) -> List[Path]:
    return _clean_private_data(project_root)


if __name__ == '__main__':
    removed = clean_private_data()
    print('已清理私人数据/运行时状态：')
    for p in removed:
        print(' -', p)
