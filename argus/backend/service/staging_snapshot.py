"""Copy production into the staging keyspaces: the whole catalog, and every row of the named releases."""
import asyncio
import json
import logging
from collections import defaultdict
from collections.abc import Awaitable, Callable, Iterable, Iterator, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from functools import partial
from typing import Any
from uuid import UUID

from cassandra import DriverException
from cassandra.cluster import NoHostAvailable
from cassandra.metadata import TableMetadata, protect_name
from coodie.aio import execute_raw
from coodie.exceptions import CoodieError

from argus.backend.db import USED_MODELS, ScyllaCluster
from argus.backend.plugins.loader import AVAILABLE_PLUGINS, all_plugin_models
from argus.backend.plugins.sct.testrun import SCTEventSeverity, SCTTestRun
from argus.backend.service.cost_rollup_service import CostRollupService

LOGGER = logging.getLogger(__name__)

COPY_ERRORS = (DriverException, NoHostAvailable, CoodieError)
TTL_KEY = "snapshot_ttl"


class Scope(StrEnum):
    CATALOG = "catalog"
    RELEASE = "release"
    RUNS = "runs"
    TEST = "test"
    RESULT = "result"
    RUN = "run"
    SCT_RUN = "sct_run"
    SCT_EVENT = "sct_event"
    DERIVED = "derived"
    SKIP = "skip"


TABLE_SCOPES: dict[str, tuple[Scope, str | None]] = {
    "user": (Scope.CATALOG, None),
    "user_oauth_token_v2": (Scope.CATALOG, None),
    "team": (Scope.CATALOG, None),
    "web_file_storage": (Scope.CATALOG, None),
    "argus_release_v2": (Scope.CATALOG, None),
    "argus_group_v2": (Scope.CATALOG, None),
    "argus_test_v2": (Scope.CATALOG, None),
    "argus_user_view": (Scope.CATALOG, None),
    "widget_highlights": (Scope.CATALOG, None),
    "widget_comment": (Scope.CATALOG, None),
    "argus_release_plan": (Scope.CATALOG, None),
    "argus_monitored_test_v1": (Scope.CATALOG, None),
    "argus_monitored_group_v1": (Scope.CATALOG, None),
    "github_issue": (Scope.CATALOG, None),
    "jira_issue": (Scope.CATALOG, None),
    "sshtunnel_key": (Scope.CATALOG, None),
    "proxy_tunnel_config": (Scope.CATALOG, None),
    "sct_nemesis_description": (Scope.CATALOG, None),
    "runtime_store": (Scope.CATALOG, None),
    "user_learned_feature_v1": (Scope.CATALOG, None),
    "argus_notification": (Scope.CATALOG, None),
    "run_config_param_name_v1": (Scope.CATALOG, None),
    "chat_configuration_v1": (Scope.CATALOG, None),
    "chat_identity_v1": (Scope.CATALOG, None),
    "chat_mcp_server_v1": (Scope.CATALOG, None),
    "chat_skill_v1": (Scope.CATALOG, None),
    "chat_state_v1": (Scope.CATALOG, None),
    "chat_history_v1": (Scope.CATALOG, None),
    "chat_memory_v1": (Scope.CATALOG, None),
    "chat_memory_revision_v1": (Scope.CATALOG, None),
    "argus_release_stats_snapshot": (Scope.RELEASE, "release_id"),
    "release_distinct_versions": (Scope.RELEASE, "release_id"),
    "release_distinct_images": (Scope.RELEASE, "release_id"),
    "release_summary_v1": (Scope.RELEASE, "release_id"),
    "run_cost_release_span_v1": (Scope.RELEASE, "release_id"),
    "argus_planner_comment_v2": (Scope.RELEASE, "release"),
    "argus_event": (Scope.RELEASE, "release_id"),
    "argus_test_run_comment": (Scope.RELEASE, "release_id"),
    "issue_link": (Scope.RELEASE, "release_id"),
    "sct_test_run": (Scope.RUNS, "release_id"),
    "generic_run": (Scope.RUNS, "release_id"),
    "driver_test_run": (Scope.RUNS, "release_id"),
    "sirenada_run": (Scope.RUNS, "release_id"),
    "generic_result_metadata_v1": (Scope.TEST, "test_id"),
    "graph_view_v1": (Scope.TEST, "test_id"),
    "generic_result_data_v1": (Scope.RESULT, None),
    "generic_result_best_v2": (Scope.RESULT, None),
    "run_configuration": (Scope.RUN, "run_id"),
    "run_config_param_by_run_v1": (Scope.RUN, "run_id"),
    "run_cost_v1": (Scope.RUN, "run_id"),
    "error_event_embeddings": (Scope.RUN, "run_id"),
    "critical_event_embeddings": (Scope.RUN, "run_id"),
    "sct_error_event_embedding": (Scope.RUN, "run_id"),
    "sct_critical_event_embedding": (Scope.RUN, "run_id"),
    "sct_nemesis_v2": (Scope.SCT_RUN, "run_id"),
    "sct_resource": (Scope.SCT_RUN, "run_id"),
    "sct_package": (Scope.SCT_RUN, "run_id"),
    "stress_command": (Scope.SCT_RUN, "run_id"),
    "sctjunit_reports": (Scope.SCT_RUN, "test_id"),
    "sct_event": (Scope.SCT_EVENT, None),
    "run_config_param": (Scope.DERIVED, None),
    "run_config_param_value_index_v1": (Scope.DERIVED, None),
    "run_cost_by_month_v1": (Scope.DERIVED, None),
    "pytest_v2": (Scope.SKIP, None),
    "pytest_result_table": (Scope.SKIP, None),
    "pytest_user_field": (Scope.SKIP, None),
    "sct_unprocessed_events": (Scope.SKIP, None),
    "argus_investigation_queue_v1": (Scope.SKIP, None),
    "chat_presence_v1": (Scope.SKIP, None),
}


@dataclass(frozen=True)
class KeyspacePair:
    main: str
    tablets: str


@dataclass(slots=True)
class SnapshotReport:
    rows: dict[str, int] = field(default_factory=lambda: defaultdict(int))
    skipped: dict[str, str] = field(default_factory=dict)
    failed: list[str] = field(default_factory=list)
    units: int = 0


class SnapshotError(Exception):
    pass


def scoped(scope: Scope) -> list[tuple[str, str | None]]:
    return [(table, key) for table, (table_scope, key) in TABLE_SCOPES.items() if table_scope is scope]


def month_of(row: dict) -> str:
    return CostRollupService.month_of(datetime.fromisoformat(row["start_time"]))


@dataclass(frozen=True)
class _TableCopy:
    select: str
    destination: str
    clustering: tuple[str, ...]
    partition_and_static: frozenset[str]

    def insert(self, row: dict) -> tuple[str, list[Any]]:
        """The statement and values that write ``row`` with its remaining TTL: INSERT JSON, or the
        partition key and static columns through fromJson when the row carries no clustering key."""
        row = dict(row)
        ttl = row.pop(TTL_KEY, None)
        using, ttl_values = (" USING TTL ?", [ttl]) if ttl else ("", [])
        if all(row.get(name) is not None for name in self.clustering):
            return f"INSERT INTO {self.destination} JSON ? DEFAULT UNSET{using}", [json.dumps(row), *ttl_values]
        names = [name for name in row if name in self.partition_and_static]
        return (f"INSERT INTO {self.destination} ({', '.join(protect_name(name) for name in names)}) "
                f"VALUES ({', '.join('fromJson(?)' for _ in names)}){using}",
                [*(json.dumps(row[name]) for name in names), *ttl_values])


def ttl_column(table: TableMetadata, shared: Iterable[str]) -> str | None:
    """A regular column of a scalar type, whose TTL is the TTL the row was written with."""
    keys = {column.name for column in [*table.partition_key, *table.clustering_key]}
    return next((name for name in shared
                 if name not in keys and not table.columns[name].is_static and "<" not in table.columns[name].cql_type),
                None)


class _Copier:
    def __init__(self, source: KeyspacePair, destination: KeyspacePair, concurrency: int,
                 on_progress: Callable[[SnapshotReport], None] | None):
        cluster = ScyllaCluster.get()
        cluster.cluster.refresh_schema_metadata()
        self.keyspaces = cluster.cluster.metadata.keyspaces
        self.source = source
        self.destination = destination
        self.semaphore = asyncio.Semaphore(concurrency)
        self.report = SnapshotReport()
        self.on_progress = on_progress
        self.tablets_tables = {
            model.table_name() for model in [*USED_MODELS, *all_plugin_models(True)]
            if getattr(model.Settings, "keyspace", None) == cluster.tablets_keyspace
        }
        self.tables: dict[str, _TableCopy | None] = {}

    def _has_table(self, keyspace: str, table: str) -> bool:
        return keyspace in self.keyspaces and table in self.keyspaces[keyspace].tables

    def _table(self, table: str) -> "_TableCopy | None":
        if table in self.tables:
            return self.tables[table]
        tablets = table in self.tablets_tables
        destination = self.destination.tablets if tablets else self.destination.main
        candidates = [self.source.tablets, self.source.main] if tablets else [self.source.main, self.source.tablets]
        source = next((keyspace for keyspace in candidates if self._has_table(keyspace, table)), None)
        copy = None
        if source is None:
            self.report.skipped[table] = "missing in the source"
        elif not self._has_table(destination, table):
            self.report.skipped[table] = "missing in the destination"
        else:
            source_meta = self.keyspaces[source].tables[table]
            shared = [name for name in source_meta.columns if name in self.keyspaces[destination].tables[table].columns]
            columns = ", ".join(protect_name(name) for name in shared)
            if ttl := ttl_column(source_meta, shared):
                columns += f", TTL({protect_name(ttl)}) AS {TTL_KEY}"
            copy = _TableCopy(
                select=f"SELECT JSON {columns} FROM {protect_name(source)}.{protect_name(table)}",
                destination=f"{protect_name(destination)}.{protect_name(table)}",
                clustering=tuple(column.name for column in source_meta.clustering_key),
                partition_and_static=frozenset(
                    [column.name for column in source_meta.partition_key]
                    + [name for name, column in source_meta.columns.items() if column.is_static]),
            )
        self.tables[table] = copy
        return copy

    def destination_table(self, table: str) -> str:
        keyspace = self.destination.tablets if table in self.tablets_tables else self.destination.main
        return f"{protect_name(keyspace)}.{protect_name(table)}"

    async def _execute(self, statement: str, params: Sequence[Any]) -> list[dict]:
        async with self.semaphore:
            return await execute_raw(statement, list(params))

    def _finish_unit(self, table: str, params: Sequence[Any], errors: Iterable[BaseException]) -> None:
        self.report.units += 1
        if error := next(iter(errors), None):
            LOGGER.warning("Copying %s %s failed: %s", table, list(params), error)
            self.report.failed.append(f"{table} {[str(param) for param in params]}: {error}")
        if self.on_progress:
            self.on_progress(self.report)

    async def read(self, table: str, where: str = "", params: Sequence[Any] = ()) -> list[dict]:
        copy = self._table(table)
        if copy is None:
            return []
        select = f"{copy.select} WHERE {where}" if where else copy.select
        return [json.loads(row["[json]"]) for row in await self._execute(select, params)]

    async def select(self, table: str, where: str = "", params: Sequence[Any] = ()) -> list[dict] | None:
        """Read like ``read``; a failed read counts as a failed unit and gives None."""
        try:
            return await self.read(table, where, params)
        except COPY_ERRORS as exc:
            self._finish_unit(table, params, [exc])
            return None

    async def copy(self, table: str, where: str = "", params: Sequence[Any] = ()) -> list[dict]:
        """Copy the rows of ``table`` that ``where`` selects; return them parsed."""
        copy = self._table(table)
        if copy is None:
            return []
        rows = await self.select(table, where, params)
        if rows is None:
            return []
        await self.write(table, [copy.insert(row) for row in rows], params)
        return rows

    async def write(self, table: str, inserts: list[tuple[str, Sequence[Any]]], params: Sequence[Any] = ()) -> None:
        results = await asyncio.gather(*(self._execute(statement, values) for statement, values in inserts),
                                       return_exceptions=True)
        errors = [result for result in results if isinstance(result, BaseException)]
        unexpected = [error for error in errors if not isinstance(error, COPY_ERRORS)]
        if unexpected:
            raise unexpected[0]
        self.report.rows[table] += len(inserts) - len(errors)
        self._finish_unit(table, params, errors)


@dataclass
class _Selection:
    run_ids: set[UUID] = field(default_factory=set)
    sct_run_ids: set[UUID] = field(default_factory=set)
    test_ids: set[UUID] = field(default_factory=set)
    cost_months: set[tuple[str, UUID]] = field(default_factory=set)

    def add_runs(self, table: str, rows: list[dict], release_ids: set[UUID]) -> None:
        for row in rows:
            run_id = UUID(row["id"])
            self.run_ids.add(run_id)
            if table == SCTTestRun.table_name():
                self.sct_run_ids.add(run_id)
            if row.get("test_id"):
                self.test_ids.add(UUID(row["test_id"]))
            if row.get("release_id") and UUID(row["release_id"]) in release_ids and row.get("start_time"):
                self.cost_months.add((month_of(row), UUID(row["release_id"])))


async def _resolve_releases(copier: _Copier, names: Sequence[str]) -> dict[UUID, str]:
    found: dict[UUID, str] = {}
    unknown = []
    try:
        for name in names:
            rows = await copier.read("argus_release_v2", "name = ?", [name])
            if rows:
                found[UUID(rows[0]["id"])] = name
            else:
                unknown.append(name)
        known = [row["name"] for row in await copier.read("argus_release_v2")] if unknown else []
    except COPY_ERRORS as exc:
        raise SnapshotError(f"Reading the releases failed: {exc}") from exc
    if unknown:
        lines = []
        for name in unknown:
            near = sorted(known_name for known_name in known if name.lower() in known_name.lower())
            lines.append(f"Unknown release {name!r}; releases containing it: {', '.join(near) or 'none'}")
        raise SnapshotError("\n".join(lines))
    return found


async def _copy_run_config(copier: _Copier, run_id: UUID) -> None:
    rows = [row for row in await copier.copy("run_config_param_by_run_v1", "run_id = ?", [run_id])
            if row.get("value") is not None]
    if not rows:
        return
    by_value = f"INSERT INTO {copier.destination_table('run_config_param')} (name, value, run_id) VALUES (?, ?, ?)"
    await copier.write("run_config_param", [(by_value, (row["name"], row["value"], str(run_id))) for row in rows])
    value_index = (f"INSERT INTO {copier.destination_table('run_config_param_value_index_v1')} (name, value) "
                   "VALUES (?, ?)")
    await copier.write("run_config_param_value_index_v1",
                       [(value_index, (row["name"], row["value"])) for row in rows])


async def _copy_test_results(copier: _Copier, test_id: UUID) -> None:
    tables = await copier.copy("generic_result_metadata_v1", "test_id = ?", [test_id])
    async with asyncio.TaskGroup() as group:
        for table in tables:
            for result_table, _ in scoped(Scope.RESULT):
                group.create_task(copier.copy(result_table, "test_id = ? AND name = ?", [test_id, table["name"]]))


async def snapshot_releases(release_names: Sequence[str], *, source: KeyspacePair, destination: KeyspacePair,
                            concurrency: int,
                            on_progress: Callable[[SnapshotReport], None] | None = None) -> SnapshotReport:
    """Copy the catalog and every row of ``release_names`` from ``source`` into ``destination``."""
    shared = {source.main, source.tablets} & {destination.main, destination.tablets}
    if shared:
        raise SnapshotError(f"The source and the destination share {', '.join(sorted(shared))}")
    copier = _Copier(source, destination, concurrency, on_progress)
    releases = await _resolve_releases(copier, release_names)
    release_ids = set(releases)
    selection = _Selection()

    run_tasks: list[tuple[str, asyncio.Task]] = []
    test_tasks: list[asyncio.Task] = []
    async with asyncio.TaskGroup() as group:
        for table, _ in scoped(Scope.CATALOG):
            group.create_task(copier.copy(table))
        for release_id in release_ids:
            for table, key in scoped(Scope.RELEASE):
                group.create_task(copier.copy(table, f"{key} = ?", [release_id]))
            for table, key in scoped(Scope.RUNS):
                run_tasks.append((table, group.create_task(copier.copy(table, f"{key} = ?", [release_id]))))
            test_tasks.append(group.create_task(copier.select("argus_test_v2", "release_id = ?", [release_id])))

    tests = [test for task in test_tasks for test in task.result() or []]
    plugin_tables = {name: plugin.model.table_name() for name, plugin in AVAILABLE_PLUGINS.items()}
    async with asyncio.TaskGroup() as group:
        for test in tests:
            if not test.get("build_system_id"):
                continue
            tables = [plugin_tables[test["plugin_name"]]] if test.get("plugin_name") in plugin_tables \
                else list(plugin_tables.values())
            for table in tables:
                run_tasks.append((table, group.create_task(
                    copier.copy(table, "build_id = ?", [test["build_system_id"]]))))

    for table, task in run_tasks:
        selection.add_runs(table, task.result(), release_ids)
    selection.test_ids.update(UUID(test["id"]) for test in tests)

    await run_units(_partition_units(copier, selection), workers=concurrency)
    return copier.report


def _partition_units(copier: _Copier, selection: _Selection) -> Iterator[Callable[[], Awaitable[Any]]]:
    for run_id in selection.run_ids:
        for table, key in scoped(Scope.RUN):
            if table != "run_config_param_by_run_v1":
                yield partial(copier.copy, table, f"{key} = ?", [run_id])
        yield partial(_copy_run_config, copier, run_id)
    for run_id in selection.sct_run_ids:
        for table, key in scoped(Scope.SCT_RUN):
            yield partial(copier.copy, table, f"{key} = ?", [run_id])
        for severity in SCTEventSeverity:
            yield partial(copier.copy, "sct_event", "run_id = ? AND severity = ?", [run_id, severity.value])
    for test_id in selection.test_ids:
        for table, key in scoped(Scope.TEST):
            if table != "generic_result_metadata_v1":
                yield partial(copier.copy, table, f"{key} = ?", [test_id])
        yield partial(_copy_test_results, copier, test_id)
    for month, release_id in selection.cost_months:
        yield partial(copier.copy, "run_cost_by_month_v1", "month = ? AND release_id = ?", [month, release_id])


async def run_units(units: Iterable[Callable[[], Awaitable[Any]]], *, workers: int) -> None:
    """Run every unit, ``workers`` at a time, creating each one only when a worker is free."""
    pending = iter(units)

    async def worker() -> None:
        for unit in pending:
            await unit()

    async with asyncio.TaskGroup() as group:
        for _ in range(workers):
            group.create_task(worker())
