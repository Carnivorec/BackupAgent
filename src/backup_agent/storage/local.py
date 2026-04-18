from __future__ import annotations

import os
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import IO

from backup_agent.storage.base import ArchiveInfo, StorageBackend
from backup_agent.utils.fs import atomic_write_bytes, ensure_dir, fsync_dir, get_disk_usage, move_to_delete


class LocalStorage(StorageBackend):
    def __init__(self, destination: Path) -> None:
        self.destination = destination
        ensure_dir(self.destination)

    def open_write(self, archive_name: str) -> tuple[IO[bytes], Path]:
        final_path = self._unique_path(self.destination / archive_name)
        tmp_path = Path(str(final_path) + ".part")
        handle = tmp_path.open("wb", buffering=0)
        return handle, final_path

    def fsync(self, handle: IO[bytes]) -> None:
        handle.flush()
        os.fsync(handle.fileno())

    def finalize(self, tmp_path: Path, final_path: Path) -> None:
        os.replace(tmp_path, final_path)
        fsync_dir(final_path.parent)

    def list_archives(self, name_pattern: re.Pattern[str]) -> list[ArchiveInfo]:
        archives: list[ArchiveInfo] = []
        for item in self.destination.iterdir():
            if not item.is_file() or item.name.endswith(".part"):
                continue
            if item.name.endswith(".sha256") or item.name.endswith(".manifest.json"):
                continue
            if name_pattern.match(item.name):
                stat_result = item.stat()
                archives.append(
                    ArchiveInfo(
                        path=item, mtime=datetime.fromtimestamp(stat_result.st_mtime, tz=UTC), size=stat_result.st_size
                    )
                )
        archives.sort(key=lambda info: info.mtime)
        return archives

    def delete_archive(self, info: ArchiveInfo) -> None:
        for candidate in [info.path, Path(str(info.path) + ".sha256"), Path(str(info.path) + ".manifest.json")]:
            if candidate.exists():
                move_to_delete(candidate)

    def free_space(self) -> tuple[int, int]:
        return get_disk_usage(self.destination)

    def write_sidecar(self, path: Path, content: bytes) -> None:
        atomic_write_bytes(path, content)

    def build_name_pattern(self, template: str, replacements: dict[str, str] | None = None) -> re.Pattern[str]:
        token_patterns = {
            "{job}": r"[^/]+",
            "{timestamp}": r"[^/]+",
            "{host}": r"[^/]+",
            "{date}": r"\d{8}",
            "{time}": r"\d{6}",
        }
        replacements = replacements or {}
        regex = re.escape(template)
        for token, pattern in token_patterns.items():
            replacement = re.escape(replacements[token]) if token in replacements else pattern
            regex = regex.replace(re.escape(token), replacement)
        return re.compile(f"^{regex}$")

    def _unique_path(self, path: Path) -> Path:
        if not path.exists():
            return path
        suffixes = "".join(path.suffixes)
        stem = path.name[: -len(suffixes)] if suffixes else path.name
        for index in range(1, 1000):
            candidate = path.with_name(f"{stem}-{index}{suffixes}")
            if not candidate.exists():
                return candidate
        raise RuntimeError(f"cannot find unique path for {path}")
