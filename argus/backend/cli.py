"""Argus maintenance commands.

Run from the repository root:

    uv run python -m argus.backend.cli sync-models
    uv run python -m argus.backend.cli refresh-issues
    uv run python -m argus.backend.cli scan-jenkins
    uv run python -m argus.backend.cli process-event-queue
    uv run python -m argus.backend.cli snapshot-prod --release scylla-2026.2
"""
import asyncio
import logging
from datetime import timedelta

import click

from argus.backend.db import ScyllaCluster
from argus.backend.models.keyspaces import TABLETS_KEYSPACE
from argus.backend.plugins.loader import all_plugin_models, all_plugin_types
from argus.backend.plugins.sct.events.processor import get_event_processor
from argus.backend.service.build_system_monitor import JenkinsMonitor
from argus.backend.service.github_service import GithubService
from argus.backend.service.jira_service import JiraService
from argus.backend.service.staging_snapshot import KeyspacePair, SnapshotError, SnapshotReport, snapshot_releases
from argus.backend.util.config import Config
from argus.backend.util.console import StatusLine
from argus.backend.util.logsetup import route_logging_to_status_line, setup_application_logging

LOGGER = logging.getLogger(__name__)


@click.group()
def cli():
    config = Config.load_yaml_config()
    setup_application_logging(log_level=config["APP_LOG_LEVEL"])
    ScyllaCluster.get(config)


@cli.command("sync-models")
def sync_models_command():
    main_ks = ScyllaCluster.get().config["SCYLLA_KEYSPACE_NAME"]
    asyncio.run(sync_models(main_ks))


async def sync_models(main_ks: str):
    cluster = ScyllaCluster.get()
    await cluster.sync_core_tables()
    LOGGER.info("Synchronizing plugin types...")
    for user_type in all_plugin_types():
        LOGGER.info("Synchronizing plugin type %s...", user_type.__name__)
        await user_type.sync_type_async()
    cluster.register_coodie_udts()
    LOGGER.info("Synchronizing plugin models...")
    for model in all_plugin_models(True):
        LOGGER.info("Synchronizing plugin model %s...", model.__name__)
        await model.sync_table()

    LOGGER.info("Plugins ready.")
    cluster.sync_additional_schema(all_plugin_models(True))
    click.echo("All models synchronized.")


async def refresh_issues():
    ScyllaCluster.get()
    gh = GithubService()
    j = JiraService()
    await gh.refresh_stale_issues()
    await j.refresh_stale_issues()


@cli.command("refresh-issues")
def refresh_issues_command():
    asyncio.run(refresh_issues())


def format_scan_status(stats: dict) -> str:
    return (f"[{stats['releases']}/{stats['releases_total']}] {stats['release']}"
            f"  jobs {stats['jobs']}"
            f"  groups +{stats['groups_created']}"
            f"  tests +{stats['tests_created']} ~{stats['tests_updated']}")


@cli.command("scan-jenkins")
def scan_jenkins_command():
    status = StatusLine()
    if status.enabled:
        route_logging_to_status_line(status, level=logging.WARNING)
    monitor = JenkinsMonitor()
    monitor.on_progress = lambda stats: status.set(format_scan_status(stats))
    try:
        asyncio.run(monitor.collect())
    finally:
        monitor.report_progress(force=True)
        status.finish()
    click.echo("Done.")


@cli.command("process-event-queue")
@click.option("--min-age", default=600, show_default=True, type=click.IntRange(min=0),
              help="Seconds a queued event waits for its background task before the sweep takes it.")
def process_event_queue_command(min_age: int):
    processed = asyncio.run(get_event_processor().sweep(timedelta(seconds=min_age)))
    click.echo(f"Processed {processed} queued events.")


def format_snapshot_status(report: SnapshotReport) -> str:
    return f"units {report.units}  rows {sum(report.rows.values())}  failed {len(report.failed)}"


@cli.command("snapshot-prod")
@click.option("--release", "releases", multiple=True, required=True,
              help="Release name to copy with all its runs, e.g. scylla-2026.2. Repeat for more.")
@click.option("--source-keyspace", default="argus", show_default=True, help="Production main keyspace.")
@click.option("--source-tablets-keyspace", default=TABLETS_KEYSPACE, show_default=True,
              help="Production tablets keyspace.")
@click.option("--concurrency", default=64, show_default=True, type=click.IntRange(min=1),
              help="Requests in flight against the cluster, reads and writes together.")
def snapshot_prod_command(releases: tuple[str, ...], source_keyspace: str, source_tablets_keyspace: str,
                          concurrency: int):
    """Copy the production catalog and the named releases into this config's keyspaces."""
    cluster = ScyllaCluster.get()
    destination = KeyspacePair(main=cluster.config["SCYLLA_KEYSPACE_NAME"], tablets=cluster.tablets_keyspace)
    status = StatusLine()
    if status.enabled:
        route_logging_to_status_line(status, level=logging.WARNING)
    try:
        report = asyncio.run(snapshot_releases(
            releases, source=KeyspacePair(main=source_keyspace, tablets=source_tablets_keyspace),
            destination=destination, concurrency=concurrency,
            on_progress=lambda progress: status.set(format_snapshot_status(progress))))
    except SnapshotError as exc:
        status.finish()
        click.echo(str(exc), err=True)
        raise SystemExit(1) from exc
    status.finish()
    for table, rows in sorted(report.rows.items()):
        click.echo(f"{table:40} {rows:>10}")
    for table, reason in sorted(report.skipped.items()):
        click.echo(f"skipped {table}: {reason}")
    for failure in report.failed:
        click.echo(f"failed {failure}", err=True)
    if report.failed:
        raise SystemExit(1)


if __name__ == "__main__":
    cli()
