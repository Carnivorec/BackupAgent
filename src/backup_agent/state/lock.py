from __future__ import annotations

from pathlib import Path
from typing import IO, Any

from filelock import FileLock as CrossPlatformFileLock
from filelock import Timeout as FileLockTimeout

from backup_agent.errors import AlreadyRunning

_fcntl: Any | None
try:
    import fcntl as _fcntl
except ImportError:  # pragma: no cover - windows fallback
    _fcntl = None

fcntl = _fcntl


class FileLock:
    def __init__(self, path: Path, blocking: bool = False) -> None:
        self._path = path
        self._blocking = blocking
        self._handle: IO[str] | None = None
        self._fallback: CrossPlatformFileLock | None = None

    def __enter__(self) -> FileLock:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        if fcntl is None:
            self._fallback = CrossPlatformFileLock(str(self._path))
            try:
                self._fallback.acquire(timeout=-1 if self._blocking else 0)
            except FileLockTimeout as exc:
                raise AlreadyRunning(f"lock already held: {self._path}") from exc
            return self
        self._handle = self._path.open("a+", encoding="utf-8")
        flags = fcntl.LOCK_EX
        if not self._blocking:
            flags |= fcntl.LOCK_NB
        try:
            fcntl.flock(self._handle.fileno(), flags)
        except BlockingIOError as exc:
            self._handle.close()
            self._handle = None
            raise AlreadyRunning(f"lock already held: {self._path}") from exc
        return self

    def __exit__(self, exc_type: object, exc: object, tb: object) -> None:
        if self._fallback is not None:
            self._fallback.release()
            self._fallback = None
        if self._handle is not None and fcntl is not None:
            fcntl.flock(self._handle.fileno(), fcntl.LOCK_UN)
            self._handle.close()
            self._handle = None
