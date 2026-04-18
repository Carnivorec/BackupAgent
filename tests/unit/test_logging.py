from __future__ import annotations

import json
import logging
from datetime import UTC, datetime
from pathlib import Path

from backup_agent.config.schema import AgentConfig, ExcludeRules, JobConfig, Retention, Schedule
from backup_agent.jobs.runner import JobResult


def test_log_notifier_emits_json_event_lines(tmp_path: Path) -> None:
    from backup_agent.logging.setup import setup_logging
    from backup_agent.notify.log import LogNotifier

    log_path = tmp_path / "agent.log"
    setup_logging(
        AgentConfig(
            log_file=log_path,
            log_level="INFO",
            log_max_bytes=1 << 20,
            log_backup_count=3,
        )
    )
    source = tmp_path / "source"
    destination = tmp_path / "archives"
    source.mkdir()
    destination.mkdir()
    job = JobConfig(
        name="demo",
        source=source,
        destination=destination,
        schedule=Schedule(interval_seconds=3600),
        retention=Retention(),
        exclude=ExcludeRules(),
    )
    result = JobResult(
        job_name="demo",
        started_at=datetime(2026, 4, 17, 1, 0, 0, tzinfo=UTC),
        finished_at=datetime(2026, 4, 17, 1, 2, 0, tzinfo=UTC),
        status="success",
        archive_path=destination / "demo-20260417T010000.tar.zst",
        archive_size_bytes=128,
        file_count=3,
        excluded_count=1,
        error_type=None,
        error_message=None,
    )

    LogNotifier().on_success(job, result)
    logging.shutdown()

    payload = json.loads(log_path.read_text(encoding="utf-8").strip().splitlines()[-1])
    assert payload["event"] == "backup.success"
    assert payload["job"] == "demo"
    assert payload["size_bytes"] == 128
    assert payload["duration_sec"] == 120.0
