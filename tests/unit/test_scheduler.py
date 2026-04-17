from __future__ import annotations

from pathlib import Path

from backup_agent.config.schema import AgentConfig, AppConfig, ExcludeRules, JobConfig, Retention, Schedule


class DummyRunner:
    def run(self, job) -> None:
        raise AssertionError("scheduler should not execute jobs during registration")

    def cleanup(self, job) -> None:
        raise AssertionError("scheduler should not execute cleanup during registration")


def make_job(tmp_path: Path) -> JobConfig:
    source = tmp_path / "source"
    destination = tmp_path / "archives"
    source.mkdir(exist_ok=True)
    destination.mkdir(exist_ok=True)
    return JobConfig(
        name="demo",
        source=source,
        destination=destination,
        schedule=Schedule(interval_seconds=3600),
        retention=Retention(cleanup_interval_seconds=7200),
        exclude=ExcludeRules(),
        run_on_start=True,
    )


def test_scheduler_manager_registers_backup_cleanup_and_startup_jobs(tmp_path: Path) -> None:
    from backup_agent.scheduler.manager import SchedulerManager

    job = make_job(tmp_path)
    cfg = AppConfig(agent=AgentConfig(scheduler_max_workers=2), jobs=[job])
    manager = SchedulerManager(cfg, DummyRunner())

    manager.register_all(cfg.jobs)

    assert set(manager.job_ids()) == {"backup:demo", "cleanup:demo", "startup:demo"}
    manager.shutdown(wait=False)
