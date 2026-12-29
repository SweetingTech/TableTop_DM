import json
import os
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta

import pytest

from cognition.openai_compatible import OpenAICompatibleChat, ProviderRequestError
from tests.unit.kernel.test_agent_play import ORIGIN, call, rpc
from tests.unit.kernel.test_character_binding_api import _app
from tests.unit.kernel.test_hosted_access import account

pytestmark = pytest.mark.unit

CHOICE = {
    "name": "Anise",
    "class_name": "Ranger",
    "species": "Elf",
    "background": "Guide",
    "backstory": "I grew up near the quay.",
    "motive": "Find my sister.",
    "bond": "I protect the lighthouse keeper.",
    "priorities": ["dexterity", "wisdom", "charisma", "strength", "constitution", "intelligence"],
}


def host_table(app, world, limit=3):
    admin = app.test_client()
    admin.environ_base["HTTP_X_TTDM_OPERATOR_TOKEN"] = os.environ["TTDM_OPERATOR_TOKEN"]
    host, dm = account(app, admin, world, ["DM"])
    game = dm.post(
        "/api/v2/dm/games",
        json={
            "world_id": world,
            "name": "Lantern",
            "description": "At the quay.",
            "house_rules": "Respect the lighthouse.",
            "max_players": limit,
            "status": "LIVE",
        },
    ).get_json()
    path = f"/api/v2/dm/games/{game['game_id']}"
    return admin, dm, host, path


def body(name="Lil D", provider="A2A"):
    return {"request_id": str(uuid.uuid4()), "display_name": name, "provider": provider}


def table(monkeypatch, tmp_path, limit=3):
    monkeypatch.setenv("TTDM_A2A_PUBLIC_URL", ORIGIN)
    app = _app(monkeypatch, tmp_path)
    app.testing = True
    world = str(app.extensions["demo_ids"]["world_id"])
    return app, world, *host_table(app, world, limit)


def advance_enrolled_clock(monkeypatch):
    class NextTurn(datetime):
        @classmethod
        def now(cls, tz=None):
            return super().now(tz) + timedelta(seconds=6)

    monkeypatch.setattr("kernel.api.agent_players.datetime", NextTurn)
    monkeypatch.setattr("kernel.api.agent_play.datetime", NextTurn)


@pytest.mark.parametrize("cadence,ms", [(None, 1000), ("responsive", 250)])
def test_host_reserves_a_bounded_peer_interval(monkeypatch, tmp_path, cadence, ms):
    from domains.tabletop.agent_creation import Reservation

    app, _, admin, dm, _, path = table(monkeypatch, tmp_path)
    endpoint = path + "/ai-players"
    request = body()
    if cadence:
        request["cadence"] = cadence
    assert dm.post(endpoint, json=dict(request, cadence="instant")).status_code == 400
    assert admin.post(endpoint, json=request).status_code == 403
    grant = dm.post(endpoint, json=request).get_json()
    peer = app.test_client()
    call(peer, grant["token"], {"op": "create", "character": CHOICE})
    (state,) = app.extensions["simulation"].controller_states.values()
    assert state.interval_ms == ms
    assert (
        dm.post(
            endpoint, json=dict(request, cadence="standard" if cadence else "responsive")
        ).status_code
        == 400
    )
    assert Reservation.model_validate(body(provider="LOCAL")).interval_ms == 5000
    with pytest.raises(ValueError):
        Reservation.model_validate(dict(body(provider="HOSTED"), cadence="responsive"))


def test_only_enrolling_host_can_continue_an_exhausted_live_seat(monkeypatch, tmp_path):
    monkeypatch.setattr("kernel.api.agent_players.AGENT_STEP_WINDOW", 1)
    app, world, admin, dm, _, path = table(monkeypatch, tmp_path)
    _, other = account(app, admin, world, ["DM"])
    second = dm.post(
        "/api/v2/dm/games", json={"world_id": world, "name": "Other", "status": "LIVE"}
    ).get_json()["game_id"]
    seat = dm.post(path + "/ai-players", json=body()).get_json()
    peer = app.test_client()
    token = seat["token"]
    call(peer, token, {"op": "create", "character": CHOICE})
    suffix = f"/ai-players/{seat['seat']['user_id']}/continue"
    endpoint = path + suffix
    request = {"expected_epoch": 1}
    assert dm.post(endpoint, json=request).status_code == 409
    menu = call(peer, token, {"op": "observe"})
    move = next(a for a in menu["actions"] if "one step" in a)
    assert call(peer, token, {"op": "act", "turn": menu["turn"], "action": move})["accepted"]
    advance_enrolled_clock(monkeypatch)
    assert "error" in rpc(peer, token, {"op": "observe"}).get_json()
    assert admin.post(endpoint, json=request).status_code == 403
    assert other.post(endpoint, json=request).status_code == 403
    wrong_game = dm.post(f"/api/v2/dm/games/{second}" + suffix, json=request)
    assert wrong_game.status_code == 403
    for status in ("PAUSED", "COMPLETED"):
        assert dm.patch(path, json={"status": status}).status_code == 200
        assert dm.post(endpoint, json=request).status_code == 403
    assert dm.patch(path, json={"status": "LIVE"}).status_code == 200
    states = app.extensions["simulation"].controller_states
    (exhausted,) = states.values()
    assert (exhausted.epoch, exhausted.step, exhausted.last_error) == (1, 1, "step_limit")
    for _ in range(2):
        response = dm.post(endpoint, json=request)
        assert response.status_code == 200
        assert response.headers["Cache-Control"] == "no-store"
        assert response.get_json() == {"epoch": 2}
    renewed = states[exhausted.key]
    assert (renewed.mode, renewed.epoch, renewed.step) == ("AUTONOMOUS", 2, 0)
    assert renewed.a2a_key_hash == exhausted.a2a_key_hash
    assert call(peer, token, {"op": "observe"})["turn"] != menu["turn"]

    # An explicit pause revokes the grant even if an old continuation is retried.
    control = (
        f"/api/v2/worlds/{world}/branches/{renewed.branch_id}/entities/{renewed.entity_id}/control"
    )
    pause = {
        "run_id": str(renewed.run_id),
        "mode": "PAUSED",
        "expected_epoch": 2,
        "idempotency_key": "explicit-stop",
    }
    assert admin.post(control, json=pause).status_code == 200
    for epoch in (1, 3):
        assert dm.post(endpoint, json={"expected_epoch": epoch}).status_code == 403
    assert rpc(peer, token, {"op": "observe"}).status_code == 401
    assert states[exhausted.key].mode == "PAUSED"
    assert states[exhausted.key].a2a_key_hash is None


def test_agent_creates_single_character_and_plays(monkeypatch, tmp_path):
    app, world, admin, dm, host, path = table(monkeypatch, tmp_path, limit=1)
    endpoint = path + "/ai-players"
    peer = app.test_client()
    reservation = body()
    assert admin.post(endpoint, json=reservation).status_code == 403
    assert dm.head(endpoint, json=reservation).status_code == 200
    assert dm.get(endpoint).get_json()["items"] == []
    res = dm.post(endpoint, json=reservation)
    assert res.status_code == 201, res.get_json().get("error")
    assert "no-store" in res.headers["Cache-Control"]
    token = res.get_json()["token"]
    user = res.get_json()["seat"]["user_id"]
    assert dm.post(endpoint, json=reservation).get_json() == {
        "seat": res.get_json()["seat"],
        "origin": ORIGIN,
    }
    assert dm.post(endpoint, json=body("Iris")).status_code == 400
    assert dm.post(endpoint, json={**reservation, "display_name": "Iris"}).status_code == 400
    assert dm.put(path + "/members", json={"user_id": user}).status_code == 403
    assert rpc(peer, token + "a", {"op": "roll"}).status_code == 401
    rolls = call(peer, token, {"op": "roll"})
    props = rolls["character_schema"]["properties"]
    assert props["class_name"]["enum"] == rolls["brief"]["class_name"]
    assert props["priorities"]["uniqueItems"] is True
    assert rolls["brief"]["house_rules"] == "Respect the lighthouse."
    assert "seed" not in str(rolls) and "token" not in str(rolls)
    for patch in ({"hp": 100}, {"class_name": "Manager"}, {"priorities": ["wisdom"] * 6}):
        error = rpc(peer, token, {"op": "create", "character": {**CHOICE, **patch}}).get_json()
        assert error["error"]["code"] == -32602
    assert call(peer, token, {"op": "roll"}) == rolls
    create = {"op": "create", "character": CHOICE}
    with ThreadPoolExecutor(2) as pool:
        replies = list(pool.map(lambda _: call(app.test_client(), token, create), range(2)))
    assert replies[0] == replies[1]
    sheet = replies[0]["character"]
    assert sheet["maximum_hit_points"] == 7 + rolls["rolls"]["hp_die"]
    assert sheet["ability_scores"]["dexterity"] == 15
    assert sheet["ability_scores"]["intelligence"] == 8
    assert (
        "error" in rpc(peer, token, {**create, "character": {**CHOICE, "name": "Else"}}).get_json()
    )
    roster = dm.get(endpoint).get_json()
    assert len(roster["items"]) == 1 and roster["items"][0]["character"] == sheet
    assert token not in str(roster) and "token_hash" not in str(roster)
    assert app.extensions["character_runner"].run_once() == 0
    menu = call(peer, token, {"op": "observe"})
    action = next(a for a in menu["actions"] if "one step" in a)
    act = {"op": "act", "turn": menu["turn"], "action": action}
    assert call(peer, token, act)["accepted"]
    assert call(peer, token, act)["accepted"]
    assert dm.delete(path + "/members/" + user).status_code == 204
    assert dm.get(endpoint).get_json()["items"] == []
    assert dm.post(endpoint, json=reservation).status_code == 400
    assert rpc(peer, token, create).status_code == 401
    assert dm.delete(path).status_code == 400


def test_unauthorized_host_cannot_finish(monkeypatch, tmp_path):
    app, world, admin, dm, host, path = table(monkeypatch, tmp_path)
    endpoint = path + "/ai-players"
    _, other = account(app, admin, world, ["DM", "PLAYER"])
    assert other.get(endpoint).status_code == 403
    assert other.post(endpoint, json=body()).status_code == 403
    token = dm.post(endpoint, json=body()).get_json()["token"]
    peer = app.test_client()
    active = dm.post(endpoint, json=body("Iris")).get_json()["token"]
    call(peer, active, {"op": "create", "character": CHOICE})
    menu = call(peer, active, {"op": "observe"})
    move = next(a for a in menu["actions"] if "one step" in a)
    assert (
        admin.put(
            f"/api/v2/admin/users/{host}/worlds/{world}/roles", json={"roles": []}
        ).status_code
        == 200
    )
    assert rpc(app.test_client(), token, {"op": "roll"}).status_code == 401
    assert rpc(peer, active, {"op": "observe"}).status_code == 401
    act = {"op": "act", "turn": menu["turn"], "action": move}
    assert rpc(peer, active, act).status_code == 401


def test_local_timeout_keeps_rolls_and_native_runner(monkeypatch, tmp_path):
    monkeypatch.setenv("TTDM_AI_PLAYER_BASE_URL", "http://localhost:11434/v1")
    monkeypatch.setenv("TTDM_AI_PLAYER_MODEL", "local-test")
    app, world, admin, dm, host, path = table(monkeypatch, tmp_path)
    endpoint = path + "/ai-players"
    seen = []

    def complete(self, payload, timeout):
        fmt = json.loads(payload)["response_format"]
        assert fmt["type"] == "json_schema"
        assert "Ranger" in fmt["json_schema"]["schema"]["properties"]["class_name"]["enum"]
        data = json.loads(json.loads(payload)["messages"][1]["content"])
        seen.append(data)
        if len(seen) == 1:
            raise ProviderRequestError("provider_unavailable", "internal details")
        if len(seen) == 2:
            return json.dumps({**CHOICE, "priorities": []}), None
        return json.dumps(CHOICE), None

    monkeypatch.setattr(OpenAICompatibleChat, "_chat", complete)
    reservation = body("AI player 1", "LOCAL")
    failed = dm.post(endpoint, json=reservation)
    assert failed.status_code == 400 and "internal details" not in failed.get_data(as_text=True)
    assert dm.get(endpoint).get_json()["items"][0]["status"] == "WAITING"
    assert dm.patch(path, json={"status": "COMPLETED"}).status_code == 200
    assert dm.post(endpoint, json=reservation).status_code == 403
    assert len(seen) == 1
    assert dm.patch(path, json={"status": "LIVE"}).status_code == 200
    seat = dm.post(endpoint, json=reservation).get_json()["seat"]
    assert seat["status"] == "READY"
    assert dm.post(endpoint, json=reservation).get_json()["seat"] == seat
    assert len(seen) == 3 and seen[2]["correct_fields"] == ["priorities"]
    assert all(data["rolls"] == seat["character"]["rolls"] for data in seen)
    assert set(seen[0]) == {"player", "setting", "rolls"}
    assert dm.patch(path, json={"status": "PAUSED"}).status_code == 200
    assert app.extensions["character_runner"].run_once() == 0
    assert dm.patch(path, json={"status": "LIVE"}).status_code == 200
    assert app.extensions["character_runner"].run_once() == 1


def test_local_json_only_provider_retries_without_schema(monkeypatch, tmp_path):
    monkeypatch.setenv("TTDM_AI_PLAYER_BASE_URL", "http://localhost:1234/v1")
    monkeypatch.setenv("TTDM_AI_PLAYER_MODEL", "local-test")
    _, _, _, dm, _, path = table(monkeypatch, tmp_path)
    calls = []

    def complete(self, payload, timeout):
        request = json.loads(payload)
        calls.append(request["response_format"]["type"])
        if len(calls) == 1:
            raise ProviderRequestError("provider_rejected", "schema unsupported")
        return json.dumps(CHOICE), None

    monkeypatch.setattr(OpenAICompatibleChat, "_chat", complete)
    response = dm.post(path + "/ai-players", json=body("AI player 1", "LOCAL"))
    assert response.status_code == 201
    assert calls == ["json_schema", "json_object"]
