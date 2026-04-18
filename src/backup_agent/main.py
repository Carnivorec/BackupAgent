from __future__ import annotations

from pathlib import Path

import structlog

from backup_agent.config.loader import load_config, reload_config
from backup_agent.config.schema import AppConfig
from backup_agent.jobs.runner import JobRunner
from backup_agent.logging.setup import setup_logging
from backup_agent.notify.log import LogNotifier
from backup_agent.scheduler.manager import SchedulerManager
from backup_agent.signals import install_handlers
from backup_agent.state.store import StateStore
from backup_agent.storage.local import LocalStorage

LOGGER = structlog.get_logger(__name__)


def build_runtime(config_path: Path) -> tuple[AppConfig, SchedulerManager]:
    cfg = load_config(config_path)
    setup_logging(cfg.agent)
    LOGGER.info("agent.config.loaded", config_path=str(config_path), jobs=len(cfg.jobs))
    state = StateStore(cfg.agent.state_file)
    notifier = LogNotifier()
    runner = JobRunner(cfg, state, notifier, lambda job: LocalStorage(job.destination))
    scheduler = SchedulerManager(cfg, runner)
    return cfg, scheduler


def run_daemon(config_path: Path) -> int:
    cfg, scheduler = build_runtime(config_path)
    LOGGER.info("agent.start", config_path=str(config_path), jobs=len(cfg.jobs))

    def _reload() -> None:
        nonlocal cfg
        new_cfg = reload_config(config_path, cfg)
        if new_cfg is cfg:
            LOGGER.error("agent.config.reload.fail", config_path=str(config_path))
            return
        cfg = new_cfg
        setup_logging(cfg.agent)
        scheduler.runner.reconfigure(cfg, StateStore(cfg.agent.state_file))
        scheduler.reconfigure(cfg)
        scheduler.reschedule_all(new_cfg.jobs)
        LOGGER.info("agent.config.reload.ok", config_path=str(config_path), jobs=len(cfg.jobs))

    install_handlers(scheduler, _reload)
    scheduler.register_all(cfg.jobs)
    try:
        scheduler.start()
    finally:
        LOGGER.info("agent.stop", config_path=str(config_path))
    return 0
