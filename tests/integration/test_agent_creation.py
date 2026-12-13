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
from tests.unit.kernel.test_agent_creation import CHOICE, body, host_table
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


def test_create_across_restarts_and_retain_rolls(isolated_integration_stack, monkeypatch, tmp_path):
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
