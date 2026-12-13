import uuid

import pytest

from cognition.projector import WorldEventProjector
from kernel.api.app import create_app
from tests.integration.test_campaign_checkpoint_retention import manual_capture
from tests.integration.test_campaign_revision_resume import activate_from
from tests.integration.test_controller_runner import setup
from tests.unit.kernel.test_agent_play import ORIGIN, call, connect, rpc

pytestmark = pytest.mark.integration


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
