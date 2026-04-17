from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

from backup_agent.config.schema import ExcludeRules, JobConfig, Retention, Schedule
from backup_agent.engine.backup import BackupStats


def make_job(tmp_path: Path) -> JobConfig:
    source = tmp_path / "source"
    destination = tmp_path / "destination"
    source.mkdir()
    destination.mkdir()
    return JobConfig(
        name="demo",
        source=source,
        destination=destination,
        schedule=Schedule(interval_seconds=3600),
        retention=Retention(),
        exclude=ExcludeRules(),
    )


def test_write_manifest_creates_summary_json(tmp_path: Path) -> None:
    from backup_agent.engine.manifest import write_manifest

    job = make_job(tmp_path)
    archive_path = job.destination / "demo-20260417T010203.tar.zst"
    archive_path.write_bytes(b"payload")
    started_at = datetime(2026, 4, 17, 1, 2, 3, tzinfo=UTC)
    finished_at = datetime(2026, 4, 17, 1, 4, 3, tzinfo=UTC)
    stats = BackupStats(
        file_count=3,
        dir_count=1,
        symlink_count=0,
        excluded_count=2,
        skipped_error_count=1,
        total_source_bytes=128,
        archive_size=archive_path.stat().st_size,
        duration_seconds=120.0,
    )

    manifest_path = write_manifest(
        archive_path=archive_path,
        job=job,
        stats=stats,
        started_at=started_at,
        finished_at=finished_at,
        archive_sha256="deadbeef",
    )

    payload = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert payload["job"] == "demo"
    assert payload["archive"] == archive_path.name
    assert payload["archive_sha256"] == "deadbeef"
    assert payload["stats"]["file_count"] == 3
    assert payload["stats"]["excluded_count"] == 2
    assert payload["source"] == str(job.source)


def test_write_sha256_creates_gnu_compatible_sidecar(tmp_path: Path) -> None:
    from backup_agent.engine.manifest import write_sha256

    archive_path = tmp_path / "demo.tar.zst"
    archive_path.write_bytes(b"payload")

    sha_path = write_sha256(archive_path)

    content = sha_path.read_text(encoding="utf-8")
    assert content.endswith(f"  {archive_path.name}\n")
    assert len(content.split()[0]) == 64
