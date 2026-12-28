import threading
import time
import uuid

import pytest

from cognition.projector import WorldEventProjector
from kernel.api.app import create_app
from kernel.lantern.company import dispatch
from kernel.lantern.transport import Table
from kernel.postgres_control_plane import PostgresControlPlane
from tests.integration.test_campaign_checkpoint_retention import manual_capture
from tests.integration.test_campaign_revision_resume import activate_from
from tests.integration.test_controller_runner import setup
from tests.unit.kernel.test_agent_play import (
    ORIGIN,
    add_landmark,
    advance_peer_clock,
    call,
    connect,
    normal_speech,
    rpc,
    travel_choice,
)
from tests.unit.kernel.test_character_binding_api import setup_bound_character

pytestmark = pytest.mark.integration


def test_shipment_keeps_private_witness_knowledge_across_restart(
    isolated_integration_stack, monkeypatch, tmp_path
):
    monkeypatch.setenv("TTDM_A2A_PUBLIC_URL", ORIGIN)
    app, seat = setup(isolated_integration_stack, monkeypatch, tmp_path)
    admin, player, card, _, path, run, _ = seat
    scope = dict(world_id=card["world_id"], branch_id=path.split("/")[6], run_id=run)
    mira, rusk, site = (str(uuid.uuid4()) for _ in range(3))
    for key, name, x in [(mira, "Mira", -1), (rusk, "Rusk", 1), (site, "Culvert", 4)]:
        response = admin.post(
            "/api/v2/commands",
            json=dict(
                **scope,
                command_type="tabletop.entity.spawn",
                idempotency_key="npc:" + key,
                parameters=dict(
                    entity_id=key,
                    name=name,
                    entity_type="LANDMARK" if key == site else "NPC",
                    public_state=dict(x=x, y=0, hp=8, max_hp=8, gold=1),
                ),
            ),
        )
        assert response.status_code == 200 and response.get_json()["result"]["accepted"]
    job = dict(
        **scope,
        command_type="tabletop.shipment.open",
        idempotency_key="post:oil",
        parameters=dict(mira=mira, rusk=rusk, culvert=site, company=[card["entity_id"]]),
    )
    assert player.post("/api/v2/commands", json=job).status_code == 403
    assert admin.post("/api/v2/commands", json=job).get_json()["result"]["accepted"]
    token = connect(seat, 8)
    projector = WorldEventProjector(isolated_integration_stack.database_url)
    projector.run_once(limit=1000)
    client = app.test_client()
    before = call(client, token, {"op": "observe"})
    assert "witness" not in before["scene"]["shipment"]
    assert all(key not in str(before["scene"]["shipment"]) for key in (mira, rusk, site))
    ask = next(a for a in before["actions"] if a.startswith("Shipment · Ask"))
    turn = dict(op="act", turn=before["turn"], action=ask)
    receipt = call(client, token, turn)
    assert receipt["accepted"]
    time.sleep(1.1)
    client = create_app(artifact_root=tmp_path).test_client()
    assert call(client, token, turn) == receipt
    projector.run_once(limit=1000)
    after = call(client, token, {"op": "observe"})
    assert "East Culvert" in after["scene"]["shipment"]["witness"]
    assert "discovery" not in after["scene"]["shipment"] and ask not in after["actions"]
    # The private fast path must preserve the exact turn, including observations,
    # history and the available actions, without importing other bodies' grants.
    original = PostgresControlPlane.peer_snapshot
    checked = []

    def compare(db, source, *, auth_only=False, scope=None):
        full = original(db, source, auth_only=auth_only)
        if scope is not None:
            seat_view = original(db, source, scope=scope)
            auth = original(db, source, auth_only=True)
            assert not auth.entities and not list(auth.states.all())
            assert not auth.controller_states and not auth.world_authorities
            assert auth.actors == full.actors and auth.runs == full.runs
            assert auth.worlds == full.worlds
            assert {state.branch_id for state in seat_view.states.all()} == {scope.branch_id}
            assert seat_view.entities == {
                key: body for key, body in full.entities.items() if key[0] == scope.branch_id
            }
            expected = {
                key: grant
                for key, grant in full.perceptions.items()
                if grant.world_id == scope.world_id
                and grant.branch_id == scope.branch_id
                and grant.observer_entity_id == scope.entity_id
            }
            assert expected and expected == seat_view.perceptions
            assert set(seat_view.events) == {key[0] for key in expected}
            history = [
                entry
                for entry in full.command_history[scope.branch_id]
                if entry.proposal.run_id == scope.run_id
                and entry.proposal.embodied_entity_id == scope.entity_id
            ]
            assert history and seat_view.command_history == {scope.branch_id: history}
            checked.append(scope)
        return full

    monkeypatch.setattr(PostgresControlPlane, "peer_snapshot", compare)
    assert call(client, token, {"op": "observe"}) == after
    assert len(checked) == 1


def test_peer_quest_tracks_contact_progress_and_reward_across_restart(
    isolated_integration_stack, monkeypatch, tmp_path
):
    monkeypatch.setenv("TTDM_A2A_PUBLIC_URL", ORIGIN)
    stack = isolated_integration_stack
    app, first = setup(stack, monkeypatch, tmp_path)
    admin, _, card, _, path, run, _ = first
    giver = str(uuid.uuid4())

    def command(kind, parameters):
        response = admin.post(
            "/api/v2/commands",
            json=dict(
                world_id=card["world_id"],
                branch_id=path.split("/")[6],
                run_id=run,
                command_type="tabletop." + kind,
                parameters=parameters,
                idempotency_key="test:" + kind,
            ),
        )
        assert response.status_code == 200, response.get_json()
        assert response.get_json()["result"]["accepted"]

    command(
        "entity.spawn",
        dict(
            entity_id=giver,
            name="Clerk",
            entity_type="NPC",
            public_state=dict(x=-1, y=0, hp=8, max_hp=8, gold=1),
        ),
    )
    command(
        "quest.configure",
        dict(
            giver_id=giver,
            title="Scout the bay",
            description="Look east",
            objectives=[dict(kind="MOVE", description="Walk east", x=1, y=0)],
            reward_gold=1,
        ),
    )
    token = connect(first, 8)
    projector = WorldEventProjector(stack.database_url)
    client = app.test_client()

    def observe():
        projector.run_once(limit=1000)
        return call(client, token, {"op": "observe"})

    def take(menu, prefix):
        action = next(a for a in menu["actions"] if a.startswith(prefix))
        op = dict(op="act", turn=menu["turn"], action=action)
        receipt = call(client, token, op)
        assert receipt["accepted"]
        time.sleep(1.05)
        return op, receipt

    menu = observe()
    assert giver not in str(menu)
    take(menu, "Accept quest ")
    assigned = observe()
    assert not any(a.startswith(("Claim quest ", "Accept quest ")) for a in assigned["actions"])
    take(assigned, "Try to take one step east")
    away = observe()
    assert not any(a.startswith("Claim quest ") for a in away["actions"])
    take(away, "Try to take one step west")
    op, receipt = take(observe(), "Claim quest ")
    client = create_app(artifact_root=tmp_path).test_client()
    assert call(client, token, op) == receipt
    final = observe()
    assert not any(a.startswith("Claim quest ") for a in final["actions"])
    own = next(r for r in final["scene"]["surroundings"] if r["reference"] == "self")
    assert own["quests"][0]["status"] == "CLAIMED"


def test_independent_journeys_resume_after_restart(
    isolated_integration_stack, monkeypatch, tmp_path
):
    monkeypatch.setenv("TTDM_A2A_PUBLIC_URL", ORIGIN)
    stack = isolated_integration_stack
    app, first = setup(stack, monkeypatch, tmp_path)
    _, _, card, game, path, run, _ = first
    scope = {
        "world_id": card["world_id"],
        "canonical_branch_id": path.split("/")[6],
        "current_run_id": run,
    }
    second = setup_bound_character(app, scope=scope, game=game)
    add_landmark(first, "Wharf", 2)
    add_landmark(first, "Market", -2)
    seats = [(connect(first, 6), "Wharf"), (connect(second, 6), "Market")]
    projector = WorldEventProjector(stack.database_url)
    client = app.test_client()
    for index in range(3):
        if index:
            time.sleep(1.05)  # Both real controller intervals must elapse before another action.
        for token, name in seats:
            projector.run_once(limit=1000)
            menu = call(client, token, {"op": "observe"})
            routes = menu["scene"]["destinations"]
            assert {r["name"] for r in routes if r["continuing"]} == (
                {name} if index == 1 else set()
            )
            if index == 2:
                assert {r["name"] for r in routes if r["here"]} == {name}
                continue
            if index == 1:
                line = normal_speech(menu, f"I am on the way to the {name}.")
                assert "destination" not in line
                said = call(client, token, line)
                client = create_app(artifact_root=tmp_path).test_client()
                assert call(client, token, line) == said
                projector.run_once(limit=1000)
                time.sleep(1.05)
                menu = call(client, token, {"op": "observe"})
                assert {r["name"] for r in menu["scene"]["destinations"] if r["continuing"]} == {
                    name
                }
            step = travel_choice(menu, name)
            receipt = call(client, token, step)
            client = create_app(artifact_root=tmp_path).test_client()
            assert call(client, token, step) == receipt


def test_peer_conversation_survives_restart_and_retry(
    isolated_integration_stack, monkeypatch, tmp_path
):
    monkeypatch.setenv("TTDM_A2A_PUBLIC_URL", ORIGIN)
    stack = isolated_integration_stack
    app, first = setup(stack, monkeypatch, tmp_path)
    _, _, card, game, path, run, _ = first
    scope = {
        "world_id": card["world_id"],
        "canonical_branch_id": path.split("/")[6],
        "current_run_id": run,
    }
    second = setup_bound_character(app, scope=scope, game=game)
    bystander = setup_bound_character(app, scope=scope, game=game)
    opener, listener, witness = connect(first), connect(second), connect(bystander)
    projector = WorldEventProjector(stack.database_url)
    projector.run_once(limit=1000)
    observe = {"op": "observe"}
    client = app.test_client()
    first_menu = call(client, opener, observe)
    before = call(client, listener, observe)
    assert first_menu["scene"]["heard_speech"] == []
    assert "speech_revision" not in before
    question = normal_speech(first_menu, "Have you seen Mira tonight?")
    receipt = call(client, opener, question)
    assert receipt["accepted"]

    # A new question arrived during a decision. The host must wait for the
    # listener's projection, see the changed conversation and drop the old line.
    transport = Table("unused")
    codes = []

    def request(method, path, body=None, *, bearer=""):
        assert method == "POST" and bearer == listener
        result = client.post(
            "/a2a", json=body, headers={"Authorization": "Bearer " + bearer, "A2A-Version": "1.0"}
        ).get_json()
        if "error" in result:
            codes.append(result["error"]["code"])
            projector.run_once(limit=1000)
        return result

    monkeypatch.setattr(transport, "call", request)
    name = second[2]["name"]
    host = dict(oil={}, seats={name: dict(key=listener)})
    assert not dispatch(
        host, transport, name, before, "say", "We should order supper.", False, threading.Event()
    )
    assert codes == [-32002] and host["oil"]["speech_stale"] == 1
    restarted = create_app(artifact_root=tmp_path).test_client()
    assert call(restarted, opener, question) == receipt
    other_menu = call(restarted, listener, observe)
    revision = other_menu["speech_revision"]
    assert len(revision) == 64 and "speech_revision" not in other_menu["scene"]
    assert call(client, listener, observe)["speech_revision"] == revision
    witness_revision = call(restarted, witness, observe)["speech_revision"]
    assert witness_revision != revision
    keys = other_menu["hearing_window"]
    assert keys and keys == call(client, listener, observe)["hearing_window"]
    assert "hearing_window" not in other_menu["scene"]
    assert (
        keys[0]["occurrence"]
        != call(restarted, witness, observe)["hearing_window"][0]["occurrence"]
    )
    heard = other_menu["scene"]["heard_speech"]
    assert [(row["speaker"], row["text"]) for row in heard] == [(card["name"], question["text"])]
    reply = normal_speech(other_menu, "She is over by the hearth.")
    assert call(restarted, listener, reply)["accepted"]
    projector.run_once(limit=1000)
    advance_peer_clock(monkeypatch)
    answered = call(restarted, opener, observe)["scene"]["heard_speech"]
    assert answered[-1]["text"] == reply["text"]
    assert answered[-1]["speaker"] == second[2]["name"]
    later = call(restarted, witness, observe)
    assert later["speech_revision"] != witness_revision
    overheard = later["scene"]["heard_speech"]
    assert [row["text"] for row in overheard] == [question["text"], reply["text"]]


def test_finish_closes_delegated_play_once_across_restart(
    isolated_integration_stack, monkeypatch, tmp_path
):
    monkeypatch.setenv("TTDM_A2A_PUBLIC_URL", ORIGIN)
    stack = isolated_integration_stack
    app, seat = setup(stack, monkeypatch, tmp_path)
    admin, player, _, game, *_ = seat
    token = connect(seat)
    root = f"/api/v2/dm/games/{game['game_id']}"
    assert admin.patch(root, json={"status": "LIVE"}).status_code == 200
    live = admin.post(root + "/sessions", json={"status": "LIVE", "title": "Return"}).get_json()
    finish = root + f"/sessions/{live['session_id']}/finish"
    notes = {"dm_notes": "Private assessment", "public_notes": "Back at the inn"}
    assert player.post(finish, json=notes).status_code == 403
    call(app.test_client(), token, {"op": "observe"})
    result = admin.post(finish, json=notes)
    assert result.status_code == 200
    done = result.get_json()
    assert done["ended_at"] and done["started_at"] and done["status"] == "COMPLETED"
    again = create_app(artifact_root=tmp_path).test_client()
    again.environ_base.update(admin.environ_base)
    assert "error" in rpc(again, token, {"op": "observe"}).get_json()
    public = player.get(f"/api/v2/games/{game['game_id']}/sessions").get_json()["items"][0]
    assert public["dm_notes"] is None and public["public_notes"] == notes["public_notes"]
    continuation = finish.removesuffix("finish") + "continue"
    assert player.post(continuation, json={}).status_code == 403
    successor = again.post(continuation, json={}).get_json()
    assert successor["status"] == "LIVE" and successor["session_id"] != done["session_id"]
    assert not successor["public_notes"] and not successor["dm_notes"]
    restarted = create_app(artifact_root=tmp_path).test_client()
    restarted.environ_base.update(admin.environ_base)
    assert restarted.post(continuation, json={}).get_json() == successor
    sessions = restarted.get(f"/api/v2/games/{game['game_id']}/sessions").get_json()["items"]
    assert len(sessions) == 2 and done in sessions and successor in sessions
    assert again.post(finish, json=notes).get_json() == done
    assert again.post(finish, json={"public_notes": "Rewrite"}).status_code >= 400
    call(app.test_client(), token, {"op": "observe"})
    second_finish = root + f"/sessions/{successor['session_id']}/finish"
    assert restarted.post(second_finish, json={}).status_code == 200
    assert restarted.post(continuation, json={}).status_code >= 400
    assert "error" in rpc(restarted, token, {"op": "observe"}).get_json()


def test_peer_restart_replay_and_limit(isolated_integration_stack, monkeypatch, tmp_path):
    monkeypatch.setenv("TTDM_A2A_PUBLIC_URL", ORIGIN)
    stack = isolated_integration_stack
    app, seat = setup(stack, monkeypatch, tmp_path)
    _, player, _, _, path, run, _ = seat
    token = connect(seat, limit=1)
    WorldEventProjector(stack.database_url).run_once(limit=1000)
    restarted = create_app(artifact_root=tmp_path)
    assert restarted.extensions["character_runner"].run_once() == 0
    peer = restarted.test_client()
    menu = call(peer, token, {"op": "observe"})
    action = next(a for a in menu["actions"] if "one step" in a)
    choice = {"op": "act", "turn": menu["turn"], "action": action}
    response = call(peer, token, choice)
    assert response["accepted"]
    again = create_app(artifact_root=tmp_path).test_client()
    assert call(again, token, choice) == response
    assert "error" in rpc(again, token, {**choice, "action": "different"}).get_json()
    control = player.get(path + "/control?run_id=" + run).get_json()["control"]
    assert control["step"] == 1 and control["mode"] == "PAUSED"


def test_rewind_leaves_agent_paused(isolated_integration_stack, monkeypatch, tmp_path):
    monkeypatch.setenv("TTDM_A2A_PUBLIC_URL", ORIGIN)
    stack = isolated_integration_stack
    app, seat = setup(stack, monkeypatch, tmp_path)
    admin, player, card, _, path, run, _ = seat
    token = connect(seat)
    base = {"world_id": card["world_id"], "branch_id": path.split("/")[6], "run_id": run}
    WorldEventProjector(stack.database_url).run_once(limit=1000)
    resume, new = activate_from(admin, base, manual_capture(admin, base))
    result = admin.post(resume, json={"request_id": str(uuid.uuid4()), "expected_epoch": 1})
    assert result.status_code == 200
    assert result.get_json()["paused_controllers"] == 1
    assert result.get_json()["autonomous_controllers"] == 0
    new_path = path.replace(base["branch_id"], new["branch_id"])
    restored = player.get(new_path + "/control?run_id=" + new["run_id"]).get_json()["control"]
    assert restored["mode"] == "PAUSED" and "driver" not in restored
    assert "error" in rpc(app.test_client(), token, {"op": "observe"}).get_json()


def test_player_recalls_only_observed_work_after_restart(
    isolated_integration_stack, monkeypatch, tmp_path
):
    monkeypatch.setenv("TTDM_A2A_PUBLIC_URL", ORIGIN)
    app, first = setup(isolated_integration_stack, monkeypatch, tmp_path)
    admin, _, card, game, path, run, _ = first
    branch = path.split("/")[6]
    scope = dict(world_id=card["world_id"], canonical_branch_id=branch, current_run_id=run)
    second = setup_bound_character(app, scope=scope, game=game)

    def command(kind, **parameters):
        response = admin.post(
            "/api/v2/commands",
            json=dict(
                world_id=card["world_id"],
                branch_id=branch,
                run_id=run,
                command_type="tabletop." + kind,
                parameters=parameters,
                idempotency_key="work:" + str(uuid.uuid4()),
            ),
        )
        assert response.status_code == 200 and response.get_json()["result"]["accepted"]

    mira, rusk, site = (str(uuid.uuid4()) for _ in range(3))
    for key, name, x in [(mira, "Mira", -5), (rusk, "Rusk", 5), (site, "Culvert", 0)]:
        command(
            "entity.spawn",
            entity_id=key,
            name=name,
            entity_type="LANDMARK" if key == site else "NPC",
            public_state=dict(x=x, y=0, hp=8, max_hp=8, gold=1),
        )
    command(
        "shipment.open",
        mira=mira,
        rusk=rusk,
        culvert=site,
        company=[card["entity_id"], second[2]["entity_id"]],
    )
    worker, witness = connect(first, 8), connect(second, 8)
    projector = WorldEventProjector(isolated_integration_stack.database_url)
    client = app.test_client()

    def see(token):
        projector.run_once(limit=1000)
        return call(client, token, dict(op="observe"))

    for step in ("Search", "Negotiate", "Hold"):
        menu = see(worker)
        action = next(a for a in menu["actions"] if a.startswith("Shipment · " + step))
        assert call(client, worker, dict(op="act", turn=menu["turn"], action=action))["accepted"]
        time.sleep(1.1)
    job = see(witness)["scene"]["shipment"]
    assert "discovery" not in job
    observed = job["witnessed_work"]
    assert len(observed) == 2
    assert observed[-1] == {
        "worker": card["name"],
        "completed": "Braced the cart for a companion to refit the wheel.",
    }
    assert card["entity_id"] not in str(observed)
    client = create_app(artifact_root=tmp_path).test_client()
    assert see(witness)["scene"]["shipment"]["witnessed_work"] == observed
