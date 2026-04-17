from __future__ import annotations

from dataclasses import dataclass


@dataclass
class BackupStats:
    file_count: int = 0
    dir_count: int = 0
    symlink_count: int = 0
    excluded_count: int = 0
    skipped_error_count: int = 0
    total_source_bytes: int = 0
    archive_size: int = 0
    duration_seconds: float = 0.0
