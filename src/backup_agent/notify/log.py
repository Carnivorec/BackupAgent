from __future__ import annotations

from typing import TYPE_CHECKING

import structlog

from backup_agent.notify.base import Notifier

LOGGER = structlog.get_logger(__name__)

if TYPE_CHECKING:
    from backup_agent.config.schema import JobConfig
    from backup_agent.jobs.runner import JobResult


class LogNotifier(Notifier):
    def on_success(self, job: JobConfig, result: JobResult) -> None:
        LOGGER.info(
            "backup.success",
            job=result.job_name,
            archive=str(result.archive_path) if result.archive_path is not None else None,
            size_bytes=result.archive_size_bytes,
            duration_sec=(result.finished_at - result.started_at).total_seconds(),
            file_count=result.file_count,
        )

    def on_failure(self, job: JobConfig, result: JobResult) -> None:
        LOGGER.error(
            "backup.failed",
            job=result.job_name,
            error_type=result.error_type,
            error=result.error_message,
        )

    def on_skipped(self, job: JobConfig, result: JobResult) -> None:
        LOGGER.info("backup.skipped", job=result.job_name, reason=result.error_type)
