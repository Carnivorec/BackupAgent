from __future__ import annotations

import hashlib
import json
import socket
from collections.abc import Iterable
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING

import zstandard

from backup_agent.config.schema import JobConfig
from backup_agent.utils.fs import atomic_write_bytes

if TYPE_CHECKING:
    from backup_agent.engine.backup import BackupStats


@dataclass(frozen=True)
class ManifestEntry:
    rel_path: str
    size: int
    mtime: float
    kind: str


def write_manifest(
    archive_path: Path,
    job: JobConfig,
    stats: BackupStats,
    started_at: datetime,
    finished_at: datetime,
    archive_sha256: str,
) -> Path:
    manifest_path = Path(str(archive_path) + ".manifest.json")
    payload = {
        "version": 1,
        "job": job.name,
        "host": socket.gethostname(),
        "started_at": started_at.isoformat(),
        "finished_at": finished_at.isoformat(),
        "source": str(job.source),
        "archive": archive_path.name,
        "archive_size": stats.archive_size,
        "archive_sha256": archive_sha256,
        "stats": {
            "file_count": stats.file_count,
            "dir_count": stats.dir_count,
            "symlink_count": stats.symlink_count,
            "excluded_count": stats.excluded_count,
            "skipped_error_count": stats.skipped_error_count,
            "total_source_bytes": stats.total_source_bytes,
        },
        "config_digest": _config_digest(job),
    }
    atomic_write_bytes(manifest_path, json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8"))
    return manifest_path


def write_manifest_entries(archive_path: Path, entries: Iterable[ManifestEntry]) -> Path:
    entries_path = Path(str(archive_path) + ".manifest.ndjson.zst")
    payload = bytearray()
    for entry in entries:
        payload.extend(json.dumps(asdict(entry), ensure_ascii=False).encode("utf-8"))
        payload.extend(b"\n")
    compressed = zstandard.ZstdCompressor().compress(bytes(payload))
    atomic_write_bytes(entries_path, compressed)
    return entries_path


def write_sha256(archive_path: Path) -> Path:
    digest = hashlib.sha256()
    with archive_path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    sha_path = Path(str(archive_path) + ".sha256")
    atomic_write_bytes(sha_path, f"{digest.hexdigest()}  {archive_path.name}\n".encode())
    return sha_path


def _config_digest(job: JobConfig) -> str:
    payload = json.dumps(job.model_dump(mode="json"), ensure_ascii=False, sort_keys=True).encode("utf-8")
    return "sha256:" + hashlib.sha256(payload).hexdigest()
