from __future__ import annotations

import os
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Literal

import structlog

from backup_agent.engine.backup import BackupEngine
from backup_agent.errors import AlreadyRunning, DiskFullError, SourceUnavailableError
from backup_agent.retention.cleaner import RetentionCleaner
from backup_agent.state.lock import FileLock
from backup_agent.utils.fs import ensure_dir, get_disk_usage, move_to_delete
from backup_agent.utils.humanize import humanize_bytes
from backup_agent.utils.time import utcnow

LOGGER = structlog.get_logger(__name__)

if TYPE_CHECKING:
    from backup_agent.config.schema import AppConfig, JobConfig
    from backup_agent.notify.base import Notifier
    from backup_agent.state.store import StateStore
    from backup_agent.storage.base import StorageBackend


@dataclass(frozen=True)
class JobResult:
    job_name: str
    started_at: datetime
    finished_at: datetime
    status: Literal["success", "failed", "skipped"]
    archive_path: Path | None
    archive_size_bytes: int
    file_count: int
    excluded_count: int
    error_type: str | None
    error_message: str | None


class JobRunner:
    def __init__(
        self,
        cfg: AppConfig,
        state: StateStore,
        notifier: Notifier,
        storage_factory: Callable[[JobConfig], StorageBackend],
    ) -> None:
        self._cfg = cfg
        self._state = state
        self._notifier = notifier
        self._storage_factory = storage_factory

    def reconfigure(self, cfg: AppConfig, state: StateStore) -> None:
        self._cfg = cfg
        self._state = state

    def run(self, job: JobConfig) -> JobResult:
        started_at = utcnow()
        lock_path = self._cfg.agent.lock_dir / f"{job.name}.lock"
        LOGGER.info("backup.start", job=job.name, source=str(job.source), destination=str(job.destination))
        try:
            with FileLock(lock_path, blocking=False):
                self._preflight(job)
                archive_path, stats = BackupEngine(
                    job, manifest_include_entries=self._cfg.agent.manifest_include_entries
                ).run(self._storage_factory(job))
                result = JobResult(
                    job_name=job.name,
                    started_at=started_at,
                    finished_at=utcnow(),
                    status="success",
                    archive_path=archive_path,
                    archive_size_bytes=stats.archive_size,
                    file_count=stats.file_count,
                    excluded_count=stats.excluded_count,
                    error_type=None,
                    error_message=None,
                )
        except AlreadyRunning:
            result = JobResult(
                job_name=job.name,
                started_at=started_at,
                finished_at=utcnow(),
                status="skipped",
                archive_path=None,
                archive_size_bytes=0,
                file_count=0,
                excluded_count=0,
                error_type="AlreadyRunning",
                error_message="job is already running",
            )
        except Exception as exc:
            result = JobResult(
                job_name=job.name,
                started_at=started_at,
                finished_at=utcnow(),
                status="failed",
                archive_path=None,
                archive_size_bytes=0,
                file_count=0,
                excluded_count=0,
                error_type=type(exc).__name__,
                error_message=str(exc),
            )
        self._state.update(result)
        if result.status == "success":
            self._notifier.on_success(job, result)
        elif result.status == "failed":
            self._notifier.on_failure(job, result)
        else:
            self._notifier.on_skipped(job, result)
        return result

    def cleanup(self, job: JobConfig) -> None:
        lock_path = self._cfg.agent.lock_dir / f"cleanup-{job.name}.lock"
        try:
            with FileLock(lock_path, blocking=False):
                LOGGER.info("retention.start", job=job.name)
                deleted = RetentionCleaner(job, self._storage_factory(job)).run()
                LOGGER.info("retention.done", job=job.name, deleted_count=len(deleted))
        except AlreadyRunning:
            LOGGER.info("retention.skipped", job=job.name, reason="AlreadyRunning")

    def _preflight(self, job: JobConfig) -> None:
        if not job.source.exists() or not job.source.is_dir() or not os.access(job.source, os.R_OK):
            raise SourceUnavailableError(f"source is not readable: {job.source}")
        ensure_dir(job.destination)
        if not os.access(job.destination, os.W_OK):
            raise SourceUnavailableError(f"destination is not writable: {job.destination}")
        free_bytes, total_bytes = get_disk_usage(job.destination)
        free_percent = (free_bytes / total_bytes) * 100 if total_bytes else 0.0
        if free_bytes < job.min_free_bytes:
            raise DiskFullError(f"free={humanize_bytes(free_bytes)} < min={humanize_bytes(job.min_free_bytes)}")
        if free_percent < job.min_free_percent:
            raise DiskFullError(f"free={free_percent:.1f}% < min={job.min_free_percent:.1f}%")
        for part_file in job.destination.glob("*.part"):
            move_to_delete(part_file)
            LOGGER.warning("backup.part.cleanup", job=job.name, path=str(part_file))
