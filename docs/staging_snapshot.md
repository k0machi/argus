# Staging snapshot of production

Staging Argus runs on keyspaces of its own and never writes a production
table. `snapshot-prod` fills those keyspaces with production data on demand.
It copies the whole catalog plus every run of the releases you name.

## Setting up the staging keyspace

Staging uses one keyspace on the production cluster, `argus_staging`. Create
it with tablets, which this cluster doesn't turn on by default:

```sql
CREATE KEYSPACE argus_staging
    WITH replication = {'class': 'NetworkTopologyStrategy', 'AWS_EU_NORTH_1': 3}
    AND tablets = {'enabled': true};
```

Point both keyspace keys of staging's `argus_web.yaml` at it:

```yaml
SCYLLA_KEYSPACE_NAME: argus_staging
SCYLLA_TABLETS_KEYSPACE_NAME: argus_staging
```

`SCYLLA_TABLETS_KEYSPACE_NAME` moves the SCT event and event embedding
tables, whose models name `argus_tablets`, into `argus_staging`. Without it
staging would write those tables in production.

Then create the tables:

```bash
python -m argus.backend.cli sync-models
```

The database user staging runs as needs SELECT on `argus` and
`argus_tablets`, and MODIFY on `argus_staging`.

## Taking a snapshot

```bash
python -m argus.backend.cli snapshot-prod --release scylla-2026.2 --release scylla-2026.3
```

On a deployed host the bundle's `bin/argus-cli` shim runs the same module:
`/opt/argus/current/bin/argus-cli snapshot-prod --release scylla-2026.2`. The
Go CLI, `argus`, is a different program.

`--release` takes the exact release name and repeats for more releases. An
unknown name stops the command before anything is copied, and the error lists
the release names that contain the text you gave.

| Option | Default | Meaning |
|---|---|---|
| `--source-keyspace` | `argus` | Production main keyspace |
| `--source-tablets-keyspace` | `argus_tablets` | Production tablets keyspace |
| `--concurrency` | 64 | Requests in flight against the cluster, reads and writes together |

Source and staging share the production cluster, so `--concurrency` is what
keeps the copy from slowing production. One release takes a few minutes.
`scylla-master`, with about 70k SCT runs, takes far longer.

The command prints the rows written per table, the tables it skipped, and
every failed unit with its table and key. It exits with 1 when a unit failed.

## What is copied

- **The whole catalog**:
  - users, OAuth and API tokens, teams;
  - releases, groups, tests;
  - views and their widgets, release plans, monitored tests and groups;
  - GitHub and Jira issues;
  - SSH tunnel keys and the proxy tunnel config;
  - notifications, learned features, `runtime_store`;
  - the chat tables, except presence;
  - the nemesis descriptions and the config parameter names.

  Credentials and tokens come along, so staging behaves like production.
  Every row keeps the TTL it has left, so an SSH tunnel key or an API token
  expires in staging when it expires in production.
  Treat the staging keyspace like the production one.
- **The named releases**:
  - their stats snapshots, distinct versions and images, release summaries,
    cost spans, planner comments, events, run comments and issue links;
  - every run of every plugin, found by `release_id` and by the `build_id` of
    each release test;
  - per run: SCT events, nemeses, resources, packages, stress commands, JUnit
    reports, configs, costs, and event embeddings;
  - per test: generic result tables, cells, best results and graph views.
- **Rebuilt from the copied rows**: the config parameter value indexes, and
  the monthly cost rollup of the named releases.

## What is skipped

- `pytest_v2`, `pytest_result_table`, `pytest_user_field`: about a billion
  rows in production.
- `sct_unprocessed_events` and `argus_investigation_queue_v1`: production
  work queues, which staging would process again.
- `chat_presence_v1`: who has a chat open, kept for 30 seconds.

## Running it again

A re-run writes and overwrites rows. It never deletes. Copying 2026.2 and
later 2026.3 leaves both in staging. A row deleted in production stays in
staging. For a clean start, drop and recreate `argus_staging`, run
`sync-models`, and snapshot again. A run that stopped halfway is completed by
running it again.

Production and staging may run different Argus versions. Each table copies
the columns both sides have, and a table missing on either side is skipped
and named in the output.
