from __future__ import annotations

import io
import tarfile
from pathlib import Path

import zstandard

from backup_agent.config.schema import ExcludeRules, JobConfig, Retention, Schedule
from backup_agent.storage.local import LocalStorage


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
        exclude=ExcludeRules(file_globs=["**/*.log"], path_prefixes=["logs/"]),
        archive_name_template="{job}-{timestamp}.tar.zst",
    )


def read_archive_members(path: Path) -> list[str]:
    dctx = zstandard.ZstdDecompressor()
    with path.open("rb") as compressed:
        payload = dctx.stream_reader(compressed).read()
    with tarfile.open(fileobj=io.BytesIO(payload), mode="r:") as archive:
        return sorted(member.name for member in archive.getmembers())


def test_backup_engine_creates_archive_and_sidecars(tmp_path: Path) -> None:
    from backup_agent.engine.backup import BackupEngine

    job = make_job(tmp_path)
    source = job.source
    (source / "logs").mkdir()
    (source / "logs" / "ignored.log").write_text("ignore", encoding="utf-8")
    (source / "nested").mkdir()
    (source / "nested" / "data.txt").write_text("hello", encoding="utf-8")
    (source / "keep.txt").write_text("payload", encoding="utf-8")

    archive_path, stats = BackupEngine(job).run(LocalStorage(job.destination))

    assert archive_path.exists()
    assert Path(str(archive_path) + ".sha256").exists()
    assert Path(str(archive_path) + ".manifest.json").exists()
    assert stats.file_count == 2
    assert stats.excluded_count == 1

    members = read_archive_members(archive_path)
    assert "keep.txt" in members
    assert "nested" in members or "nested/" in members
    assert "nested/data.txt" in members
    assert "logs/ignored.log" not in members
