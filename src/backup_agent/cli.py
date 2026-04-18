from __future__ import annotations

import os
from pathlib import Path

import click

import backup_agent.main as main_module
from backup_agent.config.loader import load_config
from backup_agent.config.schema import AppConfig, JobConfig
from backup_agent.engine.exclusion import Excluder
from backup_agent.engine.walker import walk
from backup_agent.jobs.runner import JobRunner
from backup_agent.notify.log import LogNotifier
from backup_agent.state.store import StateStore
from backup_agent.storage.local import LocalStorage
from backup_agent.utils.humanize import humanize_bytes


@click.group()
@click.option(
    "--config",
    "-c",
    "config_path",
    default="/etc/backup-agent/config.toml",
    type=click.Path(dir_okay=False, path_type=Path),
)
@click.pass_context
def cli(ctx: click.Context, config_path: Path) -> None:
    ctx.ensure_object(dict)
    ctx.obj["config_path"] = config_path


@cli.command()
@click.pass_context
def run(ctx: click.Context) -> None:
    raise SystemExit(main_module.run_daemon(ctx.obj["config_path"]))


@cli.command()
@click.pass_context
def validate(ctx: click.Context) -> None:
    load_config(ctx.obj["config_path"])
    click.echo("配置有效")


@cli.command("run-once")
@click.option("--job", "job_name", required=True)
@click.pass_context
def run_once(ctx: click.Context, job_name: str) -> None:
    cfg = load_config(ctx.obj["config_path"])
    state = StateStore(cfg.agent.state_file)
    runner = JobRunner(cfg, state, LogNotifier(), lambda job: LocalStorage(job.destination))
    job = _get_job(cfg, job_name)
    result = runner.run(job)
    click.echo(f"{result.job_name}: {result.status}")
    if result.status == "failed":
        raise SystemExit(2)


@cli.command()
@click.option("--job", "job_name", required=True)
@click.option("--limit", type=int, default=200)
@click.pass_context
def dryrun(ctx: click.Context, job_name: str, limit: int) -> None:
    cfg = load_config(ctx.obj["config_path"])
    job = _get_job(cfg, job_name)
    excluder = Excluder(job.exclude)
    included: list[str] = []
    excluded: list[str] = []

    def on_error(path: bytes, exc: BaseException) -> None:
        return None

    for entry in walk(job.source, excluder, job.follow_symlinks, job.one_file_system, on_error):
        included.append(os.fsdecode(entry.rel_path))
        if len(included) >= limit:
            break

    for path in sorted(job.source.rglob("*")):
        if len(excluded) >= limit:
            break
        rel = path.relative_to(job.source).as_posix().encode("utf-8")
        matched = excluder.match_dir(rel) if path.is_dir() else excluder.match_file(rel)
        if matched:
            excluded.append(rel.decode("utf-8", errors="surrogateescape"))

    click.echo("包含:")
    for item in included:
        click.echo(f"  {item}")
    click.echo("排除:")
    for item in excluded:
        click.echo(f"  {item}")


@cli.command()
@click.pass_context
def status(ctx: click.Context) -> None:
    cfg = load_config(ctx.obj["config_path"])
    state = StateStore(cfg.agent.state_file).load()
    for job in cfg.jobs:
        job_state = state.get(job.name)
        if not job_state:
            click.echo(f"{job.name}: never-run")
            continue
        size_bytes = int(job_state.get("last_archive_size_bytes", 0) or 0)
        click.echo(
            f"{job.name}: {job_state['last_status']} "
            f"archive={job_state.get('last_archive')} "
            f"size={humanize_bytes(size_bytes)} "
            f"last_run={job_state.get('last_run_at')} "
            f"duration={job_state.get('last_duration_seconds')}s"
        )


def _get_job(cfg: AppConfig, job_name: str) -> JobConfig:
    for job in cfg.jobs:
        if job.name == job_name:
            return job
    raise click.ClickException(f"unknown job: {job_name}")
