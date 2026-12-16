# ARGUS-248 — Staging works on a copy of production data

## Overview

Staging Argus gets one keyspace of its own on the production cluster,
`argus_staging`. A new config key moves the models that name `argus_tablets` in
code into that keyspace too.

A new maintenance command, `snapshot-prod`, copies production into the
configured keyspaces:
- the whole catalog: users, teams, releases, groups, tests, views, plans,
  issues;
- every run of the releases the operator names, with all rows that hang off
  those runs and their tests.

The copy runs as concurrent async CQL requests under one concurrency cap. It
reads `SELECT JSON` from the production keyspaces and writes `INSERT ... JSON`
into the staging keyspaces. A re-run overwrites and adds rows, never deletes.

## Constraints

- **Source and destination share the production cluster.** The copy must not
  raise production latency. One cap bounds every request in flight.
- **Production and staging may run different Argus versions.** A column or a
  table can exist on one side only.
- **`argus_staging` is a tablets keyspace.** The cluster creates vnodes
  keyspaces unless told otherwise (`tablets_mode_for_new_keyspaces` is
  `disabled`). The keyspace must be RF-rack-valid for its secondary indexes,
  and the cluster has 3 racks. LWT on tablets works on 2026.3: the dev
  cluster runs every table, chat and nemesis-stats LWTs included, in one
  tablets keyspace.
- **CDC and the FTS index refuse writes with an old `USING TIMESTAMP`.** The
  copy writes at the current time.
- **Every model belongs to exactly one copy scope.** A table added later must
  not be silently left out.

## Design

### Keyspace mapping

`ScyllaCluster` reads `SCYLLA_TABLETS_KEYSPACE_NAME` (default
`argus_tablets`). At startup, before the first query, it rewrites the
`Settings.keyspace` of every model that names `argus_tablets` to that value.
coodie reads `Settings.keyspace` on each call. Staging sets both
`SCYLLA_KEYSPACE_NAME` and `SCYLLA_TABLETS_KEYSPACE_NAME` to `argus_staging`.

### Copy scopes

| Scope | Selected by | Tables |
|---|---|---|
| catalog | whole table | `user`, `user_oauth_token_v2`, `team`, `web_file_storage`, `argus_release_v2`, `argus_group_v2`, `argus_test_v2`, `argus_user_view`, `widget_highlights`, `widget_comment`, `argus_release_plan`, `argus_monitored_test_v1`, `argus_monitored_group_v1`, `github_issue`, `jira_issue`, `sshtunnel_key`, `proxy_tunnel_config`, `sct_nemesis_description`, `runtime_store`, `user_learned_feature_v1`, `argus_notification`, `run_config_param_name_v1`, the `chat_*` tables but `chat_presence_v1` |
| release | `release_id` (partition or index); `release` for the planner comments | `argus_release_stats_snapshot`, `release_distinct_versions`, `release_distinct_images`, `release_summary_v1`, `run_cost_release_span_v1`, `argus_planner_comment_v2`, `argus_event`, `argus_test_run_comment`, `issue_link` |
| runs | `release_id` index, plus the `build_id` partition of each release test's `build_system_id` | the run table of every plugin: `sct_test_run`, `generic_run`, `driver_test_run`, `sirenada_run` |
| test | `test_id` of each release test; `(test_id, name)` from the metadata rows | `generic_result_metadata_v1`, `generic_result_data_v1`, `generic_result_best_v2`, `graph_view_v1` |
| run | `run_id` of each copied run | `sct_nemesis_v2`, `sct_resource`, `sct_package`, `stress_command`, `run_configuration`, `run_config_param_by_run_v1`, `run_cost_v1`, `error_event_embeddings`, `critical_event_embeddings`, `sct_error_event_embedding`, `sct_critical_event_embedding`, `sctjunit_reports` (its `test_id` holds the run id), `sct_event` (one partition per severity) |
| derived | rebuilt from copied rows | `run_config_param` and `run_config_param_value_index_v1` from `run_config_param_by_run_v1`; `run_cost_by_month_v1` by `(month, release_id)` for the months of the copied runs |
| skip | — | `pytest_v2`, `pytest_result_table`, `pytest_user_field`, `sct_unprocessed_events`, `argus_investigation_queue_v1`, `chat_presence_v1` |

The release, runs, test and run scopes follow the graph that
`ReleaseCleanupService` deletes, in the same shape.

### Flow

```mermaid
flowchart TD
    A[Resolve release names] -->|unknown name| X[Exit with the near matches]
    A --> B[Stage 1: catalog tables + release tables + runs by release_id]
    B -->|release tests| R[Runs by the build_id of each release test]
    R -->|run ids, test ids, months| C[Stage 2: every run and test partition]
    C --> E[Summary: rows per table, failed units]
```

A unit is one coroutine: a whole catalog table, one release query, or one
`(table, partition)` pair. Stage 1 starts its units at once. Stage 2 runs
one unit per partition, about 1.4 million for `scylla-master`, so
`--concurrency` workers pull them from a generator, and a unit exists only
while a worker runs it. One semaphore caps the requests in flight across
reads and writes. A unit reads
every page of its partition, then writes the rows as concurrent futures.
In stage 2 a unit chains what depends on its rows:
- the run config copy writes the derived `run_config_param` and
  `run_config_param_value_index_v1` rows;
- the result metadata copy starts the `(test_id, name)` result partitions.

Each table copies the columns both sides have. Each row keeps the TTL it
has left: the read selects `TTL()` of a scalar regular column, and the
write adds `USING TTL`. An SSH tunnel key or an API token that expires in
production therefore expires in staging at the same moment. A table is read from the
source keyspace its model maps to: the main source keyspace, or the tablets
one. When the table isn't there, the other source keyspace is tried. That
covers production before and after the ARGUS-50 move of `sct_event`.

| Condition | Behavior |
|---|---|
| A release name doesn't resolve | Exit before copying, listing the release names that contain the text |
| A source keyspace equals a destination keyspace | Exit before copying |
| A table is missing on one side | Skip it, name it in the summary |
| A column is missing on one side | Copy the shared columns |
| A partition holds only static columns | Write its partition key and static columns with `INSERT ... VALUES (fromJson(?), ...)`, since `INSERT JSON` demands the clustering key |
| A unit's request fails | Log the table and key, count it, go on; exit non-zero at the end |
| The read of a release's tests fails | Count it as a failed unit; the runs found only by `build_id` wait for a re-run |
| The release lookup fails | Exit before copying, with the error |
| The command stops halfway | The rows written stay; a re-run completes them |

## Contracts

### Inputs

```
SELECT JSON <shared columns> FROM <source keyspace>.<table> WHERE <scope key> = ?
```

Source keyspaces default to `argus` and `argus_tablets`. The database user
staging runs as needs SELECT on them and MODIFY on `argus_staging`.

### Outputs

The command:

```
python -m argus.backend.cli snapshot-prod --release scylla-2026.2 [--release NAME ...]
    [--source-keyspace argus] [--source-tablets-keyspace argus_tablets] [--concurrency 64]
```

On a deployed host it runs through the bundle's `bin/argus-cli` shim. The Go
CLI under `cli/` doesn't take part.

The config key, in `argus_web.yaml`:

```yaml
SCYLLA_TABLETS_KEYSPACE_NAME: argus_staging   # default argus_tablets
```

The staging keyspace:

```sql
CREATE KEYSPACE argus_staging
    WITH replication = {'class': 'NetworkTopologyStrategy', 'AWS_EU_NORTH_1': 3}
    AND tablets = {'enabled': true};
```

`sync-models` then creates the tables in it.

### Module API

```python
@dataclass(frozen=True)
class KeyspacePair:
    main: str
    tablets: str


@dataclass(slots=True)
class SnapshotReport:
    rows: dict[str, int]          # table -> rows written
    skipped: dict[str, str]       # table -> reason
    failed: list[str]             # "<table> <key>: <error>"
    units: int                    # units finished


class SnapshotError(Exception): ...


async def snapshot_releases(release_names: Sequence[str], *, source: KeyspacePair, destination: KeyspacePair,
                            concurrency: int,
                            on_progress: Callable[[SnapshotReport], None] | None = None) -> SnapshotReport: ...
```

The command passes the configured keyspaces as `destination`.

## Risks

| Risk | Response |
|---|---|
| The copy loads production nodes | `--concurrency` caps requests in flight; default 64; one release is ~75k partition reads |
| Staging holds working production credentials | Accepted (see Decisions); `docs/staging_snapshot.md` says so |
| Staging's timers act on copied state (`runtime_store` cursors, issue refresh) | They touch staging rows only; staging's Jira, GitHub and mail settings decide what leaves the host |
| A new table is never classified | A test fails when a model has no scope |
| `scylla-master` (70k SCT runs) takes long | Upsert lets the operator stop and re-run; the summary gives rows per table |

## Deferred work

- The `scylladb/qatools` side: the inventory variable for
  `SCYLLA_TABLETS_KEYSPACE_NAME`, and the staging inventory itself.
- Merging production's `argus` and `argus_tablets` into one keyspace. The
  keyspace mapping above is the switch that merge needs too.

## Decisions

- Staging's keyspace sits on the production cluster. No new infrastructure. (spec)
- The copy includes credentials and tokens, so staging behaves like production. (spec)
- A re-run only writes. Staging is reset by recreating its keyspace. (spec)
- The pytest tables are skipped. `pytest_user_field` alone holds about 1 billion rows. (spec)
- Units run as concurrent async futures under one semaphore, not one after another. (spec)
- The command is a subcommand of the Python maintenance CLI `argus.backend.cli`. (spec)
- `sct_unprocessed_events` and `argus_investigation_queue_v1` are skipped. They are production work queues that staging would process again. (spec)
- Catalog tables copy whole, so views, plans and issues keep every reference they hold. (spec)
- Copied rows keep their remaining TTL. `sshtunnel_key` and API tokens in `user_oauth_token_v2` rely on it to expire. (review)
- `chat_presence_v1` is skipped. It holds 30-second presence rows. (review)
- `snapshot_releases` takes the destination keyspaces as an argument, so a test copies into a keyspace of its own while the app stays bound to the source. (build)
