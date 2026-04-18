from __future__ import annotations

import textwrap
from pathlib import Path

import pytest

from backup_agent.errors import ConfigError


def toml_path(path: Path) -> str:
    return path.as_posix()


def write_config(path: Path, body: str) -> Path:
    path.write_text(textwrap.dedent(body).strip() + "\n", encoding="utf-8", newline="\n")
    return path


def test_load_config_merges_defaults_and_creates_destination(tmp_path: Path) -> None:
    source = tmp_path / "source"
    source.mkdir()
    destination = tmp_path / "archives"
    config_path = write_config(
        tmp_path / "config.toml",
        f'''
        [agent]
        state_file = "{toml_path(tmp_path / "state.json")}"
        lock_dir = "{toml_path(tmp_path / "locks")}"
        log_file = "{toml_path(tmp_path / "agent.log")}"

        [defaults]
        compression_level = 7
        compression_threads = 2
        retention_keep_days = 14
        retention_keep_count = 3
        min_free_bytes = 2048
        min_free_percent = 7.5
        follow_symlinks = true
        one_file_system = false
        archive_name_template = "{{job}}-{{timestamp}}-{{host}}.tar.zst"
        timestamp_format = "%Y%m%d"

        [[jobs]]
        name = "etc-backup"
        source = "{toml_path(source)}"
        destination = "{toml_path(destination)}"
        run_on_start = true

        [jobs.schedule]
        interval_seconds = 3600
        ''',
    )

    from backup_agent.config.loader import load_config

    config = load_config(config_path)
    job = config.jobs[0]

    assert config.defaults.compression_level == 7
    assert job.compression_level == 7
    assert job.compression_threads == 2
    assert job.retention.keep_days == 14
    assert job.retention.keep_count == 3
    assert job.min_free_bytes == 2048
    assert job.min_free_percent == 7.5
    assert job.follow_symlinks is True
    assert job.one_file_system is False
    assert job.archive_name_template == "{job}-{timestamp}-{host}.tar.zst"
    assert job.timestamp_format == "%Y%m%d"
    assert job.run_on_start is True
    assert destination.is_dir()


def test_load_config_rejects_duplicate_job_names(tmp_path: Path) -> None:
    source_a = tmp_path / "source-a"
    source_b = tmp_path / "source-b"
    destination = tmp_path / "archives"
    source_a.mkdir()
    source_b.mkdir()
    config_path = write_config(
        tmp_path / "config.toml",
        f'''
        [[jobs]]
        name = "dup"
        source = "{toml_path(source_a)}"
        destination = "{toml_path(destination)}"

        [jobs.schedule]
        interval_seconds = 3600

        [[jobs]]
        name = "dup"
        source = "{toml_path(source_b)}"
        destination = "{toml_path(destination)}"

        [jobs.schedule]
        interval_seconds = 7200
        ''',
    )

    from backup_agent.config.loader import load_config

    with pytest.raises(ConfigError, match="duplicate job names"):
        load_config(config_path)


def test_load_config_rejects_destination_inside_source(tmp_path: Path) -> None:
    source = tmp_path / "source"
    source.mkdir()
    destination = source / "archives"
    config_path = write_config(
        tmp_path / "config.toml",
        f'''
        [[jobs]]
        name = "nested"
        source = "{toml_path(source)}"
        destination = "{toml_path(destination)}"

        [jobs.schedule]
        interval_seconds = 3600
        ''',
    )

    from backup_agent.config.loader import load_config

    with pytest.raises(ConfigError, match="destination must not be inside source"):
        load_config(config_path)


def test_load_config_rejects_template_collisions_for_same_destination(tmp_path: Path) -> None:
    source_a = tmp_path / "source-a"
    source_b = tmp_path / "source-b"
    destination = tmp_path / "archives"
    source_a.mkdir()
    source_b.mkdir()
    config_path = write_config(
        tmp_path / "config.toml",
        f'''
        [defaults]
        archive_name_template = "backup-{{timestamp}}.tar.zst"

        [[jobs]]
        name = "job-a"
        source = "{toml_path(source_a)}"
        destination = "{toml_path(destination)}"

        [jobs.schedule]
        interval_seconds = 3600

        [[jobs]]
        name = "job-b"
        source = "{toml_path(source_b)}"
        destination = "{toml_path(destination)}"

        [jobs.schedule]
        interval_seconds = 7200
        ''',
    )

    from backup_agent.config.loader import load_config

    with pytest.raises(ConfigError, match="archive_name_template"):
        load_config(config_path)


def test_reload_config_keeps_previous_config_on_invalid_update(tmp_path: Path) -> None:
    source = tmp_path / "source"
    source.mkdir()
    destination = tmp_path / "archives"
    config_path = write_config(
        tmp_path / "config.toml",
        f'''
        [[jobs]]
        name = "daily"
        source = "{toml_path(source)}"
        destination = "{toml_path(destination)}"

        [jobs.schedule]
        cron = "0 3 * * *"
        ''',
    )

    from backup_agent.config.loader import load_config, reload_config

    original = load_config(config_path)
    write_config(
        config_path,
        f'''
        [[jobs]]
        name = "broken"
        source = "relative/path"
        destination = "{toml_path(destination)}"

        [jobs.schedule]
        cron = "0 3 * * *"
        ''',
    )

    reloaded = reload_config(config_path, original)

    assert reloaded is original


def test_load_config_rejects_invalid_cron_expression(tmp_path: Path) -> None:
    source = tmp_path / "source"
    source.mkdir()
    destination = tmp_path / "archives"
    config_path = write_config(
        tmp_path / "config.toml",
        f'''
        [[jobs]]
        name = "broken-cron"
        source = "{toml_path(source)}"
        destination = "{toml_path(destination)}"

        [jobs.schedule]
        cron = "invalid cron"
        ''',
    )

    from backup_agent.config.loader import load_config

    with pytest.raises(ConfigError, match="cron"):
        load_config(config_path)
