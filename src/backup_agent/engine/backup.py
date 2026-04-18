from __future__ import annotations

import os
import socket
from contextlib import suppress
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import structlog

from backup_agent.config.schema import JobConfig
from backup_agent.engine.archive import Archiver
from backup_agent.engine.exclusion import Excluder
from backup_agent.engine.manifest import ManifestEntry, write_manifest, write_manifest_entries, write_sha256
from backup_agent.engine.walker import FSEntry, walk
from backup_agent.storage.base import StorageBackend
from backup_agent.storage.local import LocalStorage
from backup_agent.utils.fs import move_to_delete

LOGGER = structlog.get_logger(__name__)


@dataclass
class BackupStats:
    file_count: int = 0
    dir_count: int = 0
    symlink_count: int = 0
    excluded_count: int = 0
    skipped_error_count: int = 0
    total_source_bytes: int = 0
    archive_size: int = 0
    duration_seconds: float = 0.0


class BackupEngine:
    def __init__(self, job: JobConfig, manifest_include_entries: bool = False) -> None:
        self._job = job
        self._manifest_include_entries = manifest_include_entries

    def run(self, storage: StorageBackend) -> tuple[Path, BackupStats]:
        started_at = datetime.now(tz=UTC)
        stats = BackupStats()
        manifest_entries: list[ManifestEntry] = []
        excluder = Excluder(self._job.exclude)
        handle, final_path = storage.open_write(self._render_archive_name(started_at))
        tmp_path = Path(handle.name)
        archiver = Archiver(handle, level=self._job.compression_level, threads=self._job.compression_threads)
        try:
            entries = walk(
                self._job.source,
                excluder,
                follow_symlinks=self._job.follow_symlinks,
                one_file_system=self._job.one_file_system,
                on_error=lambda path, exc: self._record_walk_error(stats),
            )
            for entry in entries:
                add_result = archiver.add(entry)
                if add_result.skipped_error is not None:
                    stats.skipped_error_count += 1
                    LOGGER.warning(
                        "backup.entry.skip",
                        job=self._job.name,
                        path=os.fsdecode(entry.rel_path),
                        error_type=type(add_result.skipped_error).__name__,
                        error=str(add_result.skipped_error),
                    )
                    continue
                self._record_entry(stats, entry, add_result.raw_size)
                if self._manifest_include_entries:
                    manifest_entries.append(self._build_manifest_entry(entry, add_result.raw_size))
            archiver.close()
            if isinstance(storage, LocalStorage):
                storage.fsync(handle)
            handle.close()
            storage.finalize(tmp_path, final_path)
            stats.archive_size = final_path.stat().st_size
            sha_path = write_sha256(final_path)
            archive_sha256 = sha_path.read_text(encoding="utf-8").split()[0]
            write_manifest(
                archive_path=final_path,
                job=self._job,
                stats=stats,
                started_at=started_at,
                finished_at=datetime.now(tz=UTC),
                archive_sha256=archive_sha256,
            )
            if self._manifest_include_entries:
                write_manifest_entries(final_path, manifest_entries)
            stats.excluded_count = excluder.stats()["matched_paths"]
            stats.duration_seconds = (datetime.now(tz=UTC) - started_at).total_seconds()
            return final_path, stats
        except Exception:
            with suppress(Exception):
                handle.close()
            if tmp_path.exists():
                move_to_delete(tmp_path)
            raise

    def _record_entry(self, stats: BackupStats, entry: FSEntry, raw_size: int) -> None:
        if entry.kind == "file":
            stats.file_count += 1
            stats.total_source_bytes += raw_size
        elif entry.kind == "dir":
            stats.dir_count += 1
        elif entry.kind == "symlink":
            stats.symlink_count += 1
        else:
            stats.skipped_error_count += 1

    def _record_walk_error(self, stats: BackupStats) -> None:
        stats.skipped_error_count += 1

    def _build_manifest_entry(self, entry: FSEntry, raw_size: int) -> ManifestEntry:
        if entry.kind == "file":
            size = raw_size
        elif entry.stat_result is not None:
            size = int(entry.stat_result.st_size)
        else:
            size = 0
        return ManifestEntry(
            rel_path=os.fsdecode(entry.rel_path),
            size=size,
            mtime=float(entry.stat_result.st_mtime if entry.stat_result is not None else 0.0),
            kind=entry.kind,
        )

    def _render_archive_name(self, current_time: datetime) -> str:
        timestamp = current_time.strftime(self._job.timestamp_format)
        replacements = {
            "{job}": self._job.name,
            "{timestamp}": timestamp,
            "{host}": socket.gethostname(),
            "{date}": current_time.strftime("%Y%m%d"),
            "{time}": current_time.strftime("%H%M%S"),
        }
        archive_name = self._job.archive_name_template
        for token, value in replacements.items():
            archive_name = archive_name.replace(token, value)
        return archive_name
