from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from backup_agent.notify.base import Notifier

LOGGER = logging.getLogger(__name__)

if TYPE_CHECKING:
    from backup_agent.config.schema import JobConfig
    from backup_agent.jobs.runner import JobResult


class LogNotifier(Notifier):
    def on_success(self, job: JobConfig, result: JobResult) -> None:
        LOGGER.info("backup.success job=%s archive=%s", result.job_name, result.archive_path)

    def on_failure(self, job: JobConfig, result: JobResult) -> None:
        LOGGER.warning("backup.failed job=%s error=%s", result.job_name, result.error_message)

    def on_skipped(self, job: JobConfig, result: JobResult) -> None:
        LOGGER.info("backup.skipped job=%s reason=%s", result.job_name, result.error_type)
