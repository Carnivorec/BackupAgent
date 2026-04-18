from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler

import structlog

from backup_agent.config.schema import AgentConfig
from backup_agent.utils.fs import ensure_dir


def setup_logging(cfg: AgentConfig) -> None:
    ensure_dir(cfg.log_file.parent)
    handlers: list[logging.Handler] = [logging.StreamHandler()]
    handlers.append(
        RotatingFileHandler(
            filename=cfg.log_file,
            maxBytes=cfg.log_max_bytes,
            backupCount=cfg.log_backup_count,
            encoding="utf-8",
        )
    )
    logging.basicConfig(
        level=getattr(logging, cfg.log_level),
        format="%(message)s",
        handlers=handlers,
        force=True,
    )
    structlog.configure(
        processors=[
            structlog.processors.TimeStamper(fmt="iso", key="time"),
            structlog.processors.add_log_level,
            structlog.stdlib.add_logger_name,
            structlog.processors.JSONRenderer(),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(getattr(logging, cfg.log_level)),
        logger_factory=structlog.stdlib.LoggerFactory(),
    )
