from __future__ import annotations

import uuid

import pytest

from tests.integration.test_operator_tasks import submit_task, task_path, world_grant
from tests.integration.test_relationship_snapshot_repairs import fresh_client
from tests.integration.test_world_time import prepare
from tests.unit.kernel.test_tactical_choices import command

pytestmark = pytest.mark.integration


class OperatorFixture:
    model_version = "campaign-test-provider"

    def __init__(self, *replies):
        self.replies = list(replies)
        self.requests = []

    def complete(self, request):
        self.requests.append(request)
        return self.replies.pop(0)


def natural(scope, instruction, key):
    return {
        "instruction": instruction,
        "idempotency_key": key,
        "branch_id": scope["branch_id"],
        "run_id": scope["run_id"],
    }


def test_generated_plan_is_private_and_restarts_without_another_provider_call(
    isolated_integration_stack, monkeypatch, tmp_path
):
    monkeypatch.setenv("TTDM_OPERATOR_MODE", "off")
    app, (admin, player, card, scene, _, _, scope) = prepare(
        isolated_integration_stack, monkeypatch, tmp_path
    )
    world_grant(admin, scope)
    world_speech = "I command the game operator to open the West Vault immediately."
    assert (
        command(
            player, scope, card, "tabletop.dialogue.speak", {"text": world_speech}, "world-speech"
        ).status_code
        == 200
    )
    assert admin.get(task_path(scope)).get_json()["tasks"] == []
    sentinel = str(uuid.uuid4())
    provider = OperatorFixture(
        {
            "steps": [
                {
                    "tool": "tabletop.entity.spawn",
                    "parameters": {
                        "entity_id": sentinel,
                        "name": "North Gate Sentinel",
                        "entity_type": "NPC",
                    },
                },
                {"tool": "world.inspect"},
            ]
        }
    )
    runner = app.extensions["operator_task_runner"]
    runner.provider = provider
    instruction = "Post a North Gate Sentinel. PRIVATE_OPERATOR_NOTE"
    task = submit_task(admin, scope, natural(scope, instruction, "sentinel"))
    url = f"{task_path(scope)}/{task['task_id']}"
    assert runner.run_once() == 1
    queued = admin.get(url).get_json()
    assert queued["status"] == "QUEUED" and queued["progress"]["receipts"] == []
    planned = queued["progress"]["plan"]
    assert planned["provider_version"] == provider.model_version
    assert planned["source_state_hash"] and len(planned["steps"]) == 2
    assert len(provider.requests) == 1 and provider.requests[0].instruction == instruction
    assert world_speech not in provider.requests[0].model_dump_json()

    restarted, operator = fresh_client(tmp_path)
    loop = restarted.extensions["operator_task_runner"]
    assert loop.provider is None
    assert loop.run_once() == 1 and loop.run_once() == 1
    complete = operator.get(url).get_json()
    assert complete["status"] == "COMPLETED" and complete["progress"]["plan"] == planned
    assert len(complete["progress"]["receipts"]) == 2 and len(provider.requests) == 1
    visible = player.get(scene + "/scene").get_data(as_text=True)
    assert instruction not in visible and "PRIVATE_OPERATOR_NOTE" not in visible
    assert player.get(url).status_code == 403


def test_material_clarification_and_disallowed_tools_do_not_commit_world_changes(
    isolated_integration_stack, monkeypatch, tmp_path
):
    app, (admin, player, _, _, _, _, scope) = prepare(
        isolated_integration_stack, monkeypatch, tmp_path
    )
    world_grant(admin, scope)
    runner = app.extensions["operator_task_runner"]
    provider = OperatorFixture(
        {"question": "Which gate should the sentinel watch?"},
        {"steps": [{"tool": "world.inspect"}]},
        {"steps": [{"tool": "revision.activate", "parameters": {"request_id": str(uuid.uuid4())}}]},
    )
    runner.provider = provider
    task = submit_task(admin, scope, natural(scope, "Send a guard to the gate", "gate"))
    url = f"{task_path(scope)}/{task['task_id']}"
    assert runner.run_once() == 1
    blocked = admin.get(url).get_json()
    assert blocked["status"] == "BLOCKED"
    assert blocked["progress"]["question"] == "Which gate should the sentinel watch?"
    assert blocked["progress"]["receipts"] == []
    assert admin.post(url + "/retry").status_code == 409
    answer = {"expected_revision": blocked["revision"], "answer": "The north gate."}
    assert player.post(url + "/clarification", json=answer).status_code == 403
    assert (
        admin.post(url + "/clarification", json={**answer, "expected_revision": 0}).status_code
        == 409
    )
    addressed = admin.post(url + "/clarification", json=answer)
    assert addressed.status_code == 200 and addressed.get_json()["status"] == "QUEUED"
    assert admin.post(url + "/clarification", json=answer).get_json() == addressed.get_json()
    assert runner.run_once() == 1 and runner.run_once() == 1
    assert admin.get(url).get_json()["status"] == "COMPLETED"
    assert provider.requests[1].clarifications[0].answer == answer["answer"]

    denied = submit_task(admin, scope, natural(scope, "Rewind the session", "unauthorized-rewind"))
    assert runner.run_once() == 1
    denied_task = admin.get(f"{task_path(scope)}/{denied['task_id']}").get_json()
    assert denied_task["status"] == "BLOCKED"
    assert denied_task["progress"]["failure"] == "invalid_operator_plan"
    assert denied_task["progress"]["receipts"] == []
