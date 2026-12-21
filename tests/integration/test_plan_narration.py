"""The authenticated narration feed follows committed steps, even during a cooldown."""

import json
from uuid import UUID, uuid4

import pytest

from domains.tabletop.campaign.operator.principal import principal_id
from tests.integration.test_operator_acceptance import ready_to_poll
from tests.integration.test_operator_tasks import submit_task, task_body, task_path, world_grant
from tests.integration.test_relationship_snapshot_repairs import fresh_client
from tests.integration.test_world_time import prepare
from tests.unit.kernel.test_action_time_api import advance_clock

pytestmark = pytest.mark.integration


def test_narration_does_not_anticipate_operator_steps(
    isolated_integration_stack, monkeypatch, tmp_path
):
    app, (admin, _, _, _, _, _, scope) = prepare(isolated_integration_stack, monkeypatch, tmp_path)
    world_grant(admin, scope)
    route = f"/api/v2/worlds/{scope['world_id']}/branches/{scope['branch_id']}/narration"
    scout = str(uuid4())
    owner = principal_id(UUID(scope["world_id"]))
    move = {"tool": "tabletop.spatial.move", "body_id": scout, "parameters": {"dx": 1, "dy": 0}}
    spawn = {
        "tool": "tabletop.entity.spawn",
        "parameters": {
            "entity_id": scout,
            "entity_type": "NPC",
            "name": "Scout",
            "controller_actor_id": str(owner),
            "public_state": {"speed": 30},
        },
    }

    def feed(client):
        response = client.post(
            route, json={"run_id": scope["run_id"], "audience": "OPERATOR", "limit": 32}
        )
        assert response.status_code == 200
        return {row["source_event_id"]: row["text"] for row in response.get_json()["entries"]}

    baseline = feed(admin)
    request = task_body(scope, "walk-two-tiles", [spawn, move, move])
    task = submit_task(admin, scope, request)
    path = f"{task_path(scope)}/{task['task_id']}"
    samples = {}

    def capture(stage, client, receipts, moves):
        row = client.get(path).get_json()
        assert len(row["progress"]["receipts"]) == receipts
        assert row["status"] == ("COMPLETED" if receipts == 3 else "QUEUED")
        actual = {k: v for k, v in feed(client).items() if k not in baseline}
        assert len(actual) == moves
        assert all(text.startswith("Someone moves to (") for text in actual.values())
        samples[stage] = dict(status=row["status"], committed_steps=receipts, narration=actual)
        return actual

    capture("planned", admin, 0, 0)
    runner = app.extensions["operator_task_runner"]
    for _ in range(2):
        assert runner.run_once() == 1
    first = capture("first_move", admin, 2, 1)
    assert runner.run_once() == 1
    assert capture("cooldown", admin, 2, 1) == first
    advance_clock(admin, scope, 1)
    restarted, manager = fresh_client(tmp_path)
    assert capture("reloaded", manager, 2, 1) == first
    ready_to_poll(isolated_integration_stack, path)
    assert restarted.extensions["operator_task_runner"].run_once() == 1
    final = capture("completed", manager, 3, 2)
    assert first.items() <= final.items() and len(set(final.values())) == 2
    verified = manager.get(f"/api/v2/branches/{scope['branch_id']}/replay").get_json()["verified"]
    assert verified
    print(
        "TTDM_RESULT "
        + json.dumps(
            dict(
                plan=["spawn", "move east", "move east"],
                stages=samples,
                replay_verified=verified,
            )
        )
    )
