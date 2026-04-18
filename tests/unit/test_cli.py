from __future__ import annotations

from pathlib import Path

from click.testing import CliRunner


def write_config(path: Path, source: Path, destination: Path) -> Path:
    state_file = path.parent / "state.json"
    lock_dir = path.parent / "locks"
    log_file = path.parent / "agent.log"
    path.write_text(
        f"""
[agent]
state_file = "{state_file.as_posix()}"
lock_dir = "{lock_dir.as_posix()}"
log_file = "{log_file.as_posix()}"

[[jobs]]
name = "demo"
source = "{source.as_posix()}"
destination = "{destination.as_posix()}"
min_free_bytes = 0
min_free_percent = 0

[jobs.schedule]
interval_seconds = 3600
""".strip()
        + "\n",
        encoding="utf-8",
        newline="\n",
    )
    return path


def test_validate_command_returns_zero_for_valid_config(tmp_path: Path) -> None:
    from backup_agent.cli import cli

    runner = CliRunner()
    source = tmp_path / "source"
    destination = tmp_path / "archives"
    source.mkdir()
    config_path = write_config(tmp_path / "config.toml", source, destination)

    result = runner.invoke(cli, ["--config", str(config_path), "validate"])

    assert result.exit_code == 0
    assert "配置有效" in result.output


def test_run_once_and_status_commands_use_state_store(tmp_path: Path) -> None:
    from backup_agent.cli import cli

    runner = CliRunner()
    source = tmp_path / "source"
    destination = tmp_path / "archives"
    source.mkdir()
    (source / "hello.txt").write_text("world", encoding="utf-8")
    config_path = write_config(tmp_path / "config.toml", source, destination)

    run_result = runner.invoke(cli, ["--config", str(config_path), "run-once", "--job", "demo"])
    status_result = runner.invoke(cli, ["--config", str(config_path), "status"])

    assert run_result.exit_code == 0
    assert "success" in run_result.output
    assert status_result.exit_code == 0
    assert "demo" in status_result.output
    assert "success" in status_result.output
    assert "last_run=" in status_result.output
    assert "duration=" in status_result.output
    assert "size=" in status_result.output


def test_dryrun_lists_included_and_excluded_paths(tmp_path: Path) -> None:
    from backup_agent.cli import cli

    runner = CliRunner()
    source = tmp_path / "source"
    destination = tmp_path / "archives"
    source.mkdir()
    (source / "logs").mkdir()
    (source / "logs" / "ignored.log").write_text("ignore", encoding="utf-8")
    (source / "keep.txt").write_text("keep", encoding="utf-8")
    config_path = tmp_path / "config.toml"
    state_file = tmp_path / "state.json"
    lock_dir = tmp_path / "locks"
    log_file = tmp_path / "agent.log"
    config_path.write_text(
        f"""
[agent]
state_file = "{state_file.as_posix()}"
lock_dir = "{lock_dir.as_posix()}"
log_file = "{log_file.as_posix()}"

[[jobs]]
name = "demo"
source = "{source.as_posix()}"
destination = "{destination.as_posix()}"
min_free_bytes = 0
min_free_percent = 0

[jobs.schedule]
interval_seconds = 3600

[jobs.exclude]
path_prefixes = ["logs/"]
file_globs = ["**/*.log"]
""".strip()
        + "\n",
        encoding="utf-8",
        newline="\n",
    )

    result = runner.invoke(cli, ["--config", str(config_path), "dryrun", "--job", "demo", "--limit", "10"])

    assert result.exit_code == 0
    assert "包含" in result.output
    assert "排除" in result.output
    assert "keep.txt" in result.output
    assert "logs" in result.output


def test_run_command_delegates_to_main_module(tmp_path: Path, monkeypatch) -> None:
    from backup_agent.cli import cli

    runner = CliRunner()
    source = tmp_path / "source"
    destination = tmp_path / "archives"
    source.mkdir()
    config_path = write_config(tmp_path / "config.toml", source, destination)
    called = {"value": False}

    def fake_run_daemon(config_path_arg: Path) -> int:
        called["value"] = True
        assert config_path_arg == config_path
        return 0

    monkeypatch.setattr("backup_agent.main.run_daemon", fake_run_daemon)

    result = runner.invoke(cli, ["--config", str(config_path), "run"])

    assert result.exit_code == 0
    assert called["value"] is True
