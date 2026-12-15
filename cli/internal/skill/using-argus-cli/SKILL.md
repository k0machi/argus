---
name: using-argus-cli
description: Use when the user asks about Argus test runs, SCT events, nemeses, logs, generic or pytest results, release plans, views, users, run comments or linked issues, or wants to trigger or inspect a Jenkins test through Argus. Also when the user pastes an argus.scylladb.com link. Drives Argus through the `argus` command-line tool.
---

# Using the Argus CLI

## Overview

Argus tracks the runs of automated test pipelines: SCT, driver matrix,
Sirenada and generic results, with their events, logs, results and the
issues linked to them. The `argus` command-line tool is how an agent reads
and changes Argus. Argus has no MCP server; use the CLI.

Every command's `--help` is the authoritative flag reference. Read it before
you guess a flag. This skill covers the workflow and the judgment calls
around the commands. `references/commands.md` maps common questions to
commands.

## Rules for every call

- **Pass `--non-interactive` on every call.** Without it, an expired
  credential opens an interactive re-authentication and the command hangs
  with no output.
- Output is JSON by default; parse it. Add `--text` only to show a table to
  the user.
- Add `--no-cache` when the user asks about something that changes while
  they watch (a running test, a comment just posted).
- When a call fails with an authentication error, stop and ask the user to
  run `argus auth` (browser login) or to set `ARGUS_AUTH_TOKEN` and the
  Cloudflare service token variables for a headless machine. Do not try to
  authenticate for them.
- Check the CLI exists with `argus version`. When it is missing, point the
  user to the "AI & CLI" page of their Argus instance.

## Reading a link

| Link shape | Command |
|---|---|
| `/tests/<plugin>/<run_id>` | `argus run get --run-id <run_id> --non-interactive` |
| `/test_run/<run_id>` | `argus run get --run-id <run_id> --non-interactive` |
| `/test/<build_id>/<build_number>` | `argus run get --build-id <build_id> --build-number <n> --non-interactive` |
| `/test/<test_id>/runs` | `argus run list --test-id <test_id> --non-interactive` |

A Jenkins build URL maps to `--build-id` (the job path, without `job/`
segments) and `--build-number`.

## Investigating a failed run

1. `argus run get --run-id <id>` for the status, the version and the
   backend.
2. `argus run events --run-id <id>` for the CRITICAL and ERROR events. The
   events come summarized; add `--raw` when the user needs the original
   text.
3. `argus run nemeses --run-id <id>` when the run is a longevity with
   nemeses: match failed nemeses with the event times.
4. `argus issue list --run-id <id>` for the issues already linked, before
   you suggest a new one.
5. `argus run logs list --run-id <id>`, then `argus run logs download
   <log-name> --run-id <id> --dest <dir>` only when the events do not
   explain the failure. Logs are large; download one at a time.
6. `argus run activity --run-id <id>` and `argus run comments --run-id <id>`
   for what people already said.

Report what you found with the event timestamps and the run link. Say which
step you skipped and why.

## Changing Argus

These commands write. Show the user what you will send and get a yes before
each call:

- `argus comment submit|update|delete`
- `argus issue add`
- `argus planner create|update|delete`
- `argus view create|update|delete`
- `argus test execute` (always run with `--dry-run` first and show the
  merged parameters), `argus test move`

For release plans and label-based test triggering, use the
`managing-argus-release-plans` skill when it is installed.

## Finding things

- Tests, groups and releases by name: `argus search <query>` (scope with
  `--release`). Its `build_system_id` is the unambiguous test reference.
- People: `argus users search <term>`; use the username in mentions and
  assignments.
- The user's own work: `argus my-jobs todo`, `argus my-jobs planned`.
