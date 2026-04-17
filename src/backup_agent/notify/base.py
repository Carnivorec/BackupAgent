from __future__ import annotations

import abc


class Notifier(abc.ABC):
    @abc.abstractmethod
    def on_success(self, job, result) -> None:
        raise NotImplementedError

    @abc.abstractmethod
    def on_failure(self, job, result) -> None:
        raise NotImplementedError

    @abc.abstractmethod
    def on_skipped(self, job, result) -> None:
        raise NotImplementedError
