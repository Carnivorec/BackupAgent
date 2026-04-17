from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(eq=False)
class BackupError(Exception):
    message: str
    context: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        super().__init__(self.message)


class ConfigError(BackupError):
    pass


class PreflightError(BackupError):
    pass


class DiskFullError(PreflightError):
    pass


class SourceUnavailableError(PreflightError):
    pass


class AlreadyRunning(BackupError):
    pass


class ArchiveError(BackupError):
    pass


class StorageError(BackupError):
    pass
