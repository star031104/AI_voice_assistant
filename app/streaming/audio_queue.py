from __future__ import annotations

from pathlib import Path
from queue import Queue


class AudioQueue:
    def __init__(self) -> None:
        self.queue: Queue[Path | None] = Queue()

    def put(self, path: Path) -> None:
        self.queue.put(path)

    def close(self) -> None:
        self.queue.put(None)
