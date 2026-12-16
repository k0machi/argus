import base64
import json
import logging
import re
from dataclasses import dataclass
from typing import Any
from uuid import UUID

import pytest
from cassandra import OperationTimedOut
from click.testing import CliRunner
from starlette.testclient import TestClient

from argus.backend.cli import snapshot_prod_command
from argus.backend.db import ScyllaCluster
from argus.backend.models.keyspaces import TABLETS_KEYSPACE
from argus.backend.models.web import User
from argus.backend.service import staging_snapshot
from argus.backend.service.client_service import ClientService
from argus.backend.service.release_manager import ReleaseManagerService
from argus.backend.service.staging_snapshot import KeyspacePair, SnapshotError, snapshot_releases
from argus.backend.service.user import UserService
from argus.backend.plugins.sct.service import SCTService
from argus.backend.tests.release_summary.helpers import seed_release, submit_run
from argus.client.generic_result import ColumnMetadata, ResultType, StaticGenericResultTable, Status
from argus.common.sct_types import RawEventPayload

STAGING = "test_staging"
SOURCE = KeyspacePair(main="test_argus", tablets=TABLETS_KEYSPACE)
DESTINATION = KeyspacePair(main=STAGING, tablets=STAGING)


class LatencyTable(StaticGenericResultTable):
    class Meta:
        name = "Latency"
        description = "Latency per operation"
        Columns = [ColumnMetadata(name="p99", unit="ms", type=ResultType.FLOAT, higher_is_better=False)]


@dataclass
class SeededRelease:
    name: str
    release_id: UUID
    test_id: UUID
    build_id: str
    run_id: UUID


@pytest.fixture(scope="module")
def staging_keyspace(argus_db: ScyllaCluster) -> str:
    session = argus_db.session
    session.execute(f"CREATE KEYSPACE IF NOT EXISTS {STAGING} WITH replication = "
                    "{'class': 'NetworkTopologyStrategy', 'replication_factor': 1} AND tablets = {'enabled': true}")
    argus_db.cluster.refresh_schema_metadata()
    keyspaces = argus_db.cluster.metadata.keyspaces
    for source in (SOURCE.main, SOURCE.tablets):
        for statement in keyspaces[source].export_as_string().split(";\n"):
            statement = statement.strip()
            internal = "$" in statement.split("(", 1)[0]
            if statement.startswith(("CREATE TYPE", "CREATE TABLE", "CREATE INDEX")) and not internal:
                session.execute(as_staging(statement, source))
    return STAGING


def as_staging(statement: str, source: str) -> str:
    kind = " ".join(statement.split()[:2])
    if local := re.search(r"\((\{.*\})\)$", statement):
        target = json.loads(local.group(1))
        statement = statement.replace(local.group(0), f"(({', '.join(target['pk'])}), {', '.join(target['ck'])})")
    return statement.replace(f"{source}.", f"{STAGING}.").replace(kind, f"{kind} IF NOT EXISTS", 1)


def count(table: str, where: str, *params: Any) -> int:
    session = ScyllaCluster.get().session
    return session.execute(f"SELECT count(*) FROM {STAGING}.{table} WHERE {where} ALLOW FILTERING", params).one()["count"]


def event(run_id: UUID, severity: str, message: str, offset: int) -> RawEventPayload:
    return RawEventPayload(run_id=str(run_id), severity=severity, ts=1_900_000_000 + offset, message=message,
                           event_type="DatabaseLogEvent", received_timestamp=None, nemesis_name=None,
                           duration=None, node="node-1", target_node=None, known_issue=None, nemesis_status=None)


def submit_config(api_client: TestClient, run_id: UUID, config: dict) -> None:
    response = api_client.post(f"/api/v1/client/{run_id}/config/submit", json={
        "name": "sct_config",
        "content": base64.encodebytes(json.dumps(config).encode()).decode(),
        "schema_version": "v8",
    })
    assert response.json()["status"] == "ok", response.text


def submit_nemesis(api_client: TestClient, run_id: UUID) -> None:
    response = api_client.post(f"/api/v1/client/sct/{run_id}/nemesis/submit", json={
        "nemesis": {"name": "ChaosMonkey", "class_name": "NemesisChaosMonkey", "start_time": 123456,
                    "node_name": "node-1", "node_ip": "10.0.0.1", "node_shards": 8, "description": "Kill a node"},
        "schema_version": "v8",
    })
    assert response.json()["status"] == "ok", response.text


def submit_comment(api_client: TestClient, test_id: UUID, run_id: UUID) -> None:
    response = api_client.post(f"/api/v1/test/{test_id}/run/{run_id}/comments/submit",
                               json={"message": "looks flaky", "reactions": {}, "mentions": []})
    assert response.json()["status"] == "ok", response.text


async def seed(release_manager_service: ReleaseManagerService, client_service: ClientService,
               sct_service: SCTService, api_client: TestClient) -> SeededRelease:
    seeded = await seed_release(release_manager_service, test_count=1)
    test = seeded.tests[0]
    run_id = await submit_run(client_service, test, "2026.1.0")
    await sct_service.submit_events(run_id, [event(run_id, "ERROR", "Reactor stalled", 1),
                                             event(run_id, "NORMAL", "Nemesis started", 2)])
    submit_config(api_client, run_id, {"backend": "aws", "n_db_nodes": 3})
    submit_nemesis(api_client, run_id)
    submit_comment(api_client, test.id, run_id)
    results = LatencyTable()
    results.sut_timestamp = 123
    results.add_result(column="p99", row="read", value=12.5, status=Status.UNSET)
    await client_service.submit_results("scylla-cluster-tests", run_id, results.as_dict())
    return SeededRelease(name=seeded.release.name, release_id=seeded.release.id, test_id=test.id, build_id=test.build_system_id, run_id=run_id)


def snapshot_counts(chosen: SeededRelease, other: SeededRelease) -> dict[str, int]:
    return {
        "releases": count("argus_release_v2", "id IN (%s, %s)", chosen.release_id, other.release_id),
        "tests": count("argus_test_v2", "id IN (%s, %s)", chosen.test_id, other.test_id),
        "run": count("sct_test_run", "build_id = %s", chosen.build_id),
        "other run": count("sct_test_run", "build_id = %s", other.build_id),
        "errors": count("sct_event", "run_id = %s AND severity = 'ERROR'", chosen.run_id),
        "normal": count("sct_event", "run_id = %s AND severity = 'NORMAL'", chosen.run_id),
        "other events": count("sct_event", "run_id = %s AND severity = 'ERROR'", other.run_id),
        "nemesis": count("sct_nemesis_v2", "run_id = %s", chosen.run_id),
        "config by run": count("run_config_param_by_run_v1", "run_id = %s", chosen.run_id),
        "config index": count("run_config_param", "run_id = %s", str(chosen.run_id)),
        "comment": count("argus_test_run_comment", "test_run_id = %s", chosen.run_id),
        "result tables": count("generic_result_metadata_v1", "test_id = %s", chosen.test_id),
        "result cells": count("generic_result_data_v1", "test_id = %s AND name = 'Latency'", chosen.test_id),
    }


@pytest.mark.docker_required
async def test_copies_the_catalog_and_the_named_release_only(staging_keyspace, release_manager_service,
                                                             client_service, sct_service, api_client):
    chosen = await seed(release_manager_service, client_service, sct_service, api_client)
    other = await seed(release_manager_service, client_service, sct_service, api_client)

    report = await snapshot_releases([chosen.name], source=SOURCE, destination=DESTINATION, concurrency=8)

    assert report.failed == []
    counts = snapshot_counts(chosen, other)
    assert counts == {
        "releases": 2, "tests": 2, "run": 1, "other run": 0, "errors": 1, "normal": 1, "other events": 0,
        "nemesis": 1, "config by run": 2, "config index": 2, "comment": 1, "result tables": 1, "result cells": 1,
    }
    assert "pytest_v2" not in report.rows

    again = await snapshot_releases([chosen.name], source=SOURCE, destination=DESTINATION, concurrency=8)

    assert again.failed == []
    assert snapshot_counts(chosen, other) == counts


@pytest.mark.docker_required
async def test_an_unknown_release_lists_the_near_matches(staging_keyspace, release_manager_service):
    seeded = await seed_release(release_manager_service, test_count=1)

    with pytest.raises(SnapshotError, match=seeded.release.name):
        await snapshot_releases([seeded.release.name[:-3]], source=SOURCE, destination=DESTINATION, concurrency=8)


@pytest.mark.docker_required
async def test_refuses_to_copy_a_keyspace_into_itself(staging_keyspace, release_manager_service):
    seeded = await seed_release(release_manager_service, test_count=1)

    with pytest.raises(SnapshotError, match="test_argus"):
        await snapshot_releases([seeded.release.name], source=SOURCE,
                                destination=KeyspacePair(main="test_argus", tablets=STAGING), concurrency=8)


@pytest.mark.docker_required
def test_the_command_exits_with_the_near_matches(staging_keyspace, monkeypatch):
    monkeypatch.setitem(ScyllaCluster.get().config, "SCYLLA_KEYSPACE_NAME", STAGING)
    monkeypatch.setattr(ScyllaCluster.get(), "tablets_keyspace", STAGING)

    logging.disable(logging.CRITICAL)
    try:
        result = CliRunner().invoke(snapshot_prod_command, [
            "--release", "no-such-release-anywhere",
            "--source-keyspace", SOURCE.main, "--source-tablets-keyspace", SOURCE.tablets])
    finally:
        logging.disable(logging.NOTSET)

    assert result.exit_code == 1
    assert "no-such-release-anywhere" in result.output


def failing_reads(monkeypatch, *fragments: str) -> None:
    execute = staging_snapshot.execute_raw

    async def execute_raw(statement: str, params=None):
        if statement.startswith("SELECT") and all(fragment in statement for fragment in fragments):
            raise OperationTimedOut("read timed out")
        return await execute(statement, params)

    monkeypatch.setattr(staging_snapshot, "execute_raw", execute_raw)


@pytest.mark.docker_required
async def test_copied_rows_keep_their_remaining_ttl(staging_keyspace, release_manager_service, db_user: User):
    seeded = await seed_release(release_manager_service, test_count=1)
    await UserService().generate_token(db_user, "2h")
    await UserService().generate_token(db_user, None)

    report = await snapshot_releases([seeded.release.name], source=SOURCE, destination=DESTINATION, concurrency=8)

    assert report.failed == []
    session = ScyllaCluster.get().session
    ttls = sorted((row["ttl"] or 0) for row in session.execute(
        f"SELECT TTL(kind) AS ttl FROM {STAGING}.user_oauth_token_v2 WHERE user_id = %s", (db_user.id,)))
    assert ttls[0] == 0
    assert 0 < ttls[1] <= 7200


@pytest.mark.docker_required
async def test_a_failed_discovery_read_is_a_failed_unit(staging_keyspace, release_manager_service, client_service,
                                                         monkeypatch):
    seeded = await seed_release(release_manager_service, test_count=1)
    await submit_run(client_service, seeded.tests[0], "2026.1.0")
    failing_reads(monkeypatch, ".argus_test_v2", "WHERE release_id")

    report = await snapshot_releases([seeded.release.name], source=SOURCE, destination=DESTINATION, concurrency=8)

    assert [failure for failure in report.failed if failure.startswith("argus_test_v2 ")] != []
    assert count("sct_test_run", "build_id = %s", seeded.tests[0].build_system_id) == 1


@pytest.mark.docker_required
async def test_a_failed_release_lookup_is_a_snapshot_error(staging_keyspace, release_manager_service, monkeypatch):
    seeded = await seed_release(release_manager_service, test_count=1)
    failing_reads(monkeypatch, ".argus_release_v2", "WHERE name")

    with pytest.raises(SnapshotError, match="read timed out"):
        await snapshot_releases([seeded.release.name], source=SOURCE, destination=DESTINATION, concurrency=8)
