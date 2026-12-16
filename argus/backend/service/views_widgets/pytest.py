import re
import logging
from collections import Counter
from datetime import UTC, datetime, timedelta
from typing import TypedDict
from uuid import UUID

from coodie.exceptions import DocumentNotFound
from starlette.datastructures import QueryParams

from argus.backend.error_handlers import APIException, DataValidationError
from argus.backend.models.pytest import PytestResultByRun, PytestRunSummary, PytestUserField
from argus.backend.models.web import ArgusRelease, ArgusTest
from argus.backend.plugins.generic.model import GenericRun
from argus.backend.service.views import UserViewService
from argus.backend.util.common import chunk, gather_limited, select_rows
from argus.common.enums import PytestStatus

LOGGER = logging.getLogger(__name__)

RESULT_COLUMNS = ("run_id", "name", "id", "status", "duration", "message", "markers", "session_timestamp", "test_type")
RUN_COLUMNS = ("id", "build_id", "build_number", "start_time", "end_time")
DEFAULT_WINDOW = timedelta(days=30)
SETTLED_AFTER_END = timedelta(hours=1)
SETTLED_AFTER_START = timedelta(days=3)
READ_CONCURRENCY = 16
READ_TIMEOUT = 30.0

type StatusCounts = Counter[tuple[str, str]]


class PytestViewServiceException(APIException):
    pass


class PytestResult(TypedDict):
    total: int
    hits: list[dict]
    barChart: dict
    pieChart: dict


class PytestViewService:
    @staticmethod
    def stringify_result(result: dict) -> str:
        try:
            markers = " ".join(f"{mark}" for mark in (result["markers"] or []))
            return f"{result['name']} {result['message'] or ''} {markers}".lower()
        except Exception as exc:
            LOGGER.error("%s", result, exc_info=True)
            raise exc

    async def get_user_fields_for_result(self, name: str, id: str):
        field_rows = await PytestUserField.find(
            name=name,  id=datetime.fromisoformat(id)).all()
        result = {row.field_name: row.field_value for row in field_rows}

        return result

    @staticmethod
    def do_user_field_filter(field: str, value: str, negated: bool, result: dict) -> bool:

        if not (field_value := (result["user_fields"] or {}).get(field)):
            return field not in (result["user_fields"] or {}) if negated else field in (result["user_fields"] or {})

        res = field_value == value

        if negated:
            return not res
        return res

    async def release_results(self, release_id: UUID, args: QueryParams):
        try:
            await ArgusRelease.get(id=release_id)
        except DocumentNotFound as exc:
            raise PytestViewServiceException(f"Release {release_id} does not exist") from exc
        return await self.result_filter(await ArgusTest.find(release_id=release_id).all(), args)

    async def view_results(self, view_id: UUID, args: QueryParams):
        return await self.result_filter(await UserViewService().resolve_view_tests(view_id), args)

    async def test_results(self, test_id: UUID, args: QueryParams):
        try:
            test = await ArgusTest.get(id=test_id)
        except DocumentNotFound as exc:
            raise PytestViewServiceException(f"Test {test_id} does not exist") from exc
        return await self.result_filter([test], args)

    @staticmethod
    def parse_time(value: str | None) -> datetime | None:
        try:
            return datetime.fromtimestamp(int(value), tz=UTC) if value else None
        except (ValueError, OverflowError):
            return None

    @staticmethod
    def parse_user_field_filter(raw: str) -> tuple[bool, str, str]:
        field, separator, value = raw.lstrip("!").partition("=")
        if not separator:
            raise DataValidationError(f"User-field filter '{raw}' is not of the form [!]field=value")
        return raw.startswith("!"), field, value

    @staticmethod
    async def runs_in_window(tests: list[ArgusTest], after: datetime, before: datetime | None) -> list[dict]:
        build_ids = {test.build_system_id for test in tests if test.plugin_name == "generic" and test.build_system_id}
        window = {"start_time__gte": after} | ({"start_time__lte": before} if before else {})
        batches = await gather_limited(
            select_rows(GenericRun.find(build_id=build_id, **window), *RUN_COLUMNS) for build_id in build_ids)
        return [run for batch in batches for run in batch]

    @staticmethod
    def is_settled(run: dict, now: datetime) -> bool:
        ended = run["end_time"] and run["end_time"] < now - SETTLED_AFTER_END
        return bool(ended) or run["start_time"] < now - SETTLED_AFTER_START

    @staticmethod
    def count(rows: list[dict]) -> StatusCounts:
        return Counter(((row["session_timestamp"] or row["id"]).strftime("%Y-%m-%d"), row["status"]) for row in rows)

    @staticmethod
    async def summaries_of(run_ids: list[UUID]) -> dict[UUID, StatusCounts]:
        batches = await gather_limited(
            (select_rows(PytestRunSummary.find(run_id=run_id), "day", "status", "results") for run_id in run_ids),
            limit=READ_CONCURRENCY)
        return {run_id: Counter({(row["day"], row["status"]): row["results"] for row in rows})
                for run_id, rows in zip(run_ids, batches) if rows}

    @staticmethod
    async def save_summary(run_id: UUID, counts: StatusCounts) -> None:
        await gather_limited(PytestRunSummary(run_id=run_id, day=day, status=status, results=results).save()
                             for (day, status), results in counts.items())

    @staticmethod
    async def rows_of_run(run_id: UUID, columns: tuple[str, ...]) -> list[dict]:
        return await select_rows(PytestResultByRun.find(run_id=run_id).timeout(READ_TIMEOUT), *columns)

    @staticmethod
    def prepare_pie_chart(counts: StatusCounts) -> dict[str, int]:
        pie: Counter[str] = Counter()
        for (_, status), results in counts.items():
            pie[status] += results
        return dict(pie)

    @staticmethod
    def prepare_bar_chart(counts: StatusCounts, after: datetime, before: datetime | None) -> dict:
        start = after.date()
        days = [(start + timedelta(days=offset)).strftime("%Y-%m-%d")
                for offset in range(((before or datetime.now(tz=UTC)).date() - start).days + 1)]
        return {
            "labels": days,
            "datasets": [{"label": status.value, "data": [counts.get((day, status.value), 0) for day in days]}
                         for status in PytestStatus],
        }

    async def result_filter(self, tests: list[ArgusTest], args: QueryParams) -> PytestResult:
        limit = int(args.get("limit", 500))
        after = self.parse_time(args.get("after")) or datetime.now(tz=UTC) - DEFAULT_WINDOW
        before = self.parse_time(args.get("before"))
        test = args.get("test")
        statuses = set(args.getlist("status[]"))
        try:
            query = re.compile(args["query"].lower()) if args.get("query") else None
        except re.error as exc:
            raise DataValidationError(f"The query is not a valid regular expression: {exc}") from exc
        filters = [self.parse_user_field_filter(raw) for raw in args.getlist("filters[]")]
        markers = args.getlist("markers[]")

        def status_kept(status: str) -> bool:
            return not statuses or status in statuses

        def kept(row: dict) -> bool:
            return (status_kept(row["status"])
                    and (not test or test in row["name"])
                    and all(marker in (row["markers"] or []) for marker in markers)
                    and (not query or bool(query.search(self.stringify_result(row))))
                    and all(self.do_user_field_filter(field, value, negated, row) for negated, field, value in filters))

        now = datetime.now(tz=UTC).replace(tzinfo=None)
        runs = {run["id"]: run for run in await self.runs_in_window(tests, after, before)}
        columns = RESULT_COLUMNS + (("user_fields",) if filters else ())
        summaries = await self.summaries_of(list(runs))
        rows_by_run: dict[UUID, list[dict]] = {}

        async def read(run_id: UUID) -> None:
            rows = rows_by_run[run_id] = await self.rows_of_run(run_id, columns)
            if run_id not in summaries:
                summaries[run_id] = self.count(rows)
                if rows and self.is_settled(runs[run_id], now):
                    await self.save_summary(run_id, summaries[run_id])

        if test or markers or query or filters:
            await gather_limited((read(run_id) for run_id in runs), limit=READ_CONCURRENCY)
            results = [row for rows in rows_by_run.values() for row in rows if kept(row)]
            counts = self.count(results)
        else:
            await gather_limited((read(run_id) for run_id in runs if run_id not in summaries), limit=READ_CONCURRENCY)
            counts = Counter()
            for run_counts in summaries.values():
                counts.update({key: results for key, results in run_counts.items() if status_kept(key[1])})
            results = []
            candidates = [run_id for run_id in sorted(runs, key=lambda run_id: runs[run_id]["start_time"], reverse=True)
                          if any(status_kept(status) for (_, status), n in summaries[run_id].items() if n)]
            for batch in chunk(candidates, READ_CONCURRENCY):
                await gather_limited(read(run_id) for run_id in batch if run_id not in rows_by_run)
                results.extend(row for run_id in batch for row in rows_by_run[run_id] if kept(row))
                if len(results) >= limit:
                    break

        hits = sorted(results, key=lambda row: row["id"], reverse=True)[:limit]
        return {
            "total": sum(counts.values()),
            "barChart": self.prepare_bar_chart(counts, after, before),
            "pieChart": self.prepare_pie_chart(counts),
            "hits": [{**hit, "build_id": runs[hit["run_id"]]["build_id"],
                      "build_number": runs[hit["run_id"]]["build_number"]} for hit in hits],
        }
