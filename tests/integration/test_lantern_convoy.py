"""An authenticated player can join an escort and recover a changed view after restart."""

import time
from uuid import uuid4

import pytest

from cognition.projector import WorldEventProjector
from kernel.api.app import create_app
from tests.integration.test_controller_runner import setup
from tests.unit.kernel.test_agent_play import ORIGIN, call, connect

pytestmark = pytest.mark.integration


def test_private_escort_after_restart(isolated_integration_stack, monkeypatch, tmp_path):
    monkeypatch.setenv("TTDM_A2A_PUBLIC_URL", ORIGIN)
    app, seat = setup(isolated_integration_stack, monkeypatch, tmp_path)
    admin, player, card, _, path, run, _ = seat
    scope = dict(world_id=card["world_id"], branch_id=path.split("/")[6], run_id=run)
    ids = {}
    for key, x in (
        ("traveller", 0),
        ("challenger", 3),
        ("start", 0),
        ("checkpoint", 3),
        ("destination", 5),
    ):
        ids[key] = str(uuid4())
        params = dict(
            entity_id=ids[key],
            name=key,
            entity_type="NPC" if key in ("traveller", "challenger") else "LANDMARK",
            public_state=dict(x=x, y=0, hp=8, max_hp=8, gold=0),
        )
        response = admin.post(
            "/api/v2/commands",
            json=dict(
                **scope,
                command_type="tabletop.entity.spawn",
                idempotency_key="npc:" + key,
                parameters=params,
            ),
        )
        assert response.get_json()["result"]["accepted"]
    offer = dict(
        **scope,
        command_type="tabletop.convoy.open",
        idempotency_key="escort",
        parameters=dict(**ids, company=[card["entity_id"]]),
    )
    assert player.post("/api/v2/commands", json=offer).status_code == 403
    assert admin.post("/api/v2/commands", json=offer).get_json()["result"]["accepted"]
    token = connect(seat, 8)
    projector = WorldEventProjector(isolated_integration_stack.database_url)
    projector.run_once(limit=1000)
    client = app.test_client()
    before = call(client, token, {"op": "observe"})
    assert all(k not in str(before["scene"]["escort"]) for k in ids.values())
    join = next(a for a in before["actions"] if a.startswith("Escort · Join"))
    stale = dict(op="act", turn="0" * 64, action=join, refresh_on_change=True)
    refreshed = call(client, token, stale)
    assert not refreshed["accepted"] and refreshed["refreshed"] == before
    action = dict(stale, turn=before["turn"])
    receipt = call(client, token, action)
    assert receipt["accepted"]
    time.sleep(1.1)
    client = create_app(artifact_root=tmp_path).test_client()
    assert call(client, token, {**action, "refresh_on_change": False}) == receipt
    projector.run_once(limit=1000)
    after = call(client, token, {"op": "observe"})
    assert after["scene"]["escort"]["own"] == ["join"]
    assert "mustering" not in after["scene"]["escort"]
    assert "scouted" not in after["scene"]["escort"]
    assert join not in after["actions"]
