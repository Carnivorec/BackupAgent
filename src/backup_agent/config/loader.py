from __future__ import annotations

import logging
import os
import tomllib
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from backup_agent.config.schema import AppConfig, DefaultsConfig, JobConfig, format_validation_error
from backup_agent.errors import ConfigError, SourceUnavailableError
from backup_agent.utils.fs import ensure_dir, is_within

LOGGER = logging.getLogger(__name__)


def load_config(path: Path) -> AppConfig:
    raw = _read_toml(path)
    return _build_config(raw, strict_source_checks=True)


def reload_config(path: Path, old: AppConfig) -> AppConfig:
    try:
        raw = _read_toml(path)
        return _build_config(raw, strict_source_checks=False)
    except ConfigError as exc:
        LOGGER.error("config reload failed: %s", exc)
        return old


def _read_toml(path: Path) -> dict[str, Any]:
    try:
        with path.open("rb") as handle:
            return tomllib.load(handle)
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"TOML parse error: {exc}") from exc
    except OSError as exc:
        raise ConfigError(f"failed to read config {path}: {exc}") from exc


def _build_config(raw: dict[str, Any], *, strict_source_checks: bool) -> AppConfig:
    merged = dict(raw)
    try:
        defaults = DefaultsConfig.model_validate(merged.get("defaults", {}))
        merged["defaults"] = defaults.model_dump()
        merged["jobs"] = [_merge_job_defaults(defaults, item) for item in merged.get("jobs", [])]
        config = AppConfig.model_validate(merged)
    except (ValidationError, ValueError) as exc:
        raise format_validation_error(exc) from exc
    _validate_job_paths(config, strict_source_checks=strict_source_checks)
    _validate_template_collisions(config.jobs)
    return config


def _merge_job_defaults(defaults: DefaultsConfig, job_raw: dict[str, Any]) -> dict[str, Any]:
    merged = dict(job_raw)
    merged.setdefault("compression_level", defaults.compression_level)
    merged.setdefault("compression_threads", defaults.compression_threads)
    merged.setdefault("min_free_bytes", defaults.min_free_bytes)
    merged.setdefault("min_free_percent", defaults.min_free_percent)
    merged.setdefault("follow_symlinks", defaults.follow_symlinks)
    merged.setdefault("one_file_system", defaults.one_file_system)
    merged.setdefault("archive_name_template", defaults.archive_name_template)
    merged.setdefault("timestamp_format", defaults.timestamp_format)

    retention = dict(merged.get("retention", {}))
    retention.setdefault("keep_days", defaults.retention_keep_days)
    retention.setdefault("keep_count", defaults.retention_keep_count)
    merged["retention"] = retention
    return merged


def _validate_job_paths(config: AppConfig, *, strict_source_checks: bool) -> None:
    for job in config.jobs:
        if strict_source_checks:
            if not job.source.exists() or not job.source.is_dir() or not os.access(job.source, os.R_OK):
                raise SourceUnavailableError(f"source is not readable: {job.source}")
        elif not job.source.exists():
            LOGGER.warning("source missing during reload: %s", job.source)
        ensure_dir(job.destination)
        if not os.access(job.destination, os.W_OK):
            raise ConfigError(f"destination is not writable: {job.destination}")
        if is_within(job.destination, job.source):
            raise ConfigError("destination must not be inside source")


def _validate_template_collisions(jobs: list[JobConfig]) -> None:
    seen: dict[tuple[Path, str], str] = {}
    for job in jobs:
        key = (job.destination, job.archive_name_template)
        if "{job}" not in job.archive_name_template and key in seen:
            raise ConfigError(
                "archive_name_template collision detected for shared destination",
                context={
                    "destination": str(job.destination),
                    "template": job.archive_name_template,
                    "jobs": [seen[key], job.name],
                },
            )
        seen[key] = job.name
