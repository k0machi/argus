# ARGUS-141 — Pytest results of a release or a view

## Overview

Each submitted pytest result also goes to a new table partitioned by run,
`pytest_result_by_run`. The pytest widget resolves its release or view into
tests, takes the runs of those tests that started in the time window from
`generic_run`, a partition slice per test, and reads one partition per run. It
filters, counts and charts that scoped set, and lists its newest 500. The
`test_id` and `release_id` indexes of `pytest_v2` go away. `argus pytest results`
takes a release, a view or a test. A script copies the last 90 days of results
into the new table.

## Constraints

- `submit_pytest_result` runs about 6.6 million times in 90 days. A submission
  must not cost more writes than the 4 it costs today: the row and three index
  updates.
- The busiest release holds ~530 thousand results in the default 30-day window,
  with 12.5 user fields each on average. The widget must answer in under 2 seconds.
- `pytest_v2` and `pytest_user_field` sit in the vnodes `argus` keyspace in
  production. A new table goes to `argus_tablets`, as `sct_event` did.
- During the deploy, four workers run the old and the new release side by side.
  The old release still reads the `test_id` and `release_id` indexes, so they
  are dropped only after the flip.
- The run page and the pytest reporter's per-test statistics read `pytest_v2`
  and stay on it (out of scope).

## Design

### Write

`submit_pytest_result` looks up the run, as it does today. When the run
exists, it writes the `pytest_v2` row, then the `pytest_result_by_run` row with
the user fields as a map, then the `pytest_user_field` rows. When the run does
not exist, it writes only the `pytest_v2` and `pytest_user_field` rows, and
logs the warning it logs today. Writes per result: the row, the `run_id` index
and the new row, 3 in all.

### Read

```mermaid
sequenceDiagram
    participant W as Widget / CLI
    participant A as Pytest widget API
    participant DB as ScyllaDB
    W->>A: GET .../pytest/{release|view|test}/{id}/results?after&before&status[]...
    A->>DB: tests of the scope (argus_test_v2 by release index / by id)
    A->>DB: per test: generic_run WHERE build_id = ? AND start_time in window
    A->>DB: per run: pytest_result_by_run WHERE run_id = ?
    A-->>W: total, pieChart, barChart, newest 500 hits with build_id and build_number
```

| Scope | Tests |
|---|---|
| Release | The release's tests whose plugin is `generic` |
| View | The view's `tests` whose plugin is `generic` |
| Test | That test, when its plugin is `generic` |

A run counts when its `start_time` falls in `[after, before]`. The window
selects runs, not single results, so a run that started before `after` is left
out whole. When `after` is missing or not a number, the API takes 30 days back,
as the frontend does, so no request reads the whole history of a job.

The status, the `test` name substring, the markers, the `query` regex and the
user-field filters apply in the API to the rows read. The `user_fields` column
is read only when the request carries a user-field filter. Each hit carries
`user_fields` only then, and the row keeps fetching its fields from
`/pytest/{name}/{id}/fields`. The total, the pie chart and the bar chart count
every row left after the filters. The hits are the newest 500 by result
timestamp.

| Condition | Behavior |
|---|---|
| The release, the view or the test does not exist | `APIException`, status `error` |
| The scope holds no generic test, or no run in the window | Empty result: total 0, empty charts |
| A run has no row in `pytest_result_by_run` (older than the backfill) | It adds nothing |

### Test move

A merge moves the source test's runs to the target test. It finds the
`pytest_v2` rows it updates through those runs and the `run_id` index, instead
of the `test_id` index. `pytest_result_by_run` holds no test or release id,
so a move does not touch it.

### Release cleanup

Deleting a run also deletes its `pytest_result_by_run` partition.

### Deploy

```mermaid
sequenceDiagram
    participant O as Operator
    participant S as sync-models
    participant R as Release
    participant C as Backfill script
    participant DB as ScyllaDB
    O->>S: create argus_tablets.pytest_result_by_run
    O->>R: flip to the new release (writes the new table)
    O->>C: copy runs that started in the last 90 days
    O->>DB: DROP INDEX pytest_v2_test_id_idx, pytest_v2_release_id_idx
```

The backfill lists the generic runs whose `start_time` is in the last 90 days.
For each run it reads the `pytest_v2` rows through the `run_id` index and their
`pytest_user_field` rows, and writes the `pytest_result_by_run` rows. A row
the new release has already written is written again with the same values, so a
re-run is safe. About 4 thousand runs and 5.4 million rows in production.

## Contracts

### Outputs

```sql
CREATE TABLE argus_tablets.pytest_result_by_run (
    run_id uuid,
    name text,
    id timestamp,
    status text,
    duration double,
    message text,
    markers list<text>,
    session_timestamp timestamp,
    test_type text,
    user_fields map<text, text>,
    PRIMARY KEY (run_id, name, id)
);
DROP INDEX argus.pytest_v2_test_id_idx;
DROP INDEX argus.pytest_v2_release_id_idx;
```

Widget routes, under `/api/v1/views/widgets`:

```text
GET /pytest/release/{release_id}/results   # existing, now scoped
GET /pytest/view/{view_id}/results         # existing, now scoped
GET /pytest/test/{test_id}/results         # new
GET /pytest/results                        # removed
query: after (default: 30 days back), before, limit (default 500), test, query,
       status[], markers[], filters[] ("[!]field=value")
```

The response keeps its shape, so the frontend widget does not change:

```json
{"total": 1234,
 "pieChart": {"passed": 1200, "failed": 34},
 "barChart": {"labels": ["2026-12-01"], "datasets": [{"label": "passed", "data": [40]}]},
 "hits": [{"name": "...", "id": "...", "run_id": "...", "status": "failed", "message": "...",
           "markers": [], "duration": 1.5, "session_timestamp": "...", "test_type": "...",
           "build_id": "scylla-master/dtest-release", "build_number": 1201}]}
```

A hit loses `test_id`. No consumer reads it.

`GET /api/v1/release/{id}/pytest/results` and `GET /api/v1/views/{id}/pytest/results`
read the dropped indexes and have no caller in the frontend or the CLI. They
are removed.

### Command line

```text
argus pytest results (--release <name> | --view <uuid|name> | --test-id <uuid>)
                     [--after <unix>] [--before <unix>] [--status ...] [--test <substring>]
                     [--query <regex>] [--filter [!]field=value ...] [--marker ...] [--limit n]
```

Exactly one scope flag is required; the command refuses none or two. Without
`--after` the API window of 30 days applies.

## Risks

| Risk | Response |
|---|---|
| The busiest release, 530 thousand rows over 30 days, exceeds 2 seconds in the API | Measure on dev with a release of that size before the PR. If it is slower, a per-run status summary table serves the charts, decided at build |
| The widget shows nothing for results older than 90 days | Stated in the intent; the window defaults to 30 days |
| A deploy without the backfill leaves the widget empty | The backfill runs right after the flip; the runbook sits in the script's docstring |
| An old worker reads a dropped index | The indexes are dropped after the flip, as the last step |

## Deferred work

- Retiring `pytest_user_field`: the per-row fields endpoint can read the new map.
- Moving the run page to `pytest_result_by_run`, then dropping the `run_id`
  index, once the history it needs is copied.

## Decisions

- No full-text index. The widget needs totals and per-day counts, and a
  full-text query returns at most 1000 ranked rows with no other restriction. (spec)
- The new table is partitioned by run. A run holds at most ~4 thousand results,
  and the runs of a window come from `generic_run`'s own partition. (spec)
- User fields are a map column of the new row, read only for a user-field
  filter. `pytest_user_field` keeps its writes. (spec)
- The CLI requires a scope, and the unscoped route goes away. (spec)
- The backfill copies 90 days, not the whole history. (spec)
- The `run_id` index stays, for the run page, the cleanup, the move and the
  backfill. (spec)
