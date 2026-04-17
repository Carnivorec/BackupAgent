from __future__ import annotations

from pathlib import Path

from backup_agent.config.schema import AgentConfig, AppConfig, ExcludeRules, JobConfig, Retention, Schedule
from backup_agent.jobs.runner import JobRunner
from backup_agent.state.store import StateStore
from backup_agent.storage.local import LocalStorage


class NullNotifier:
    def on_success(self, job, result) -> None:
        return None

    def on_failure(self, job, result) -> None:
        return None

    def on_skipped(self, job, result) -> None:
        return None


def make_job(tmp_path: Path) -> JobConfig:
    source = tmp_path / "source"
    destination = tmp_path / "archives"
    source.mkdir()
    destination.mkdir()
    return JobConfig(
        name="demo",
        source=source,
        destination=destination,
        schedule=Schedule(interval_seconds=3600),
        retention=Retention(),
        exclude=ExcludeRules(),
        min_free_bytes=0,
        min_free_percent=0,
    )


def test_runner_preflight_moves_stale_part_before_new_backup(tmp_path: Path) -> None:
    job = make_job(tmp_path)
    (job.source / "hello.txt").write_text("world", encoding="utf-8")
    stale_part = job.destination / "stale.tar.zst.part"
    stale_part.write_bytes(b"partial")
    cfg = AppConfig(
        agent=AgentConfig(
            state_file=tmp_path / "state.json",
            lock_dir=tmp_path / "locks",
            log_file=tmp_path / "agent.log",
        ),
        jobs=[job],
    )
    runner = JobRunner(
        cfg, StateStore(cfg.agent.state_file), NullNotifier(), lambda current_job: LocalStorage(current_job.destination)
    )

    result = runner.run(job)

    assert result.status == "success"
    assert (job.destination / ".delete" / stale_part.name).exists()
