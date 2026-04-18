from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace


def build_config(tmp_path: Path, *, suffix: str, jobs: list[str]) -> SimpleNamespace:
    return SimpleNamespace(
        jobs=jobs,
        agent=SimpleNamespace(
            state_file=tmp_path / f"state-{suffix}.json",
            lock_dir=tmp_path / f"locks-{suffix}",
            log_file=tmp_path / f"agent-{suffix}.log",
            log_level="INFO",
            log_max_bytes=1 << 20,
            log_backup_count=3,
            timezone="Asia/Shanghai",
            scheduler_max_workers=2,
            scheduler_misfire_grace_sec=3600,
            manifest_include_entries=False,
            shutdown_timeout_sec=600,
        ),
    )


def test_run_daemon_uses_latest_successful_config_for_subsequent_reloads(tmp_path: Path, monkeypatch) -> None:
    import backup_agent.main as main

    config_path = tmp_path / "config.toml"
    cfg_initial = build_config(tmp_path, suffix="initial", jobs=["job-a"])
    cfg_reloaded = build_config(tmp_path, suffix="reloaded", jobs=["job-b"])
    cfg_reloaded_again = build_config(tmp_path, suffix="reloaded-again", jobs=["job-c"])
    seen_old_configs: list[object] = []
    callbacks: dict[str, object] = {}

    class FakeScheduler:
        def __init__(self) -> None:
            self.rescheduled_jobs: list[list[str]] = []
            self.registered_jobs: list[list[str]] = []
            self.runner = SimpleNamespace(reconfigure=lambda cfg, state: None)

        def register_all(self, jobs) -> None:
            self.registered_jobs.append(list(jobs))

        def reschedule_all(self, jobs) -> None:
            self.rescheduled_jobs.append(list(jobs))

        def reconfigure(self, cfg) -> None:
            return None

        def start(self) -> None:
            reload_cb = callbacks["reload_cb"]
            assert callable(reload_cb)
            reload_cb()
            reload_cb()

    fake_scheduler = FakeScheduler()

    def fake_build_runtime(path: Path):
        assert path == config_path
        return cfg_initial, fake_scheduler

    def fake_install_handlers(scheduler, reload_cb) -> None:
        callbacks["reload_cb"] = reload_cb

    def fake_reload_config(path: Path, old):
        assert path == config_path
        seen_old_configs.append(old)
        return cfg_reloaded if len(seen_old_configs) == 1 else cfg_reloaded_again

    monkeypatch.setattr(main, "build_runtime", fake_build_runtime)
    monkeypatch.setattr(main, "install_handlers", fake_install_handlers)
    monkeypatch.setattr(main, "reload_config", fake_reload_config)

    exit_code = main.run_daemon(config_path)

    assert exit_code == 0
    assert seen_old_configs == [cfg_initial, cfg_reloaded]
    assert fake_scheduler.registered_jobs == [["job-a"]]
    assert fake_scheduler.rescheduled_jobs == [["job-b"], ["job-c"]]
