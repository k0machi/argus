# ARGUS-141 — Pytest results of a release or a view

## Overview

Each submitted pytest result also goes to a new table partitioned by run,
`pytest_result_by_run_v1`. The pytest widget resolves its release or view into
tests, and takes the runs of those tests that started in the time window from
`generic_run`, one partition slice per test. A settled run's status counts per
day come from `pytest_run_summary_v1`, which the widget writes on its first read
of the run. The widget reads a run's results partition only for a run without a
summary, for the newest 500 hits, or for a filter on the rows. The `test_id`
and `release_id` indexes of `pytest_v2` go away. `argus pytest results` takes a
release, a view or a test. A script copies the last 90 days of results into the
new table.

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
exists, it writes the `pytest_v2` row, then the `pytest_result_by_run_v1` row
with the user fields as a frozen map, then the `pytest_user_field` rows. The
collections are frozen: inserting a whole non-frozen collection writes a
tombstone per row, and a read of a run's partition would then go through one
tombstone per result. When the run does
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
    A->>DB: per run: pytest_run_summary_v1 WHERE run_id = ?
    alt a filter on the rows (test, markers[], query, filters[])
        A->>DB: per run: pytest_result_by_run_v1 WHERE run_id = ?
    else the status filter only
        A->>DB: per run without a summary: pytest_result_by_run_v1
        A->>DB: newest runs with a kept status, 16 at a time, until 500 hits
    end
    A->>DB: a settled run read without a summary: write its summary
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

A summary row holds the number of results of a run per day and status. The
day is the day of the result's session timestamp, or of the result's own
timestamp when it has none. A run is settled when it ended more than an hour
ago, or started more than 3 days ago. The widget writes the summary of a settled
run it read; it never writes one for a run still receiving results. A result
that reaches a run after its summary was written is missing from the counts,
though it shows among the hits.

With the status filter alone, the total, the pie chart and the bar chart add up
the summaries, and the counts of the runs read without one, for the kept
statuses. The hits come from the newest runs that hold a kept status. With a
filter on the rows, the API reads every run's partition, filters the rows, and
counts what is left. The `user_fields` column is read only when the request
carries a user-field filter. Each hit carries `user_fields` only then, and the
row keeps fetching its fields from `/pytest/{name}/{id}/fields`. The hits are
the newest 500 by result timestamp. Partitions are read 16 at a time.

| Condition | Behavior |
|---|---|
| The release, the view or the test does not exist | `APIException`, status `error` |
| The scope holds no generic test, or no run in the window | Empty result: total 0, empty charts |
| A run has no row in `pytest_result_by_run_v1` (older than the backfill) | It adds nothing |

### Test move

A merge moves the source test's runs to the target test. It finds the
`pytest_v2` rows it updates through those runs and the `run_id` index, instead
of the `test_id` index. The two new tables hold no test or release id, so a
move does not touch them.

### Release cleanup

Deleting a run also deletes its `pytest_result_by_run_v1` and
`pytest_run_summary_v1` partitions.

### Deploy

```mermaid
sequenceDiagram
    participant O as Operator
    participant S as sync-models
    participant R as Release
    participant C as Backfill script
    participant DB as ScyllaDB
    O->>S: create pytest_result_by_run_v1 and pytest_run_summary_v1
    O->>R: flip to the new release (writes the new table)
    O->>C: copy runs that started in the last 90 days
    O->>DB: DROP INDEX pytest_v2_test_id_idx, pytest_v2_release_id_idx
```

The backfill lists the generic runs whose `start_time` is in the last 90 days.
For each run it reads the `pytest_v2` rows through the `run_id` index and their
`pytest_user_field` rows, and writes the `pytest_result_by_run_v1` rows and,
for a settled run, its summary. A row the new release has already written is
written again with the same values, so a re-run is safe. About 4 thousand runs
and 5.4 million rows in production.

## Contracts

### Outputs

```sql
CREATE TABLE argus_tablets.pytest_result_by_run_v1 (
    run_id uuid,
    name text,
    id timestamp,
    status text,
    duration double,
    message text,
    markers frozen<list<text>>,
    session_timestamp timestamp,
    test_type text,
    user_fields frozen<map<text, text>>,
    PRIMARY KEY (run_id, name, id)
);
CREATE TABLE argus_tablets.pytest_run_summary_v1 (
    run_id uuid,
    day ascii,        -- YYYY-MM-DD
    status text,
    results int,
    PRIMARY KEY (run_id, day, status)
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
| A filter on the rows reads every result of the scope: ~3 seconds for the busiest release | Measured on dev with 400 runs and 540 thousand results: the status filter alone answers in 0.3 to 0.5 seconds, a marker, text or user-field filter in 2.6 to 3.3 seconds, the first read before the summaries exist in about 3 seconds |
| A summary misses a result that arrives after its run settled | A run settles an hour after it ends, or 3 days after it starts |
| The widget shows nothing for results older than 90 days | Stated in the intent; the window defaults to 30 days |
| A deploy without the backfill leaves the widget empty | The backfill runs right after the flip; the runbook sits in the script's docstring |
| An old worker reads a dropped index | The indexes are dropped after the flip, as the last step |

## Deferred work

- Retiring `pytest_user_field`: the per-row fields endpoint can read the new map.
- Moving the run page to `pytest_result_by_run_v1`, then dropping the `run_id`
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
- A per-run summary serves the counts. Reading every result of the busiest
  release took 2.5 seconds before any filtering, measured on dev. (build)
- The summary is written on read, not on submit: a counter per result would add
  a write to every submission and count a retried one twice. (build)
