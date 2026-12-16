# ARGUS-141 — Pytest results of a release or a view

## Problem

The pytest overview widget on a release dashboard or a view is meant to show the
pytest results of that release or view. It shows the results of every release
instead, and it takes more than 5 seconds, often more than 10, to do so.

The widget sends the release or view id, and the service drops it. Each request
then lists every test name in the pytest results table, which walks every
partition, and reads the results of every name in the time window, about
333 thousand names in batches of 100. It counts, charts and sorts that whole set
in the web worker. A user-field filter adds a lookup whose batches multiply 90
names by 90 timestamps. The command line `argus pytest results` calls the same
code with no scope at all.

The table carries global secondary indexes on `test_id` and `release_id`.
Every submitted result writes both of them. Only the test move and two API
routes with no caller in the frontend read them.

## Who it affects

- Engineers who open the pytest widget on a release dashboard or a view to
  see how the dtest and pytest runs of that release went.
- Engineers and agents who query results with `argus pytest results`.
- Every dtest and pytest job that submits results, through the write cost
  of the two indexes.

## Evidence

Jira issue ARGUS-141:

```text
Use multiple tables to filter instead of complex filtering on a single table.
Remove the test id and release id indicies.
```

The release and view ids are dropped,
`argus/backend/service/views_widgets/pytest.py`:

```python
    async def view_results(self, view_id: UUID, args):
        return await self.result_filter(args)

    async def release_results(self, release_id: UUID, args):
        return await self.result_filter(args)
```

Every request lists every test name, then reads each one,
`PytestViewService.result_filter`:

```python
        unique_tests: list[str] = [
            name for (name,) in
            await PytestResultTable.find().distinct().only("name").values_list("name").timeout(60.0).all()
        ]
```

```python
        for sequential_batch in chunk(unique_tests, 1000):
            batches = await asyncio.gather(*(
                PytestResultTable.find(name__in=partition_chunk, **query_filters)
                .only(*columns).values_list(*columns).consistency("ONE").timeout(60.0).all()
                for partition_chunk in chunk(sequential_batch, 100)
            ))
```

The user-field filter,

```python
            batches = await asyncio.gather(*(
                PytestUserField.find(name__in=[r["name"] for r in batch], id__in=[r["id"] for r in batch])
                .consistency("ONE").timeout(60.0).all()
                for batch in chunk(results)
            ))
```

Production, sampled on 2026-12-16 (token slices over 1/512 of the ring, 80 runs
of the last 90 days):

```text
pytest_v2 rows               ~114 million
pytest_v2 distinct names     ~333 thousand
user fields per result       12.5 on average, 26 at most
results per dtest run        ~1360 on average, 3960 at most
generic runs, last 30 days   1756; busiest release: 391 dtest runs, ~530 thousand results
```

Production Prometheus, the last 90 days:

```text
api.view_api.pytest.get_pytest_results        5 x "200 OK", 1 x "500 INTERNAL SERVER ERROR"
api.view_api.pytest.get_view_pytest_results   1 x "200 OK"
widget requests by duration: 1 in 5-7.5 s, 2 in 7.5-10 s, 4 over 10 s
api.client_api.submit_pytest_result           6.6 million x "200 OK", 52 ms on average (last 30 days)
```

## What good looks like

- The widget on a release dashboard shows only the results of that release's
  tests, and on a view only the results of the view's tests.
- The widget answers in under 2 seconds for the busiest release over the
  default 30-day window, with the totals, the status chart and the per-day
  chart matching the results it lists.
- The status, marker, text and user-field filters keep working on that scope.
- `argus pytest results` asks for a release, a view or a test, and answers from
  that scope.
- Submitting a result no longer writes the `test_id` and `release_id`
  indexes, and costs no more writes than it does today.

## Out of scope

- A full-text index over pytest results.
- The run page's pytest tab and the per-test statistics endpoints the
  pytest reporter calls.
- Results older than 90 days in the widget.
- Retiring the `pytest_user_field` table.
- Changes to what the pytest reporter sends.
