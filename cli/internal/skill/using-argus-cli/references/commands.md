# Argus CLI commands by question

Add `--non-interactive` to every command. Read `argus <command> --help` for
the full flags.

| Question | Command |
|---|---|
| Details of a run | `argus run get --run-id <id>` (`--full` for logs, screenshots, nemeses, resources) |
| Runs of a test | `argus run list --test-id <id> --limit <n>` |
| Errors of an SCT run | `argus run events --run-id <id> [--after T] [--before T] [--raw]` |
| Nemeses of an SCT run | `argus run nemeses --run-id <id> [--with-description]` |
| Result tables of a run | `argus run results --run-id <id>` |
| Pytest results of a run | `argus run pytest-results --run-id <id>` |
| Log files of a run | `argus run logs list --run-id <id>`; `argus run logs download <name> --run-id <id> --dest <dir>` |
| Activity and comments | `argus run activity --run-id <id>`; `argus run comments --run-id <id>` |
| Issues linked to a run, test or release | `argus issue list --run-id <id>` (or `--test-id`, `--release-id`, `--event-id`) |
| Runs linked to an issue | `argus issue runs <issue-key>` (e.g. `SCT-1234`) |
| Generic results across a release | `argus results tables <release>`; `argus results query <release> --table <substring>` |
| Pytest results of a release, view or test | `argus pytest results (--release R \| --view V \| --test-id T) [--test S] [--status S] [--query RE]` |
| Find a test, group or release | `argus search <query> [--release <name>]` |
| A release's tests by group | `argus planner overview` |
| Release plans | `argus planner list`, `argus planner get` |
| Users | `argus users search <term>`, `argus users get` |
| Views | `argus view list [--user U]`, `argus view get` |
| My assigned runs | `argus my-jobs todo`, `argus my-jobs done`, `argus my-jobs planned` |
| Jenkins job parameters | `argus test params` |
| Trigger a build (write) | `argus test execute --release R --test T --dry-run`, then without `--dry-run` after a yes |
| Comment on a run (write) | `argus comment submit --run-id <id> --message <text>` |
| Link an issue (write) | `argus issue add --run-id <id> --issue-url <url> [--event-id <id>]` |
| Server version | `argus api version` |
