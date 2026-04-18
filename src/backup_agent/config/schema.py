from __future__ import annotations

import re
from pathlib import Path
from typing import Literal

from apscheduler.triggers.cron import CronTrigger
from pydantic import BaseModel, Field, field_validator, model_validator

from backup_agent.config import defaults
from backup_agent.engine.exclusion import glob_to_regex_bytes
from backup_agent.errors import ConfigError

JOB_NAME_RE = re.compile(r"^[a-zA-Z0-9_-]{1,64}$")


class ExcludeRules(BaseModel):
    file_globs: list[str] = Field(default_factory=list)
    dir_globs: list[str] = Field(default_factory=list)
    regexes: list[str] = Field(default_factory=list)
    path_prefixes: list[str] = Field(default_factory=list)

    @field_validator("file_globs", "dir_globs")
    @classmethod
    def _validate_globs(cls, value: list[str]) -> list[str]:
        for pattern in value:
            try:
                glob_to_regex_bytes(pattern.encode("utf-8"))
            except Exception as exc:  # pragma: no cover - defensive
                raise ValueError(f"invalid glob pattern: {pattern!r}") from exc
        return value

    @field_validator("regexes")
    @classmethod
    def _validate_regex(cls, value: list[str]) -> list[str]:
        for pattern in value:
            try:
                re.compile(pattern)
            except re.error as exc:
                raise ValueError(f"invalid regex pattern: {pattern!r}") from exc
        return value

    @field_validator("path_prefixes")
    @classmethod
    def _normalize_prefixes(cls, value: list[str]) -> list[str]:
        normalized: list[str] = []
        for prefix in value:
            if prefix.startswith("/"):
                raise ValueError(f"path_prefix must be relative: {prefix!r}")
            if prefix and not prefix.endswith("/"):
                prefix += "/"
            normalized.append(prefix)
        return normalized


class Retention(BaseModel):
    keep_days: int = Field(default=defaults.DEFAULT_RETENTION_KEEP_DAYS, ge=0)
    keep_count: int = Field(default=defaults.DEFAULT_RETENTION_KEEP_COUNT, ge=0)
    cleanup_interval_seconds: int = Field(default=defaults.DEFAULT_CLEANUP_INTERVAL_SECONDS, ge=60)


class Schedule(BaseModel):
    interval_seconds: int | None = Field(default=None, ge=60)
    cron: str | None = None

    @field_validator("cron")
    @classmethod
    def _validate_cron(cls, value: str | None) -> str | None:
        if value is None:
            return value
        try:
            CronTrigger.from_crontab(value)
        except ValueError as exc:
            raise ValueError(f"invalid cron expression: {value!r}") from exc
        return value

    @model_validator(mode="after")
    def _exactly_one(self) -> Schedule:
        if (self.interval_seconds is None) == (self.cron is None):
            raise ValueError("schedule must set exactly one of interval_seconds / cron")
        return self


class JobConfig(BaseModel):
    name: str
    source: Path
    destination: Path
    schedule: Schedule
    retention: Retention = Field(default_factory=Retention)
    exclude: ExcludeRules = Field(default_factory=ExcludeRules)
    enabled: bool = True
    archive_name_template: str = defaults.DEFAULT_ARCHIVE_TEMPLATE
    timestamp_format: str = defaults.DEFAULT_TIMESTAMP_FORMAT
    compression_level: int = Field(default=defaults.DEFAULT_COMPRESSION_LEVEL, ge=1, le=22)
    compression_threads: int = Field(default=defaults.DEFAULT_COMPRESSION_THREADS, ge=0)
    min_free_bytes: int = Field(default=defaults.DEFAULT_MIN_FREE_BYTES, ge=0)
    min_free_percent: float = Field(default=defaults.DEFAULT_MIN_FREE_PERCENT, ge=0.0, le=100.0)
    follow_symlinks: bool = defaults.DEFAULT_FOLLOW_SYMLINKS
    one_file_system: bool = defaults.DEFAULT_ONE_FILE_SYSTEM
    run_on_start: bool = False

    @field_validator("name")
    @classmethod
    def _validate_name(cls, value: str) -> str:
        if not JOB_NAME_RE.match(value):
            raise ValueError(f"invalid job name: {value!r}")
        return value

    @field_validator("source", "destination")
    @classmethod
    def _absolute_paths(cls, value: Path) -> Path:
        if not value.is_absolute():
            raise ValueError(f"path must be absolute: {value}")
        return value

    @model_validator(mode="after")
    def _validate_source_destination(self) -> JobConfig:
        if self.source == self.destination:
            raise ValueError("source == destination")
        try:
            self.destination.relative_to(self.source)
        except ValueError:
            return self
        raise ValueError("destination must not be inside source")


class AgentConfig(BaseModel):
    state_file: Path = Path("/var/lib/backup-agent/state.json")
    lock_dir: Path = Path("/var/lib/backup-agent/locks")
    log_file: Path = Path("/var/log/backup-agent/agent.log")
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    log_max_bytes: int = Field(default=50 << 20, ge=1 << 20)
    log_backup_count: int = Field(default=10, ge=1)
    timezone: str = "Asia/Shanghai"
    scheduler_max_workers: int = Field(default=4, ge=1)
    scheduler_misfire_grace_sec: int = Field(default=3600, ge=0)
    manifest_include_entries: bool = False
    shutdown_timeout_sec: int = Field(default=600, ge=1)


class DefaultsConfig(BaseModel):
    compression_level: int = Field(default=defaults.DEFAULT_COMPRESSION_LEVEL, ge=1, le=22)
    compression_threads: int = Field(default=defaults.DEFAULT_COMPRESSION_THREADS, ge=0)
    retention_keep_days: int = Field(default=defaults.DEFAULT_RETENTION_KEEP_DAYS, ge=0)
    retention_keep_count: int = Field(default=defaults.DEFAULT_RETENTION_KEEP_COUNT, ge=0)
    min_free_bytes: int = Field(default=defaults.DEFAULT_MIN_FREE_BYTES, ge=0)
    min_free_percent: float = Field(default=defaults.DEFAULT_MIN_FREE_PERCENT, ge=0.0, le=100.0)
    follow_symlinks: bool = defaults.DEFAULT_FOLLOW_SYMLINKS
    one_file_system: bool = defaults.DEFAULT_ONE_FILE_SYSTEM
    archive_name_template: str = defaults.DEFAULT_ARCHIVE_TEMPLATE
    timestamp_format: str = defaults.DEFAULT_TIMESTAMP_FORMAT


class AppConfig(BaseModel):
    agent: AgentConfig = Field(default_factory=AgentConfig)
    defaults: DefaultsConfig = Field(default_factory=DefaultsConfig)
    jobs: list[JobConfig]

    @field_validator("jobs")
    @classmethod
    def _validate_jobs(cls, value: list[JobConfig]) -> list[JobConfig]:
        names = [job.name for job in value]
        if len(names) != len(set(names)):
            raise ValueError("duplicate job names")
        if not value:
            raise ValueError("at least one job required")
        return value


def format_validation_error(exc: Exception) -> ConfigError:
    from pydantic import ValidationError

    if isinstance(exc, ValidationError):
        details = "; ".join(f"{'.'.join(str(part) for part in item['loc'])}: {item['msg']}" for item in exc.errors())
        return ConfigError(f"configuration validation failed: {details}")
    return ConfigError(str(exc))
