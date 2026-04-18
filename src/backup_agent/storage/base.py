from __future__ import annotations

import abc
import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import IO


@dataclass(frozen=True)
class ArchiveInfo:
    path: Path
    mtime: datetime
    size: int


class StorageBackend(abc.ABC):
    @abc.abstractmethod
    def open_write(self, archive_name: str) -> tuple[IO[bytes], Path]:
        raise NotImplementedError

    @abc.abstractmethod
    def finalize(self, tmp_path: Path, final_path: Path) -> None:
        raise NotImplementedError

    @abc.abstractmethod
    def list_archives(self, name_pattern: re.Pattern[str]) -> list[ArchiveInfo]:
        raise NotImplementedError

    @abc.abstractmethod
    def delete_archive(self, info: ArchiveInfo) -> None:
        raise NotImplementedError

    @abc.abstractmethod
    def free_space(self) -> tuple[int, int]:
        raise NotImplementedError

    @abc.abstractmethod
    def write_sidecar(self, path: Path, content: bytes) -> None:
        raise NotImplementedError

    @abc.abstractmethod
    def build_name_pattern(self, template: str, replacements: dict[str, str] | None = None) -> re.Pattern[str]:
        raise NotImplementedError
