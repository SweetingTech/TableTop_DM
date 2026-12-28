import json
import uuid
from datetime import datetime, timedelta

import pytest

from kernel.api.agent_play import public_origin
from tests.unit.kernel.test_character_binding_api import _app, setup_bound_character
from tests.unit.kernel.test_speech_combat_behavior import prompt, provoke, setup_scene

pytestmark = pytest.mark.unit

ORIGIN = "http://127.0.0.1:8093"
CARD = "/.well-known/agent-card.json"


def connect(seat, limit=3):
    admin, player, _, game, path, run, _ = seat
    grant = path + "/control/a2a"
    body = {"game_id": game["game_id"], "run_id": run, "expected_epoch": 0, "max_steps": limit}
    assert admin.post(grant, json=body).status_code == 403
    assert player.post(grant, json={**body, "game_id": str(uuid.uuid4())}).status_code == 403
    assert (
        player.post(
            path + "/control",
            json={
                "run_id": run,
                "mode": "AUTONOMOUS",
                "idempotency_key": "forged",
                "expected_epoch": 0,
                "a2a_key_hash": "0" * 64,
            },
        ).status_code
        == 403
    )
    response = player.post(grant, json=body)
    assert response.status_code == 201
    assert "no-store" in response.headers["Cache-Control"]
    assert player.post(grant, json=body).status_code == 409
    raw = player.get(path + "/control?run_id=" + run).get_data(as_text=True)
    token = response.get_json()["token"]
    assert token not in raw and "a2a_key_hash" not in raw
    assert json.loads(raw)["control"]["driver"] == "A2A"
    return token


def rpc(client, token, operation):
    return client.post(
        "/a2a",
        headers={"Authorization": "Bearer " + token, "A2A-Version": "1.0"},
        json={
            "jsonrpc": "2.0",
            "id": uuid.uuid4().hex,
            "method": "SendMessage",
            "params": {
                "message": {
                    "messageId": uuid.uuid4().hex,
                    "role": "ROLE_USER",
                    "contextId": "game",
                    "parts": [{"text": json.dumps(operation), "mediaType": "text/plain"}],
                }
            },
        },
    )


def call(client, token, op):
    response = rpc(client, token, op)
    assert response.status_code == 200
    assert response.headers["Cache-Control"] == "no-store"
    result = response.get_json()
    assert "result" in result, result.get("error")
    message = result["result"]["message"]
    assert message["contextId"] == "game" and message["role"] == "ROLE_AGENT"
    return json.loads(message["parts"][0]["text"])


def normal_speech(menu, text):
    action = next(choice for choice in menu["speech_actions"] if "normal voice" in choice)
    assert action in menu["actions"]
    return {"op": "act", "turn": menu["turn"], "action": action, "text": text}


def add_landmark(seat, name, x, **fields):
    admin, _, card, _, path, run, _ = seat
    response = admin.post(
        "/api/v2/commands",
        json={
            "world_id": card["world_id"],
            "branch_id": path.split("/")[6],
            "run_id": run,
            "command_type": "tabletop.entity.spawn",
            "parameters": {
                "entity_id": str(uuid.uuid4()),
                "name": name,
                "entity_type": "LANDMARK",
                "public_state": {"x": x, "y": 0, **fields},
            },
            "idempotency_key": "map:" + uuid.uuid4().hex,
        },
    )
    assert response.status_code == 200, response.get_json()


def travel_choice(menu, name):
    place = next(d for d in menu["scene"]["destinations"] if d["name"] == name)
    return {
        "op": "act",
        "turn": menu["turn"],
        "action": place["steps"][0],
        "destination": place["key"],
    }


def test_travelling_party_requires_an_invitation_and_consent(tmp_path, monkeypatch):
    monkeypatch.setenv("TTDM_A2A_PUBLIC_URL", ORIGIN)
    app = _app(monkeypatch, tmp_path)
    first = setup_bound_character(app)
    second = setup_bound_character(app, game=first[3])
    one, two = connect(first), connect(second)
    client = app.test_client()

    def act(token, prefix):
        menu = call(client, token, {"op": "observe"})
        action = next(a for a in menu["actions"] if a.startswith(prefix))
        assert call(client, token, {"op": "act", "turn": menu["turn"], "action": action})[
            "accepted"
        ]

    act(one, "Form a travelling party")
    advance_peer_clock(monkeypatch)
    act(one, "Invite nearby traveller")
    own = call(client, two, {"op": "observe"})
    assert not own["scene"].get("party_plans")
    assert "Decline party invitation 1" in own["actions"]
    act(two, "Accept party invitation")
    advance_peer_clock(monkeypatch, 5)
    assert call(client, two, {"op": "observe"})["scene"]["party_plans"]
    # The invitee can react to an identified attack on the founder. No landmark,
    # player-directed hit or shared access to the founder's feed is required.
    admin, _, card, _, path, run, _ = first
    base = {"world_id": card["world_id"], "branch_id": path.split("/")[6], "run_id": run}
    created = admin.post(
        f"/api/v2/worlds/{card['world_id']}/entities",
        json={
            "world_id": card["world_id"],
            "branch_id": base["branch_id"],
            "controller_actor_id": str(app.extensions["demo_ids"]["actor_id"]),
            "name": "Challenger",
            "entity_type": "NPC",
            "public_state": {"x": 1, "y": 0, "hp": 8, "damage_bonus": -10},
        },
    )
    assert created.status_code == 201
    npc = created.get_json()["entity_id"]
    provoke(admin, base, npc, card, "challenge-party")
    witness = call(client, two, {"op": "observe"})
    assert witness["scene"]["threats_to_companions"] == ["Challenger"]
    assert witness["scene"]["travel_interrupted"]
    assert "Take a defensive guard" in witness["actions"]
    act(two, "Try a basic melee attack")
    assert npc not in str(witness)


def test_party_waypoint_is_an_offer_and_each_member_can_stop(tmp_path, monkeypatch):
    from cognition.expedition import travel_choices

    monkeypatch.setenv("TTDM_A2A_PUBLIC_URL", ORIGIN)
    app = _app(monkeypatch, tmp_path)
    first = setup_bound_character(app)
    second = setup_bound_character(app, game=first[3])
    add_landmark(first, "Dock", 2)
    add_landmark(first, "Secret", 3, invisible=True)
    add_landmark(first, "Arch", 4)
    leader, other = connect(first, limit=6), connect(second, limit=6)
    client = app.test_client()

    def observe(token):
        return call(client, token, {"op": "observe"})

    def proposal(menu, prefix):
        action = next(a for a in travel_choices(menu) if a.startswith(prefix))
        return dict(op="act", turn=menu["turn"], action=action)

    def select(token, prefix, seconds):
        assert call(client, token, proposal(observe(token), prefix))["accepted"]
        advance_peer_clock(monkeypatch, seconds)

    select(leader, "Form a travelling party", 2)
    select(leader, "Invite nearby traveller", 4)
    select(other, "Accept party invitation", 6)
    assert "Secret" not in str(observe(leader))
    assert not any(a.startswith("Set party plan") for a in observe(other)["actions"])
    select(leader, "Set party plan 1 to Dock", 8)
    offered = observe(other)

    def own(view):
        return next(
            row["position"] for row in view["scene"]["surroundings"] if row["reference"] == "self"
        )

    stale = proposal(offered, "Agree to follow")
    select(leader, "Set party plan 1 to Arch", 10)
    assert "error" in rpc(client, other, stale).get_json()
    assert not observe(other)["scene"]["party_plans"][0]["following"]
    select(other, "Agree to follow", 12)
    assert observe(other)["scene"]["party_plans"][0]["following"]
    select(other, "Stop following", 14)
    after = observe(other)
    assert not after["scene"]["party_plans"][0]["following"]
    assert own(offered) == own(after)


def test_travel_requires_visible_destination_and_real_steps(tmp_path, monkeypatch):
    monkeypatch.setenv("TTDM_A2A_PUBLIC_URL", ORIGIN)
    app = _app(monkeypatch, tmp_path)
    admin, player, card, path, run, _, _ = setup_scene(app)
    game = player.get("/api/v2/games?view=player").get_json()["items"][0]
    seat = admin, player, card, game, path, run, None
    add_landmark(seat, "Dock", 2)
    add_landmark(seat, "Hidden", 2, invisible=True)
    add_landmark(seat, "Distant", 80)
    add_landmark(seat, "Upstairs", 1, z=1)
    token = connect(seat, limit=4)
    client = app.test_client()
    observe = {"op": "observe"}
    menu = call(client, token, observe)
    assert [r["name"] for r in menu["scene"]["destinations"]] == ["Dock"]
    bodies = menu["scene"]["surroundings"]
    assert next(r for r in bodies if r.get("name") == "Dock")["landmark"] is True
    assert all("landmark" not in r for r in bodies if r["reference"] == "self")
    first = travel_choice(menu, "Dock")
    for invalid in (
        {"destination": "route-100"},
        {"action": "Try to take one step west"},
        {"destination": {"x": 2, "y": 0}},
        {"destination": "Dock"},
    ):
        assert "error" in rpc(client, token, {**first, **invalid}).get_json()
    spoken = {**normal_speech(menu, "I'll go to the dock."), "destination": first["destination"]}
    assert call(client, token, spoken)["accepted"]
    for x in (0, 1):
        advance_peer_clock(monkeypatch, seconds=2 * (x + 1))
        menu = call(client, token, observe)
        if x:
            line = normal_speech(menu, "I can smell the salt from here.")
            assert "destination" not in line
            assert call(client, token, line)["accepted"]
            advance_peer_clock(monkeypatch, seconds=6)
            menu = call(client, token, observe)
        own = next(p for p in menu["scene"]["surroundings"] if p["reference"] == "self")
        assert own["position"]["x"] == x
        assert menu["scene"]["destinations"][0]["continuing"]
        step = travel_choice(menu, "Dock")
        assert call(client, token, step)["accepted"]
        assert call(client, token, step)["accepted"]
    assert player.get(path + "/control?run_id=" + run).get_json()["control"]["step"] == 4


def advance_peer_clock(monkeypatch, seconds=2):
    # A committed action starts a one-second controller interval.
    class NextTurn(datetime):
        @classmethod
        def now(cls, tz=None):
            return super().now(tz) + timedelta(seconds=seconds)

    monkeypatch.setattr("kernel.api.agent_play.datetime", NextTurn)
    monkeypatch.setattr("kernel.control.datetime", NextTurn)


def test_peer_can_start_and_continue_a_conversation_with_a_quiet_npc(tmp_path, monkeypatch):
    monkeypatch.setenv("TTDM_A2A_PUBLIC_URL", ORIGIN)
    app = _app(monkeypatch, tmp_path)
    admin, player, character, path, run, target, base = setup_scene(app)
    game = player.get("/api/v2/games?view=player").get_json()["items"][0]
    token = connect((admin, player, character, game, path, run, None))
    client = app.test_client()
    observe = {"op": "observe"}
    first = call(client, token, observe)
    assert first["scene"]["heard_speech"] == []

    def speaker_key(view):
        rows = view["scene"]["surroundings"]
        refs = view["speech_references"]
        assert "self" not in refs
        assert all(
            r["reference"] not in refs for r in rows if not r.get("name") or r.get("landmark")
        )
        speaker = next(r for r in rows if r.get("name") == "Nearby speaker")
        return refs[speaker["reference"]]

    key = speaker_key(first)
    assert len(key) == 64 and str(target) not in key
    assert any(
        body.get("name") == "Nearby speaker" and body["health"] > 0
        for body in first["scene"]["surroundings"]
    )
    greeting = dict(normal_speech(first, "Good evening. Is the inn still open?"), aside=True)
    assert call(client, token, greeting)["accepted"]
    advance_peer_clock(monkeypatch)
    own_last = call(client, token, observe)
    assert own_last["hearing_window"][-1]["own"]
    assert own_last["hearing_window"][-1]["aside"]
    assert speaker_key(own_last) == key
    assert greeting["action"] in own_last["speech_actions"]
    prompt(admin, base, target, "npc-reply")
    reply = call(client, token, observe)
    assert reply["turn"] != own_last["turn"]
    heard = reply["scene"]["heard_speech"][-1]
    assert reply["hearing_window"][-1]["speaker"] == key
    assert not reply["hearing_window"][-1]["own"]
    assert reply["hearing_window"][-1]["occurrence"] != own_last["hearing_window"][-1]["occurrence"]
    assert str(target) not in str(reply["hearing_window"])
    assert heard["speaker"] == "Nearby speaker"
    assert heard["text"] == "Hello. How are you?"
    assert target not in str(heard)


def test_peer_can_speak_during_recovery_without_another_physical_turn(tmp_path, monkeypatch):
    from tests.unit.kernel.test_tactical_choices import command
    from tests.unit.kernel.test_world_time import NOW, api_command, clock_game

    monkeypatch.setenv("TTDM_A2A_PUBLIC_URL", ORIGIN)
    app = _app(monkeypatch, tmp_path)
    admin, player, card, path, run, _, base = clock_game(app)
    clock = app.extensions["simulation"].states.get(uuid.UUID(base["branch_id"]))
    api_command(
        admin,
        base,
        "tabletop.clock.configure",
        {
            "expected_epoch": 1,
            "wall_time": NOW.isoformat(),
            "paused": False,
            "executor_actor_id": clock.projections["tabletop.clock"]["singleton"][
                "executor_actor_id"
            ],
        },
        "resume",
    )
    assert command(player, base, card, "tabletop.combat.guard", {}, "guard").status_code == 200
    game = player.get("/api/v2/games?view=player").get_json()["items"][0]
    token = connect((admin, player, card, game, path, run, None))
    client = app.test_client()
    menu = call(client, token, {"op": "observe"})
    assert menu["scene"]["physical_wait"] == 6
    assert menu["speech_actions"] and menu["actions"] == menu["speech_actions"]
    line = normal_speech(menu, "Still with you.")
    assert "error" in rpc(client, token, {**line, "action": "Try to take one step east"}).get_json()
    assert call(client, token, line) == call(client, token, line)
    advance_peer_clock(monkeypatch)
    assert call(client, token, {"op": "observe"})["scene"]["physical_wait"] == 6
    assert player.get(path + "/control?run_id=" + run).get_json()["control"]["step"] == 1


def test_disabled_and_pinned_origin(tmp_path, monkeypatch):
    monkeypatch.delenv("TTDM_A2A_PUBLIC_URL", raising=False)
    app = _app(monkeypatch, tmp_path)
    assert app.test_client().get(CARD).status_code == 404
    for url in (
        "http://other.example",
        "https://name:password@host",
        "https://host/path",
        "https://host?token=test",
    ):
        monkeypatch.setenv("TTDM_A2A_PUBLIC_URL", url)
        with pytest.raises(ValueError):
            public_origin()


def test_peer_control_and_retry(tmp_path, monkeypatch):
    monkeypatch.setenv("TTDM_A2A_PUBLIC_URL", ORIGIN)
    app = _app(monkeypatch, tmp_path)
    peer = app.test_client()
    card = peer.get(CARD, headers={"Host": "other.example"}).get_json()
    assert card["supportedInterfaces"][0]["url"] == ORIGIN + "/a2a"
    assert card["securitySchemes"] == {"bearer": {"httpAuthSecurityScheme": {"scheme": "Bearer"}}}
    assert card["securityRequirements"] == [{"schemes": {"bearer": {"list": []}}}]
    assert "security" not in card
    admin, player, character, path, run, target, base = setup_scene(app)
    game = player.get("/api/v2/games?view=player").get_json()["items"][0]
    seat = admin, player, character, game, path, run, None
    prompt(admin, base, target, "nearby")
    assert (
        admin.post(
            f"/api/v2/dm/games/{game['game_id']}/sessions",
            json={"title": "Evening", "dm_notes": "DM_PRIVATE_TWIST"},
        ).status_code
        == 201
    )
    token = connect(seat)
    assert app.extensions["character_runner"].run_once() == 0
    observe = {"op": "observe"}
    for invalid in ("", "fake", token[:-1] + "!", uuid.uuid4().hex + token[32:]):
        assert rpc(peer, invalid, observe).status_code == 401
    first = call(peer, token, observe)
    assert "Raised by sailors" in str(first)
    sheet = first["scene"]["sheet"]
    assert sheet["rules"] == "tabletop-action-rules-1.2.0"
    assert sheet["hp"] == character["current_hit_points"]
    assert sheet["ability_scores"] == character["ability_scores"]
    live = player.get(
        f"/api/v2/player/characters/{character['character_id']}/live-state"
    ).get_json()["body"]
    for key in ("world_id", "branch_id", "entity_id", "projection_version"):
        assert key not in sheet
        live.pop(key)
    assert sheet == {"rules": "tabletop-action-rules-1.2.0", "level": character["level"], **live}
    assert sheet["initiative_bonus"] == sheet["ability_modifiers"]["dexterity"]
    assert [rule["spell_id"] for rule in sheet["spell_rules"]] == sheet["known_spells"]
    assert "entity_id" not in sheet and "projection_version" not in sheet
    for secret in ["SELF_PRIVATE_MAP", "DM_PRIVATE_TWIST", "secret_state", "a2a_key_hash"]:
        assert secret not in str(first)
    choice = {
        "op": "act",
        "turn": first["turn"],
        "action": first["speech_actions"][0],
        "text": "Meet me at the quay.",
    }
    for unsafe in (
        {"command": "grant"},
        {"turn": "1" * 64},
        {"action": "admin"},
        {"text": " "},
        {"entity_id": str(uuid.uuid4())},
    ):
        assert "error" in rpc(peer, token, {**choice, **unsafe}).get_json()
    assert call(peer, token, choice)["accepted"]
    assert call(peer, token, choice)["accepted"]
    assert player.get(path + "/control?run_id=" + run).get_json()["control"]["step"] == 1
    assert "error" in rpc(peer, token, {**choice, "text": "Different"}).get_json()
    takeover = player.post(
        path + "/control",
        json={"run_id": run, "mode": "HUMAN", "idempotency_key": "take", "expected_epoch": 1},
    )
    assert takeover.status_code == 200
    assert rpc(peer, token, observe).status_code == 401
    assert rpc(peer, token, choice).status_code == 401


def test_same_table_peers_have_separate_knowledge_and_turns(tmp_path, monkeypatch):
    monkeypatch.setenv("TTDM_A2A_PUBLIC_URL", ORIGIN)
    app = _app(monkeypatch, tmp_path)
    first = setup_bound_character(app)
    second = setup_bound_character(
        app,
        game=first[3],
        authored_identity={
            "backstory": "Apprenticed to the harbor pilot.",
            "initial_known_facts": ["A spare key lies under the jetty."],
        },
    )
    token_a, token_b = connect(first), connect(second)
    client = app.test_client()
    a = call(client, token_a, {"op": "observe"})
    b = call(client, token_b, {"op": "observe"})
    assert "ferry sails" in str(a) and "spare key" not in str(a)
    assert "spare key" in str(b) and "ferry sails" not in str(b)
    action = next(item for item in b["actions"] if "one step" in item)
    assert (
        "error"
        in rpc(client, token_b, {"op": "act", "turn": a["turn"], "action": action}).get_json()
    )
    # Leave A disconnected. B can continue without spending A's budget.
    assert call(client, token_b, {"op": "act", "turn": b["turn"], "action": action})["accepted"]
    for seat, steps in ((first, 0), (second, 1)):
        control = seat[1].get(seat[4] + "/control?run_id=" + seat[5]).get_json()["control"]
        assert control["step"] == steps
    resumed = call(client, token_a, {"op": "observe"})
    assert "ferry sails" in str(resumed) and "spare key" not in str(resumed)


def test_revoked_world_cannot_observe(tmp_path, monkeypatch):
    monkeypatch.setenv("TTDM_A2A_PUBLIC_URL", ORIGIN)
    app = _app(monkeypatch, tmp_path)
    seat = setup_bound_character(app)
    admin, _, card, _, _, _, user = seat
    token = connect(seat)
    assert (
        admin.put(
            f"/api/v2/admin/users/{user}/worlds/{card['world_id']}/roles", json={"roles": []}
        ).status_code
        == 200
    )
    assert rpc(app.test_client(), token, {"op": "observe"}).status_code == 401
