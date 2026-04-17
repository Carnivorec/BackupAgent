from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Literal


@dataclass(frozen=True)
class JobResult:
    job_name: str
    started_at: datetime
    finished_at: datetime
    status: Literal['success', 'failed', 'skipped']
    archive_path: Path | None
    archive_size_bytes: int
    file_count: int
    excluded_count: int
    error_type: str | None
    error_message: str | None
