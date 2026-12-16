# ARGUS-248 — Staging works on a copy of production data

## Problem

Staging Argus reads and writes the production keyspaces. A feature under test
on staging writes into the same tables that production serves. A bug in that
feature can corrupt or delete production data: runs, events, results, issue
links, user records.

Pointing staging at an empty keyspace removes that risk, but it also removes
what staging is for. Nobody can check a feature against real releases, runs
and events. No tool exists that fills a staging keyspace with production data.
The SCT event and embedding models also name the `argus_tablets` keyspace in
code. A staging Argus given its own main keyspace would still write those
tables in production.

## Who it affects

- Developers and testers who check a change on staging before it ships.
- Every production user, through the data a staging bug could damage.

## Evidence

ARGUS-248, issue text:

> Right now we are using production database on staging, which could lead to
> potential data loss issues with untested features. I propose setting up a
> daily clone job that will clone production keyspaces into _staging ones,
> allowing staging to work safely with live data

`argus/backend/plugins/sct/testrun.py` and `argus/backend/models/argus_ai.py`:

```python
    class Settings:
        name = "sct_event"
        keyspace = "argus_tablets"
```

Production size, read on 2026-12-04 and 2026-12-16:
- About 1.14 billion rows. `pytest_user_field` alone holds about 1.0 billion.
- 117 releases. `scylla-master` has 70,423 SCT runs, `scylla-2026.2` has
  2,866 SCT, 1,763 generic and 108 driver runs.
- The catalog is 140 users, 2,056 groups and 49,564 tests.

## What good looks like

- Staging runs against keyspaces of its own and never writes a production
  table.
- On demand, a staging operator fills those keyspaces with:
  - the production catalog: users, teams, releases, groups, tests, views,
    plans, issues;
  - every run of the releases the operator names, with the run's events,
    nemeses, resources, configs, costs, results, comments and issue links.
- A release dashboard and a run page on staging show the same data as in
  production for the copied releases.
- A refresh of one release finishes in minutes and doesn't slow production.

## Out of scope

- The pytest result tables (`pytest_v2`, `pytest_result_table`,
  `pytest_user_field`), for their size.
- A scheduled or daily clone.
- Removing rows from staging that production no longer holds.
- Deploying staging Argus and its inventory in `scylladb/qatools`.
- Merging the production `argus` and `argus_tablets` keyspaces.
