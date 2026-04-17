from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

from backup_agent.config.schema import AgentConfig, AppConfig, ExcludeRules, JobConfig, Retention, Schedule
from backup_agent.state.lock import FileLock
from backup_agent.state.store import StateStore
from backup_agent.storage.local import LocalStorage


class RecordingNotifier:
    def __init__(self) -> None:
        self.success: list[str] = []
        self.failure: list[str] = []
        self.skipped: list[str] = []

    def on_success(self, job, result) -> None:
        self.success.append(result.job_name)

    def on_failure(self, job, result) -> None:
        self.failure.append(result.job_name)

    def on_skipped(self, job, result) -> None:
        self.skipped.append(result.job_name)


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
        retention=Retention(keep_count=1, keep_days=0, cleanup_interval_seconds=3600),
        exclude=ExcludeRules(),
        min_free_bytes=0,
        min_free_percent=0.0,
    )


def make_config(tmp_path: Path, job: JobConfig) -> AppConfig:
    return AppConfig(
        agent=AgentConfig(
            state_file=tmp_path / "state.json",
            lock_dir=tmp_path / "locks",
            log_file=tmp_path / "agent.log",
        ),
        jobs=[job],
    )


def test_job_runner_runs_backup_updates_state_and_notifies(tmp_path: Path) -> None:
    from backup_agent.jobs.runner import JobRunner

    job = make_job(tmp_path)
    (job.source / "hello.txt").write_text("world", encoding="utf-8")
    cfg = make_config(tmp_path, job)
    state = StateStore(cfg.agent.state_file)
    notifier = RecordingNotifier()
    runner = JobRunner(cfg, state, notifier, lambda current_job: LocalStorage(current_job.destination))

    result = runner.run(job)

    assert result.status == "success"
    assert result.archive_path is not None and result.archive_path.exists()
    assert state.load()["demo"]["last_status"] == "success"
    assert notifier.success == ["demo"]


def test_job_runner_returns_skipped_when_lock_is_held(tmp_path: Path) -> None:
    from backup_agent.jobs.runner import JobRunner

    job = make_job(tmp_path)
    cfg = make_config(tmp_path, job)
    state = StateStore(cfg.agent.state_file)
    notifier = RecordingNotifier()
    runner = JobRunner(cfg, state, notifier, lambda current_job: LocalStorage(current_job.destination))
    lock_path = cfg.agent.lock_dir / "demo.lock"

    with FileLock(lock_path, blocking=True):
        result = runner.run(job)

    assert result.status == "skipped"
    assert result.error_type == "AlreadyRunning"
    assert notifier.skipped == ["demo"]


def test_job_runner_cleanup_uses_retention_cleaner(tmp_path: Path) -> None:
    from backup_agent.jobs.runner import JobRunner

    job = make_job(tmp_path)
    cfg = make_config(tmp_path, job)
    state = StateStore(cfg.agent.state_file)
    notifier = RecordingNotifier()
    runner = JobRunner(cfg, state, notifier, lambda current_job: LocalStorage(current_job.destination))

    old_archive = job.destination / "demo-20260415T010203.tar.zst"
    new_archive = job.destination / "demo-20260417T010203.tar.zst"
    old_archive.write_bytes(b"old")
    new_archive.write_bytes(b"new")
    Path(str(old_archive) + ".sha256").write_text("sha", encoding="utf-8")
    Path(str(old_archive) + ".manifest.json").write_text("{}", encoding="utf-8")
    Path(str(new_archive) + ".sha256").write_text("sha", encoding="utf-8")
    Path(str(new_archive) + ".manifest.json").write_text("{}", encoding="utf-8")
    old_mtime = (datetime.now(tz=UTC) - timedelta(days=3)).timestamp()
    new_mtime = (datetime.now(tz=UTC) - timedelta(days=1)).timestamp()
    old_archive.touch()
    new_archive.touch()
    import os

    os.utime(old_archive, (old_mtime, old_mtime))
    os.utime(new_archive, (new_mtime, new_mtime))

    runner.cleanup(job)

    assert (job.destination / ".delete" / old_archive.name).exists()
