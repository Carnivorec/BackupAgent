from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from apscheduler.executors.pool import ThreadPoolExecutor
from apscheduler.schedulers.blocking import BlockingScheduler
from apscheduler.triggers.cron import CronTrigger

from backup_agent.config.schema import AppConfig, JobConfig, Schedule
from backup_agent.jobs.runner import JobRunner


class SchedulerManager:
    def __init__(self, cfg: AppConfig, runner: JobRunner) -> None:
        self._cfg = cfg
        self._runner = runner
        self._scheduler = BlockingScheduler(
            executors={"default": ThreadPoolExecutor(cfg.agent.scheduler_max_workers)},
            job_defaults={
                "misfire_grace_time": cfg.agent.scheduler_misfire_grace_sec,
                "coalesce": True,
                "max_instances": 1,
            },
            timezone=cfg.agent.timezone,
        )

    def register_all(self, jobs: Sequence[JobConfig]) -> None:
        for job in jobs:
            if not job.enabled:
                continue
            trigger, trigger_kwargs = self._build_trigger(job.schedule)
            self._scheduler.add_job(
                self._runner.run,
                trigger=trigger,
                args=[job],
                id=f"backup:{job.name}",
                replace_existing=True,
                **trigger_kwargs,
            )
            self._scheduler.add_job(
                self._runner.cleanup,
                trigger="interval",
                seconds=job.retention.cleanup_interval_seconds,
                args=[job],
                id=f"cleanup:{job.name}",
                replace_existing=True,
            )
            if job.run_on_start:
                self._scheduler.add_job(
                    self._runner.run,
                    trigger="date",
                    run_date=datetime.now(tz=ZoneInfo(self._cfg.agent.timezone)) + timedelta(seconds=10),
                    args=[job],
                    id=f"startup:{job.name}",
                    replace_existing=True,
                )

    def reschedule_all(self, jobs: Sequence[JobConfig]) -> None:
        for job in list(self._scheduler.get_jobs()):
            self._scheduler.remove_job(job.id)
        self.register_all(jobs)

    def reconfigure(self, cfg: AppConfig) -> None:
        self._cfg = cfg

    def start(self) -> None:
        self._scheduler.start()

    def shutdown(self, wait: bool) -> None:
        if self._scheduler.running:
            self._scheduler.shutdown(wait=wait)

    def job_ids(self) -> list[str]:
        return [job.id for job in self._scheduler.get_jobs()]

    @property
    def runner(self) -> JobRunner:
        return self._runner

    def _build_trigger(self, schedule: Schedule) -> tuple[Any, dict[str, int]]:
        if schedule.interval_seconds is not None:
            return "interval", {"seconds": schedule.interval_seconds}
        return CronTrigger.from_crontab(schedule.cron, timezone=self._cfg.agent.timezone), {}
