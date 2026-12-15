import pytest

pytestmark = pytest.mark.docker_required


def _state(client) -> dict:
    res = client.get("/api/v1/user/features")
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "ok", body
    return body["response"]


def _mark(client, feature_ids) -> dict:
    res = client.post("/api/v1/user/features/learned", json={"feature_ids": feature_ids})
    assert res.status_code == 200
    return res.json()


def _learned_ids(client) -> set[str]:
    return {item["feature_id"] for item in _state(client)["learned"]}


def test_state_defaults_to_tutorials_on_and_nothing_learned(profile_client):
    assert _state(profile_client) == {"show_tutorials": True, "learned": []}


def test_marked_features_are_listed_back(profile_client):
    body = _mark(profile_client, ["ai-cli-page", "event-search"])
    assert body["status"] == "ok"
    assert sorted(body["response"]["learned"]) == ["ai-cli-page", "event-search"]

    learned = _state(profile_client)["learned"]
    assert {item["feature_id"] for item in learned} == {"ai-cli-page", "event-search"}
    assert all(item["learned_at"] for item in learned)


def test_marking_a_feature_twice_keeps_one_entry(profile_client):
    _mark(profile_client, ["ai-cli-page"])
    _mark(profile_client, ["ai-cli-page", "ai-cli-page"])
    assert [item["feature_id"] for item in _state(profile_client)["learned"]] == ["ai-cli-page"]


@pytest.mark.parametrize("feature_ids", [
    [],
    ["Not-A-Slug"],
    ["-leading-dash"],
    ["a" * 65],
    [f"feature-{n}" for n in range(101)],
])
def test_invalid_feature_ids_are_rejected(profile_client, feature_ids):
    body = _mark(profile_client, feature_ids)
    assert body["status"] == "error"
    assert _learned_ids(profile_client) == set()


def test_feature_state_requires_a_user(anon_client):
    assert anon_client.get("/api/v1/user/features").status_code == 403
    assert anon_client.post("/api/v1/user/features/learned",
                            json={"feature_ids": ["ai-cli-page"]}).status_code == 403


def test_preference_post_turns_tutorials_off(profile_client):
    res = profile_client.post("/api/v1/user/preferences", json={"key": "show_tutorials", "value": False})
    assert res.json() == {"status": "ok", "response": {"event_summaries": True, "show_tutorials": False}}
    assert _state(profile_client)["show_tutorials"] is False


def test_preference_post_rejects_an_unknown_key(profile_client):
    res = profile_client.post("/api/v1/user/preferences", json={"key": "no_such_preference", "value": True})
    body = res.json()
    assert body["status"] == "error"
    assert body["response"]["exception"] == "DataValidationError"
