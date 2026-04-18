from __future__ import annotations

import json
from pathlib import Path
from typing import TYPE_CHECKING, Any, cast

from backup_agent.state.lock import FileLock
from backup_agent.utils.fs import atomic_write_bytes
from backup_agent.utils.time import utcnow

if TYPE_CHECKING:
    from backup_agent.jobs.runner import JobResult


class StateStore:
    def __init__(self, path: Path) -> None:
        self._path = path

    def load(self) -> dict[str, dict[str, Any]]:
        if not self._path.exists():
            return {}
        try:
            payload = json.loads(self._path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {}
        jobs = payload.get("jobs")
        if not isinstance(jobs, dict):
            return {}
        return cast(dict[str, dict[str, Any]], jobs)

    def update(self, result: JobResult) -> None:
        with FileLock(self._path.with_suffix(self._path.suffix + ".lock"), blocking=True):
            jobs = self.load()
            state = jobs.get(
                result.job_name,
                {
                    "consecutive_failures": 0,
                    "total_runs": 0,
                    "total_success": 0,
                },
            )
            state["last_run_at"] = result.started_at.isoformat()
            state["last_finished_at"] = result.finished_at.isoformat()
            state["last_status"] = result.status
            state["last_archive"] = result.archive_path.name if result.archive_path else None
            state["last_archive_size_bytes"] = result.archive_size_bytes
            state["last_duration_seconds"] = (result.finished_at - result.started_at).total_seconds()
            state["last_file_count"] = result.file_count
            state["last_excluded_count"] = result.excluded_count
            state["last_error"] = result.error_message
            state["total_runs"] = int(state.get("total_runs", 0)) + 1
            if result.status == "success":
                state["total_success"] = int(state.get("total_success", 0)) + 1
                state["consecutive_failures"] = 0
            elif result.status == "failed":
                state["total_success"] = int(state.get("total_success", 0))
                state["consecutive_failures"] = int(state.get("consecutive_failures", 0)) + 1
            else:
                state["total_success"] = int(state.get("total_success", 0))
                state["consecutive_failures"] = int(state.get("consecutive_failures", 0))
            jobs[result.job_name] = state
            payload = {
                "version": 1,
                "updated_at": utcnow().isoformat(),
                "jobs": jobs,
            }
            atomic_write_bytes(self._path, json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8"))

    def get(self, job_name: str) -> dict[str, Any] | None:
        return self.load().get(job_name)
