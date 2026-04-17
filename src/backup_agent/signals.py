from __future__ import annotations

import signal


def install_handlers(scheduler, reload_cb) -> None:
    def _graceful_shutdown(signum, frame) -> None:
        scheduler.shutdown(wait=True)

    def _reload(signum, frame) -> None:
        reload_cb()

    if hasattr(signal, 'SIGTERM'):
        signal.signal(signal.SIGTERM, _graceful_shutdown)
    if hasattr(signal, 'SIGINT'):
        signal.signal(signal.SIGINT, _graceful_shutdown)
    if hasattr(signal, 'SIGHUP'):
        signal.signal(signal.SIGHUP, _reload)
