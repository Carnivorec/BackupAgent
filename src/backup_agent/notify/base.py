from __future__ import annotations

import abc
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from backup_agent.config.schema import JobConfig
    from backup_agent.jobs.runner import JobResult


class Notifier(abc.ABC):
    @abc.abstractmethod
    def on_success(self, job: JobConfig, result: JobResult) -> None:
        raise NotImplementedError

    @abc.abstractmethod
    def on_failure(self, job: JobConfig, result: JobResult) -> None:
        raise NotImplementedError

    @abc.abstractmethod
    def on_skipped(self, job: JobConfig, result: JobResult) -> None:
        raise NotImplementedError
