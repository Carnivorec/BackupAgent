from __future__ import annotations

import os
from datetime import UTC, datetime, timedelta
from pathlib import Path

from backup_agent.config.schema import ExcludeRules, JobConfig, Retention, Schedule
from backup_agent.storage.local import LocalStorage


def make_job(tmp_path: Path, *, keep_days: int = 0, keep_count: int = 2) -> JobConfig:
    source = tmp_path / "source"
    destination = tmp_path / "archives"
    source.mkdir(exist_ok=True)
    destination.mkdir(exist_ok=True)
    return JobConfig(
        name="demo",
        source=source,
        destination=destination,
        schedule=Schedule(interval_seconds=3600),
        retention=Retention(keep_days=keep_days, keep_count=keep_count, cleanup_interval_seconds=3600),
        exclude=ExcludeRules(),
    )


def create_archive(path: Path, *, age_days: int) -> None:
    path.write_bytes(b"payload")
    Path(str(path) + ".sha256").write_text("sha", encoding="utf-8")
    Path(str(path) + ".manifest.json").write_text("{}", encoding="utf-8")
    mtime = (datetime.now(tz=UTC) - timedelta(days=age_days)).timestamp()
    os.utime(path, (mtime, mtime))


def test_retention_cleaner_keeps_latest_archives_and_moves_old_ones(tmp_path: Path) -> None:
    from backup_agent.retention.cleaner import RetentionCleaner

    job = make_job(tmp_path, keep_count=2)
    storage = LocalStorage(job.destination)
    create_archive(job.destination / "demo-20260415T010203.tar.zst", age_days=3)
    create_archive(job.destination / "demo-20260416T010203.tar.zst", age_days=2)
    create_archive(job.destination / "demo-20260417T010203.tar.zst", age_days=1)

    deleted = RetentionCleaner(job, storage).run()

    assert [path.name for path in deleted] == ["demo-20260415T010203.tar.zst"]
    assert (job.destination / ".delete" / "demo-20260415T010203.tar.zst").exists()
    assert (job.destination / "demo-20260416T010203.tar.zst").exists()
    assert (job.destination / "demo-20260417T010203.tar.zst").exists()


def test_retention_cleaner_applies_keep_days_and_keep_count_union(tmp_path: Path) -> None:
    from backup_agent.retention.cleaner import RetentionCleaner

    job = make_job(tmp_path, keep_days=5, keep_count=2)
    storage = LocalStorage(job.destination)
    create_archive(job.destination / "demo-20260410T010203.tar.zst", age_days=7)
    create_archive(job.destination / "demo-20260412T010203.tar.zst", age_days=6)
    create_archive(job.destination / "demo-20260416T010203.tar.zst", age_days=2)
    create_archive(job.destination / "demo-20260417T010203.tar.zst", age_days=1)

    deleted = RetentionCleaner(job, storage).run()

    assert sorted(path.name for path in deleted) == [
        "demo-20260410T010203.tar.zst",
        "demo-20260412T010203.tar.zst",
    ]


def test_retention_cleaner_only_deletes_archives_for_current_job_in_shared_destination(tmp_path: Path) -> None:
    from backup_agent.retention.cleaner import RetentionCleaner

    shared_destination = tmp_path / "archives"
    job = make_job(tmp_path, keep_count=1)
    other_source = tmp_path / "other-source"
    other_source.mkdir()
    job = job.model_copy(update={"destination": shared_destination})
    other_job = JobConfig(
        name="other",
        source=other_source,
        destination=shared_destination,
        schedule=Schedule(interval_seconds=3600),
        retention=Retention(keep_days=0, keep_count=1, cleanup_interval_seconds=3600),
        exclude=ExcludeRules(),
    )
    storage = LocalStorage(shared_destination)

    create_archive(shared_destination / "demo-20260415T010203.tar.zst", age_days=3)
    create_archive(shared_destination / "other-20260416T010203.tar.zst", age_days=2)
    create_archive(shared_destination / "demo-20260417T010203.tar.zst", age_days=1)

    deleted = RetentionCleaner(job, storage).run()

    assert [path.name for path in deleted] == ["demo-20260415T010203.tar.zst"]
    assert (shared_destination / "other-20260416T010203.tar.zst").exists()
    assert (shared_destination / "demo-20260417T010203.tar.zst").exists()
    assert other_job.destination == job.destination
