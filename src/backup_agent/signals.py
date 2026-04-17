from __future__ import annotations

import signal
from collections.abc import Callable
from types import FrameType
from typing import Protocol


class ShutdownScheduler(Protocol):
    def shutdown(self, wait: bool) -> None: ...


def install_handlers(scheduler: ShutdownScheduler, reload_cb: Callable[[], None]) -> None:
    def _graceful_shutdown(signum: int, frame: FrameType | None) -> None:
        scheduler.shutdown(wait=True)

    def _reload(signum: int, frame: FrameType | None) -> None:
        reload_cb()

    if hasattr(signal, "SIGTERM"):
        signal.signal(signal.SIGTERM, _graceful_shutdown)
    if hasattr(signal, "SIGINT"):
        signal.signal(signal.SIGINT, _graceful_shutdown)
    if hasattr(signal, "SIGHUP"):
        signal.signal(signal.SIGHUP, _reload)
