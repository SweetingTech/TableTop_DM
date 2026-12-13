from __future__ import annotations

import secrets
import uuid
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest

from kernel.api.app import create_app

pytestmark = pytest.mark.unit


def configure_table(monkeypatch, tmp_path):
    token = secrets.token_urlsafe(32)
    monkeypatch.setenv("TTDM_OPERATOR_TOKEN", token)
    app = create_app(artifact_root=tmp_path)
    admin = app.test_client()
    admin.environ_base["HTTP_X_TTDM_OPERATOR_TOKEN"] = token
    world = admin.post("/api/v2/worlds", json={"name": "Quay " + uuid.uuid4().hex}).get_json()[
        "world_id"
    ]
    return app, admin, world


def roles(admin, user, world, grants):
    result = admin.put(f"/api/v2/admin/users/{user}/worlds/{world}/roles", json={"roles": grants})
    assert result.status_code == 200


def account(app, admin, world, grants):
    name = "guest" + uuid.uuid4().hex[:10]
    password = secrets.token_urlsafe(24)
    user = admin.post(
        "/api/v2/admin/users",
        json={
            "username": name,
            "temporary_password": password,
            "profile": {"display_name": name, "bio": "private", "email": "private@example.com"},
        },
    ).get_json()["user"]["user_id"]
    roles(admin, user, world, grants)
    client = app.test_client()
    assert (
        client.post("/api/v2/auth/login", json={"username": name, "password": password}).status_code
        == 200
    )
    assert (
        client.post(
            "/api/v2/auth/change-password",
            json={"current_password": password, "new_password": secrets.token_urlsafe(24)},
        ).status_code
        == 200
    )
    return user, client


def exercise_access(app, admin, world):
    host, dm = account(app, admin, world, ["DM"])
    assistant, co = account(app, admin, world, ["DM", "PLAYER"])
    guest, player = account(app, admin, world, ["PLAYER"])
    other_world = admin.post(
        "/api/v2/worlds", json={"name": "Hills " + uuid.uuid4().hex}
    ).get_json()["world_id"]
    for user in (guest, assistant, host):
        roles(admin, user, other_world, ["DM", "PLAYER"])
    eligible = f"/api/v2/dm/worlds/{world}/eligible-users"
    assert player.get(eligible).status_code == 403
    users = dm.get(eligible).get_json()["items"]
    row = next(row for row in users if row["user_id"] == guest)
    assert set(row) == {"user_id", "profile", "world_roles"}
    assert set(row["profile"]) == {"display_name"}
    assert row["world_roles"] == [{"world_id": world, "roles": ["PLAYER"]}]
    game, other = [
        dm.post(
            "/api/v2/dm/games", json={"world_id": world, "name": name, "max_players": 1}
        ).get_json()["game_id"]
        for name in ("Tavern", "Harbor")
    ]
    manage = f"/api/v2/dm/games/{game}"
    sessions = f"/api/v2/games/{game}/sessions"
    invite = f"/api/v2/games/{game}/invitation"
    session = dm.post(
        manage + "/sessions",
        json={
            "scheduled_for": "2027-01-03T14:00:00-05:00",
            "public_notes": "Arrive early",
            "dm_notes": "Private twist",
            "title": "At dusk",
        },
    )
    assert session.status_code == 201
    sid = session.get_json()["session_id"]
    for endpoint in [
        f"/api/v2/dm/games/{other}/sessions/{sid}",
        manage + "/sessions/" + str(uuid.uuid4()),
    ]:
        assert dm.patch(endpoint, json={"title": "overwritten"}).status_code == 404
    assert dm.get(f"/api/v2/games/{other}/sessions").get_json()["items"] == []
    patch = manage + "/sessions/" + sid
    assert dm.patch(patch, json={"status": "UNKNOWN"}).status_code == 400
    for status in ("CANCELLED", "COMPLETED"):
        closed = dm.patch(patch, json={"status": status})
        assert closed.status_code == 200
        assert closed.get_json()["ended_at"] is None
    assert dm.patch(patch, json={"scheduled_for": "2027-01-03T14:00:00"}).status_code == 400
    changed = dm.patch(patch, json={"scheduled_for": None, "status": "LIVE"}).get_json()
    assert (
        changed["started_at"] and changed["scheduled_for"] is None and changed["title"] == "At dusk"
    )
    card = player.post(
        "/api/v2/player/characters", json={"world_id": world, "name": "Rae"}
    ).get_json()
    seat = {"user_id": guest, "character_id": card["character_id"]}
    add = manage + "/members"
    assert dm.put(add, json={**seat, "status": "READY"}).status_code == 403
    assert dm.put(add, json=seat).status_code == 200
    assert player.get("/api/v2/player/characters").get_json()["items"][0]["entity_id"] is None
    assert dm.put(add, json={"user_id": assistant, "membership_role": "CO_DM"}).status_code == 200
    assert co.get("/api/v2/games").get_json()["items"] == []
    assert co.get(sessions).status_code == 403
    assert co.patch(patch, json={"dm_notes": "injected"}).status_code == 403
    assert player.get(sessions).status_code == 403
    assert "Private twist" not in player.get("/api/v2/games/invitations").get_data(as_text=True)
    assert co.post(invite, json={"accept": True, "membership_role": "PLAYER"}).status_code == 400
    assert co.post(invite, json={"accept": True, "membership_role": "CO_DM"}).status_code == 200
    assert co.get(sessions).get_json()["items"][0]["dm_notes"] == "Private twist"
    assert (
        player.post(
            invite,
            json={
                "accept": True,
                "membership_role": "PLAYER",
                "character_id": card["character_id"],
            },
        ).status_code
        == 200
    )
    assert player.get("/api/v2/player/characters").get_json()["items"][0]["entity_id"] is None
    assert dm.put(add, json=seat).status_code == 200
    assert player.get("/api/v2/player/characters").get_json()["items"][0]["entity_id"]
    public = player.get(sessions).get_json()["items"][0]
    assert public["dm_notes"] is None and public["public_notes"] == "Arrive early"
    assert player.get("/api/v2/games?view=dm").get_json()["items"] == []
    assert dm.delete(manage).status_code == 400
    # Recreate the legacy state where the original invite already granted control.
    repository = app.extensions["character_decisions"].cards
    game_id, guest_id = uuid.UUID(game), uuid.UUID(guest)
    ready = repository.get_game(game_id).member(guest_id)
    repository.set_member(
        game_id, ready.model_copy(update={"status": "INVITED", "joined_at": None})
    )
    assert (
        player.post(
            invite,
            json={
                "accept": False,
                "membership_role": "PLAYER",
                "character_id": card["character_id"],
            },
        ).status_code
        == 400
    )
    assert dm.delete(add + "/" + guest).status_code == 204
    assert dm.put(add, json=seat).status_code == 200
    assert (
        player.post(
            invite,
            json={
                "accept": True,
                "membership_role": "PLAYER",
                "character_id": card["character_id"],
            },
        ).status_code
        == 200
    )
    assert dm.put(add, json=seat).status_code == 200
    assert repository.get_game(game_id).member(guest_id).status == "READY"
    for user, client in [(assistant, co), (guest, player), (host, dm)]:
        roles(admin, user, world, ["PLAYER"] if user != guest else ["DM"])
        assert client.get("/api/v2/games").get_json()["items"] == []
        assert client.get(sessions).status_code == 403
        assert client.patch(patch, json={"public_notes": "bad"}).status_code == 403
        assert client.post(manage + "/sessions", json={"title": "bad"}).status_code == 403
        assert client.patch(manage, json={"status": "LIVE"}).status_code == 403
        assert client.delete(add + "/" + guest).status_code == 403
        assert client.delete(manage).status_code == 403
    return sessions, co


def exercise_capacity(app, second, admin, world):
    guests = [account(app, admin, world, ["PLAYER"]) for _ in range(2)]
    game = admin.post(
        "/api/v2/dm/games", json={"world_id": world, "name": "Last place", "max_players": 1}
    ).get_json()["game_id"]
    url = f"/api/v2/dm/games/{game}"
    barrier = Barrier(2)

    def compete(index):
        client = (app, second)[index].test_client()
        client.environ_base.update(admin.environ_base)
        barrier.wait(timeout=10)
        return client.put(url + "/members", json={"user_id": guests[index][0]}).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(compete, range(2)))
    assert sorted(results) == [200, 400]
    winner = results.index(200)
    other = guests[1 - winner][0]
    assert (
        guests[winner][1]
        .post(
            f"/api/v2/games/{game}/invitation", json={"accept": False, "membership_role": "PLAYER"}
        )
        .get_json()["status"]
        == "LEFT"
    )
    assert admin.put(url + "/members", json={"user_id": other}).status_code == 200
    assert admin.patch(url, json={"max_players": 2}).status_code == 200
    assert admin.put(url + "/members", json={"user_id": guests[winner][0]}).status_code == 200
    assert admin.patch(url, json={"max_players": 1}).status_code == 400
    assert admin.delete(url + "/members/" + other).status_code == 204
    assert admin.patch(url, json={"max_players": 1}).status_code == 200


def test_reference_access_and_last_seat(monkeypatch, tmp_path):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    app, admin, world = configure_table(monkeypatch, tmp_path)
    exercise_access(app, admin, world)
    exercise_capacity(app, app, admin, world)
