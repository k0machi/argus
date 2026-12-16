"""Copy the pytest results of recent generic runs into ``argus_tablets.pytest_result_by_run_v1``.

The pytest widget reads one ``pytest_result_by_run_v1`` partition per run, and the
status counts of a settled run from ``pytest_run_summary_v1`` (ARGUS-141).
The new release writes that table for every new result; this script fills it
for the generic runs that started in the last ``--days`` days, 90 by default.
Older runs stay in ``pytest_v2`` only, and the widget shows nothing for them.

For each run it reads the ``pytest_v2`` rows through the ``run_id`` index and
the ``pytest_user_field`` rows of each result, and writes one
``pytest_result_by_run_v1`` row per result. For a settled run it also writes the
summary the widget would otherwise write on its first read. Every write is an
upsert of the same values, so re-running is safe. A run that fails is logged and the copy
continues; the summary reports how many failed, and a re-run retries them.

The deploy:

1. Run ``sync-models`` with the new release: it creates the two tables.
2. Flip to the new release.
3. Run this script.
4. Drop the two indexes that only the old release read, in the main keyspace::

       DROP INDEX IF EXISTS argus.pytest_v2_test_id_idx;
       DROP INDEX IF EXISTS argus.pytest_v2_release_id_idx;

    uv run python scripts/migration/migration_2026-12-16_backfill_pytest_result_by_run.py
    uv run python scripts/migration/migration_2026-12-16_backfill_pytest_result_by_run.py --days 30
    uv run python scripts/migration/migration_2026-12-16_backfill_pytest_result_by_run.py --run-id <uuid>
"""

import argparse
import asyncio
import logging
from datetime import UTC, datetime, timedelta
from uuid import UUID

from argus.backend.db import ScyllaCluster
from argus.backend.models.pytest import PytestResultByRun, PytestResultTable, PytestUserField
from argus.backend.plugins.generic.model import GenericRun
from argus.backend.service.views_widgets.pytest import PytestViewService
from argus.backend.util.common import gather_limited
from argus.backend.util.logsetup import setup_application_logging


setup_application_logging(log_level=logging.INFO)
LOGGER = logging.getLogger(__name__)
DB = ScyllaCluster.get()

RUN_CONCURRENCY = 4
ROW_CONCURRENCY = 50
PROGRESS_EVERY = 100


def list_runs(days: int, run_id: UUID | None) -> list[dict]:
    since = datetime.now(tz=UTC).replace(tzinfo=None) - timedelta(days=days)
    rows = DB.session.execute(f"SELECT id, start_time, end_time FROM {GenericRun.table_name()}")
    if run_id:
        return [row for row in rows if row["id"] == run_id]
    return [row for row in rows if row["start_time"] and row["start_time"] >= since]


async def copy_result(result: PytestResultTable) -> None:
    fields = await PytestUserField.find(name=result.name, id=result.id).all()
    await PytestResultByRun(
        run_id=result.run_id,
        name=result.name,
        id=result.id,
        status=result.status,
        test_type=result.test_type,
        duration=result.duration,
        message=result.message,
        session_timestamp=result.session_timestamp,
        markers=result.markers,
        user_fields={field.field_name: field.field_value for field in fields if field.field_value is not None},
    ).save()


async def copy_run(run: dict, now: datetime, counts: dict[str, int]) -> None:
    try:
        results = await PytestResultTable.find(run_id=run["id"]).all()
        await gather_limited((copy_result(result) for result in results), limit=ROW_CONCURRENCY)
        if results and PytestViewService.is_settled(run, now):
            await PytestViewService.save_summary(
                run["id"],
                PytestViewService.count(
                    [
                        {"session_timestamp": result.session_timestamp, "id": result.id, "status": result.status}
                        for result in results
                    ]
                ),
            )
            counts["summaries"] += 1
        counts["runs"] += 1
        counts["rows"] += len(results)
    except Exception:
        LOGGER.exception("Failed to copy run %s, continuing", run["id"])
        counts["failed"] += 1
    done = counts["runs"] + counts["failed"]
    if done % PROGRESS_EVERY == 0:
        LOGGER.info("Processed %s runs, %s rows...", done, counts["rows"])


async def backfill(runs: list[dict]) -> dict[str, int]:
    counts = {"runs": 0, "rows": 0, "summaries": 0, "failed": 0}
    now = datetime.now(tz=UTC).replace(tzinfo=None)
    LOGGER.info("Copying the pytest results of %s runs...", len(runs))
    await gather_limited((copy_run(run, now, counts) for run in runs), limit=RUN_CONCURRENCY)
    return counts


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--days", type=int, default=90, help="copy the runs that started in this many days")
    parser.add_argument("--run-id", type=UUID, default=None, help="copy one run instead")
    args = parser.parse_args()

    counts = asyncio.run(backfill(list_runs(args.days, args.run_id)))
    LOGGER.info(
        "Done. %(runs)s runs, %(rows)s rows copied, %(summaries)s summaries written, %(failed)s runs failed.", counts
    )
    if counts["failed"]:
        LOGGER.warning("Re-run the script to retry the %s failed runs.", counts["failed"])


if __name__ == "__main__":
    main()
