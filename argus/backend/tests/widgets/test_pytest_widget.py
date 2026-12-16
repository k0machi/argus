import uuid
from datetime import datetime, timedelta, timezone

import pytest

from argus.backend.service.views_widgets import pytest as pytest_widget


def test_pytest_view_returns_zero(api_client):
    res = api_client.get("/api/v1/views/widgets/pytest/view").json()
    assert res["status"] == "ok"
    assert res["response"] == 0


def test_pytest_user_fields_for_unknown_returns_empty(api_client):
    test_name = "tests/some_test.py::test_thing"
    iso_id = datetime(2024, 1, 1, tzinfo=timezone.utc).isoformat()
    res = api_client.get(
        f"/api/v1/views/widgets/pytest/{test_name}/{iso_id}/fields"
    ).json()
    assert res["status"] == "ok"
    assert res["response"] == {}


def test_pytest_user_fields_invalid_id_errors(api_client):
    res = api_client.get(
        "/api/v1/views/widgets/pytest/foo.py::bar/not-a-date/fields"
    ).json()
    assert res["status"] == "error"


def test_pytest_user_fields_for_seeded_row(api_client, seeded_pytest_row):
    """get_user_fields_for_result returns the user_fields submitted with the row."""
    res = api_client.get(
        f"/api/v1/views/widgets/pytest/{seeded_pytest_row['name']}/{seeded_pytest_row['iso_id']}/fields"
    ).json()
    assert res["status"] == "ok"
    assert res["response"] == {"SCYLLA_MODE": "release"}


WIDGETS = "/api/v1/views/widgets/pytest"


def widget(api_client, scope: str, scope_id, **params) -> dict:
    res = api_client.get(f"{WIDGETS}/{scope}/{scope_id}/results", params=params).json()
    assert res["status"] == "ok", res
    return res["response"]


def names_of(body: dict) -> set[str]:
    return {hit["name"] for hit in body["hits"]}


async def test_release_widget_shows_only_its_release(api_client, widget_job):
    mine = await widget_job({}, {"status": "failure"})
    other = await widget_job({})

    body = widget(api_client, "release", mine.release_id)

    assert names_of(body) == set(mine.names)
    assert body["total"] == 2
    assert body["pieChart"] == {"passed": 1, "failure": 1}
    assert not names_of(body) & set(other.names)


async def test_view_widget_shows_only_its_tests(api_client, widget_job):
    mine = await widget_job({})
    other = await widget_job({})
    resp = api_client.post("/api/v1/views/create", json={
        "name": f"pytest_widget_view_{uuid.uuid4().hex[:8]}", "items": [f"test:{mine.test_id}"], "settings": "{}",
    }).json()
    assert resp["status"] == "ok", resp

    body = widget(api_client, "view", resp["response"]["id"])

    assert names_of(body) == set(mine.names)
    assert not names_of(body) & set(other.names)


async def test_test_widget_shows_its_results_with_their_build(api_client, widget_job):
    job = await widget_job({})

    [hit] = widget(api_client, "test", job.test_id)["hits"]

    assert hit["name"] == job.names[0]
    assert hit["run_id"] == job.run_id
    assert hit["build_id"] == job.build_id
    assert hit["build_number"] == 7


async def test_a_run_started_before_the_window_is_left_out(api_client, widget_job):
    job = await widget_job({})
    after = int((datetime.now(timezone.utc) + timedelta(hours=1)).timestamp())

    body = widget(api_client, "release", job.release_id, after=after)

    assert body["total"] == 0
    assert body["hits"] == []


@pytest.mark.parametrize("params, kept", [
    ({"status[]": "failure"}, {"failing"}),
    ({"markers[]": "slow"}, {"marked"}),
    ({"query": "boom"}, {"failing"}),
    ({"test": "marked"}, {"marked"}),
    ({"filters[]": "SCYLLA_MODE=debug"}, {"debug"}),
    ({"filters[]": "!SCYLLA_MODE=debug"}, {"failing", "marked"}),
])
async def test_filters_apply_to_the_scope(api_client, widget_job, params, kept):
    job = await widget_job(
        {"name": "failing", "status": "failure", "message": "boom", "user_fields": {"SCYLLA_MODE": "release"}},
        {"name": "marked", "markers": ["slow"], "user_fields": {"SCYLLA_MODE": "release"}},
        {"name": "debug", "user_fields": {"SCYLLA_MODE": "debug"}},
    )

    body = widget(api_client, "release", job.release_id, **params)

    assert {name.rsplit("_", 1)[0] for name in names_of(body)} == kept
    assert body["total"] == len(kept)


async def test_user_fields_ride_along_only_with_a_user_field_filter(api_client, widget_job):
    job = await widget_job({"user_fields": {"SCYLLA_MODE": "debug"}})

    [plain] = widget(api_client, "release", job.release_id)["hits"]
    [filtered] = widget(api_client, "release", job.release_id, **{"filters[]": "SCYLLA_MODE=debug"})["hits"]

    assert "user_fields" not in plain
    assert filtered["user_fields"] == {"SCYLLA_MODE": "debug"}


async def test_a_malformed_filter_is_an_error(api_client, widget_job):
    job = await widget_job({})

    for params in ({"query": "("}, {"filters[]": "no_equals_sign"}):
        res = api_client.get(f"{WIDGETS}/release/{job.release_id}/results", params=params).json()
        assert res["status"] == "error", params


@pytest.mark.parametrize("scope", ["release", "view", "test"])
def test_unknown_scope_is_an_error(api_client, scope):
    res = api_client.get(f"{WIDGETS}/{scope}/{uuid.uuid4()}/results").json()

    assert res["status"] == "error"


def test_the_unscoped_route_is_gone(api_client):
    assert api_client.get(f"{WIDGETS}/results").status_code == 404


async def test_a_settled_run_counts_the_same_from_its_summary(api_client, widget_job, monkeypatch):
    monkeypatch.setattr(pytest_widget, "SETTLED_AFTER_END", timedelta(0))
    job = await widget_job({}, {"status": "failure"}, {"status": "failure"})
    assert api_client.post(f"/api/v1/client/testrun/generic/{job.run_id}/finalize").json()["status"] == "ok"

    from_rows = widget(api_client, "release", job.release_id)
    from_summary = widget(api_client, "release", job.release_id, **{"status[]": "failure"})
    again = widget(api_client, "release", job.release_id)

    assert from_rows["pieChart"] == again["pieChart"] == {"passed": 1, "failure": 2}
    assert from_rows["barChart"] == again["barChart"]
    assert from_summary["total"] == 2
    assert len(from_summary["hits"]) == 2
    assert names_of(again) == set(job.names)


async def test_hits_are_the_newest_up_to_the_limit(api_client, widget_job):
    job = await widget_job({}, {}, {})

    body = widget(api_client, "release", job.release_id, limit=2)

    assert body["total"] == 3
    assert [hit["name"] for hit in body["hits"]] == job.names[:0:-1]


async def test_counts_add_up_across_the_runs_of_a_scope(api_client, widget_job):
    first = await widget_job({}, {"status": "failure"})
    second = await widget_job({}, job=first)

    body = widget(api_client, "release", first.release_id)

    assert body["total"] == 3
    assert body["pieChart"] == {"passed": 2, "failure": 1}
    assert names_of(body) == set(first.names + second.names)
