from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

from backup_agent.jobs.runner import JobResult


def build_result(*, status: str, archive_path: Path | None, error_message: str | None = None) -> JobResult:
    started_at = datetime(2026, 4, 17, 1, 2, 3, tzinfo=UTC)
    finished_at = datetime(2026, 4, 17, 1, 4, 3, tzinfo=UTC)
    return JobResult(
        job_name="demo",
        started_at=started_at,
        finished_at=finished_at,
        status=status,
        archive_path=archive_path,
        archive_size_bytes=128 if archive_path else 0,
        file_count=3,
        excluded_count=1,
        error_type="RuntimeError" if error_message else None,
        error_message=error_message,
    )


def test_state_store_updates_counters_and_last_run_metadata(tmp_path: Path) -> None:
    from backup_agent.state.store import StateStore

    state_path = tmp_path / "state.json"
    store = StateStore(state_path)
    archive_path = tmp_path / "demo.tar.zst"
    archive_path.write_bytes(b"payload")

    store.update(build_result(status="success", archive_path=archive_path))
    state = store.load()

    assert state["demo"]["last_status"] == "success"
    assert state["demo"]["last_archive"] == archive_path.name
    assert state["demo"]["consecutive_failures"] == 0
    assert state["demo"]["total_runs"] == 1
    assert state["demo"]["total_success"] == 1


def test_state_store_increments_consecutive_failures(tmp_path: Path) -> None:
    from backup_agent.state.store import StateStore

    store = StateStore(tmp_path / "state.json")
    store.update(build_result(status="failed", archive_path=None, error_message="disk full"))
    store.update(build_result(status="failed", archive_path=None, error_message="disk full"))

    state = store.load()
    assert state["demo"]["last_status"] == "failed"
    assert state["demo"]["consecutive_failures"] == 2
    assert state["demo"]["last_error"] == "disk full"


def test_state_store_ignores_corrupt_file_and_returns_empty_state(tmp_path: Path) -> None:
    from backup_agent.state.store import StateStore

    state_path = tmp_path / "state.json"
    state_path.write_text("not-json", encoding="utf-8")

    store = StateStore(state_path)

    assert store.load() == {}
