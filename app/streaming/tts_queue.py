from __future__ import annotations

from concurrent.futures import Future, ThreadPoolExecutor
from pathlib import Path
from typing import Any, Dict

from app.clients.tts import generate_tts


class TTSQueue:
    """单 worker 合成队列：播放当前句时后台合成下一句。"""

    def __init__(self, tts_config: Dict[str, Any], max_workers: int = 1) -> None:
        self.tts_config = tts_config
        self.executor = ThreadPoolExecutor(max_workers=max_workers)

    def submit(self, text: str, output_path: Path) -> Future:
        return self.executor.submit(generate_tts, text, output_path, self.tts_config)

    def shutdown(self) -> None:
        self.executor.shutdown(wait=False, cancel_futures=True)
