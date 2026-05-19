from __future__ import annotations

from dataclasses import dataclass


@dataclass
class InterruptController:
    """轻量中断控制器。

    CLI 版无法像真正实时语音系统那样边听边打断；这里提供 Ctrl+C / stop 标记，
    支持在分段 TTS 的段与段之间尽快停止。
    """

    interrupted: bool = False

    def request_interrupt(self) -> None:
        self.interrupted = True

    def reset(self) -> None:
        self.interrupted = False

    def should_stop(self) -> bool:
        return self.interrupted
