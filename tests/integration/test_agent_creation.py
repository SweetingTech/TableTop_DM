import json
import secrets
import uuid

import pytest

from cognition.openai_compatible import OpenAICompatibleChat
from cognition.projector import WorldEventProjector
from cognition.provider_settings import ProfileInput, ProviderStore
from kernel.api.app import create_app
from tests.integration.test_campaign_checkpoint_retention import manual_capture
from tests.integration.test_campaign_revision_resume import activate_from
from tests.integration.test_controller_runner import setup
from tests.unit.kernel.test_agent_creation import CHOICE, advance_enrolled_clock, body, host_table
from tests.unit.kernel.test_agent_play import ORIGIN, call, rpc

pytestmark = pytest.mark.integration


def test_profile_changes_reach_both_runners_and_survive_restart(
    isolated_integration_stack, monkeypatch, tmp_path
):
    monkeypatch.setenv("DATABASE_URL", isolated_integration_stack.database_url)
    monkeypatch.setenv("TTDM_OPERATOR_TOKEN", secrets.token_urlsafe(32))
    monkeypatch.setenv("TTDM_OPERATOR_MODE", "off")
    directory = tmp_path / "private"
    monkeypatch.setenv("TTDM_PROVIDER_DIR", str(directory))
    web = create_app(artifact_root=tmp_path / "artifacts")
    worker = create_app(artifact_root=tmp_path / "artifacts")
    runner = worker.extensions["operator_task_runner"]
    assert runner.current_provider() is None
    store = ProviderStore(directory)
    row = store.save(
        ProfileInput(
            kind="OLLAMA",
            name="Story",
            model="test-author",
            roles=["operator", "dialogue", "deliberation", "creation"],
        )
    )
    assert runner.current_provider().model_version == "test-author"
    assert runner.current_provider().runtime_kind == "LOCAL_LLM"
    for app in (web, worker, create_app(artifact_root=tmp_path / "artifacts")):
        voice, planner = app.extensions["character_decisions"].provider_reader()
        assert voice.model_version == planner.model_version == "test-author"
        assert (
            app.extensions["operator_task_runner"].current_provider().model_version == "test-author"
        )
    store.delete(row.id)
    assert runner.current_provider() is None
    assert worker.extensions["character_decisions"].provider_reader() == (None, None)


@pytest.mark.parametrize("cadence", ["standard", "responsive"])
def test_create_across_restarts_and_retain_rolls(
    isolated_integration_stack, monkeypatch, tmp_path, cadence
):
    dsn = isolated_integration_stack.database_url
    monkeypatch.setenv("TTDM_A2A_PUBLIC_URL", ORIGIN)
    monkeypatch.setenv("DATABASE_URL", dsn)
    token = secrets.token_urlsafe(32)
    monkeypatch.setenv("TTDM_OPERATOR_TOKEN", token)

    def restart():
        app = create_app(artifact_root=tmp_path)
        app.testing = True
        return app

    app = restart()
    admin = app.test_client()
    admin.environ_base["HTTP_X_TTDM_OPERATOR_TOKEN"] = token
    world = admin.post("/api/v2/worlds", json={"name": "Wharf " + uuid.uuid4().hex}).get_json()[
        "world_id"
    ]
    _, dm, host, path = host_table(app, world)
    reservation = body()
    if cadence == "responsive":
        reservation["cadence"] = cadence
    endpoint = path + "/ai-players"
    first = dm.post(endpoint, json=reservation)
    assert first.status_code == 201
    bearer = first.get_json()["token"]
    roll = call(app.test_client(), bearer, {"op": "roll"})
    peer = restart().test_client()
    assert call(peer, bearer, {"op": "roll"}) == roll
    create = {"op": "create", "character": CHOICE}
    sheet = call(peer, bearer, create)
    assert sheet["character"]["rolls"] == roll["rolls"]
    assert dm.post(endpoint, json=reservation).get_json()["seat"]["status"] == "READY"
    assert (
        dm.post(
            endpoint,
            json=dict(reservation, cadence="responsive" if cadence == "standard" else "standard"),
        ).status_code
        == 400
    )
    WorldEventProjector(dsn).run_once(limit=1000)
    resumed = restart()
    assert resumed.extensions["character_runner"].run_once() == 0
    client = resumed.test_client()
    assert call(client, bearer, create) == sheet
    menu = call(client, bearer, {"op": "observe"})
    act = {
        "op": "act",
        "turn": menu["turn"],
        "action": next(a for a in menu["actions"] if "one step" in a),
    }
    receipt = call(client, bearer, act)
    assert receipt["accepted"]
    assert call(restart().test_client(), bearer, act) == receipt
    assert len(dm.get(endpoint).get_json()["items"]) == 1
    assert dm.delete(path + "/members/" + first.get_json()["seat"]["user_id"]).status_code == 204
    assert rpc(client, bearer, create).status_code == 401


def test_enrolled_peer_continues_after_restart_without_replaying_actions(
    isolated_integration_stack, monkeypatch, tmp_path
):
    monkeypatch.setenv("TTDM_A2A_PUBLIC_URL", ORIGIN)
    monkeypatch.setattr("kernel.api.agent_players.AGENT_STEP_WINDOW", 1)
    stack = isolated_integration_stack
    app, (_, _, card, _, _, _, _) = setup(stack, monkeypatch, tmp_path)
    _, dm, _, path = host_table(app, card["world_id"])
    seat = dm.post(path + "/ai-players", json=body()).get_json()
    user, token = seat["seat"]["user_id"], seat["token"]
    endpoint = f"{path}/ai-players/{user}/continue"
    peer = app.test_client()
    call(peer, token, {"op": "create", "character": CHOICE})
    projector = WorldEventProjector(stack.database_url)
    projector.run_once(limit=1000)
    observe = {"op": "observe"}
    first = call(peer, token, observe)
    moves = [a for a in first["actions"] if "one step" in a]
    action = {"op": "act", "turn": first["turn"], "action": moves[0]}
    receipt = call(peer, token, action)
    assert receipt["accepted"]
    advance_enrolled_clock(monkeypatch)
    request = {"expected_epoch": 1}
    assert dm.post(endpoint, json=request).get_json() == {"epoch": 2}
    projector.run_once(limit=1000)
    restarted = create_app(artifact_root=tmp_path)
    peer = restarted.test_client()
    assert call(peer, token, action) == receipt
    assert "error" in rpc(peer, token, {**action, "action": moves[1]}).get_json()
    second = call(peer, token, observe)
    assert second["turn"] != first["turn"]
    following = {**action, "turn": second["turn"], "action": moves[1]}
    assert call(peer, token, following)["accepted"]
    # A late duplicate of the first continuation must leave the spent second window intact.
    assert dm.post(endpoint, json=request).get_json() == {"epoch": 2}
    assert "error" in rpc(peer, token, observe).get_json()
    final = create_app(artifact_root=tmp_path).extensions["simulation"]
    (state,) = (s for s in final.controller_states.values() if s.a2a_key_hash)
    assert (state.epoch, state.step, state.last_error) == (2, 1, "step_limit")
    assert dm.delete(f"{path}/members/{user}").status_code == 204
    assert dm.post(endpoint, json={"expected_epoch": 2}).status_code == 403
    assert rpc(peer, token, observe).status_code == 401


def test_removed_local_player_cannot_resume_after_rewind(
    isolated_integration_stack, monkeypatch, tmp_path
):
    monkeypatch.setenv("TTDM_AI_PLAYER_BASE_URL", "http://localhost:11434/v1")
    monkeypatch.setenv("TTDM_AI_PLAYER_MODEL", "local-test")
    monkeypatch.setattr(OpenAICompatibleChat, "_chat", lambda *_: (json.dumps(CHOICE), None))
    app, (admin, _, card, _, path, run, _) = setup(
        isolated_integration_stack, monkeypatch, tmp_path
    )
    _, dm, _, game = host_table(app, card["world_id"])
    added = dm.post(game + "/ai-players", json=body("AI", "LOCAL"))
    assert added.status_code == 201
    seat = added.get_json()["seat"]
    assert seat["status"] == "READY"
    base = {"world_id": card["world_id"], "branch_id": path.split("/")[6], "run_id": run}
    WorldEventProjector(isolated_integration_stack.database_url).run_once(limit=1000)
    checkpoint = manual_capture(admin, base)
    assert dm.delete(game + "/members/" + seat["user_id"]).status_code == 204
    resume, _ = activate_from(admin, base, checkpoint)
    result = admin.post(resume, json={"request_id": str(uuid.uuid4()), "expected_epoch": 1})
    assert result.status_code == 200
    assert result.get_json()["autonomous_controllers"] == 0
    assert result.get_json()["paused_controllers"] >= 1
    assert create_app(artifact_root=tmp_path).extensions["character_runner"].run_once() == 0
