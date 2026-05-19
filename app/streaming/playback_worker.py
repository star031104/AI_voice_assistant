from __future__ import annotations

from pathlib import Path
from queue import Queue
from threading import Thread
from typing import Callable

from app.audio.player import play_audio


class PlaybackWorker:
    """后台播放 worker，预留给未来真正 token streaming。"""

    def __init__(self, on_error: Callable[[Exception], None] | None = None) -> None:
        self.queue: Queue[Path | None] = Queue()
        self.on_error = on_error
        self.thread = Thread(target=self._run, daemon=True)
        self.thread.start()

    def put(self, path: Path) -> None:
        self.queue.put(path)

    def stop(self) -> None:
        self.queue.put(None)

    def _run(self) -> None:
        while True:
            item = self.queue.get()
            if item is None:
                return
            try:
                play_audio(str(item))
            except Exception as exc:
                if self.on_error:
                    self.on_error(exc)
