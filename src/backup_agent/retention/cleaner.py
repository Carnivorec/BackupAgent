from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import structlog

from backup_agent.config.schema import JobConfig
from backup_agent.storage.base import ArchiveInfo, StorageBackend

LOGGER = structlog.get_logger(__name__)


class RetentionCleaner:
    def __init__(self, job: JobConfig, storage: StorageBackend, max_delete_per_run: int = 1000) -> None:
        self._job = job
        self._storage = storage
        self._max_delete_per_run = max_delete_per_run

    def run(self) -> list[Path]:
        build_pattern = self._storage.build_name_pattern
        archives = self._storage.list_archives(
            build_pattern(self._job.archive_name_template, replacements={"{job}": self._job.name})
        )
        victims: set[ArchiveInfo] = set()

        if self._job.retention.keep_days > 0:
            cutoff = datetime.now(tz=UTC) - timedelta(days=self._job.retention.keep_days)
            victims.update(info for info in archives if info.mtime < cutoff)

        if self._job.retention.keep_count > 0:
            newest_first = sorted(archives, key=lambda info: info.mtime, reverse=True)
            victims.update(newest_first[self._job.retention.keep_count :])

        deleted: list[Path] = []
        for info in sorted(victims, key=lambda item: item.mtime)[: self._max_delete_per_run]:
            self._storage.delete_archive(info)
            deleted.append(info.path)
            LOGGER.info("retention.delete", job=self._job.name, archive=info.path.name, mtime=info.mtime.isoformat())
        return deleted
