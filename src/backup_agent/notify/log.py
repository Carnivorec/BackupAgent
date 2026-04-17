from __future__ import annotations

import logging

from backup_agent.notify.base import Notifier

LOGGER = logging.getLogger(__name__)


class LogNotifier(Notifier):
    def on_success(self, job, result) -> None:
        LOGGER.info('backup.success job=%s archive=%s', result.job_name, result.archive_path)

    def on_failure(self, job, result) -> None:
        LOGGER.warning('backup.failed job=%s error=%s', result.job_name, result.error_message)

    def on_skipped(self, job, result) -> None:
        LOGGER.info('backup.skipped job=%s reason=%s', result.job_name, result.error_type)
