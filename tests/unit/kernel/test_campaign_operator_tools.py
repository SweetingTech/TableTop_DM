from __future__ import annotations

import uuid
from concurrent.futures import ThreadPoolExecutor
from threading import Event

import pytest

from domains.tabletop.campaign.operator import tools as operator_tools
from domains.tabletop.campaign.operator.tools import COMMAND_TOOLS, SERVICE_TOOLS
from tests.unit.kernel.test_character_binding_api import _app, setup_bound_character
from tests.unit.tabletop.test_campaign_setup import starting_world

pytestmark = pytest.mark.unit


def operator_path(scope):
    return f"/api/v2/worlds/{scope['world_id']}/branches/{scope['branch_id']}/operator/tools"


def invoke(client, scope, tool, parameters, key, *, command=False, body=None, **overrides):
    return client.post(
        f"{operator_path(scope)}/{tool}",
        json={
            "parameters": parameters,
            "idempotency_key": key,
            **({"run_id": str(scope["run_id"])} if command else {}),
            **({"body_id": str(body)} if body is not None else {}),
            **overrides,
        },
    )


def accepted_tool(client, scope, tool, parameters, key, **kwargs):
    response = invoke(client, scope, tool, parameters, key, **kwargs)
    assert response.status_code == 200, response.get_json()
    assert response.get_json()["status"] == "DONE", response.get_json()
    return response.get_json()


def test_human_operator_tool_inventory_does_not_grant_player_or_cross_world_access(
    monkeypatch, tmp_path
):
    app = _app(monkeypatch, tmp_path)
    admin, human, card, _, _, _, user = setup_bound_character(app)
    scope = app.extensions["demo_ids"]
    root = operator_path(scope)
    audit = root.removesuffix("/tools") + "/audit"
    assert human.get(root).status_code == 403
    assert human.get(audit).status_code == 403
    assert human.get(f"{audit}/events/{uuid.uuid4()}").status_code == 403
    assert invoke(human, scope, "world.inspect", {}, "deny").status_code == 403
    granted = admin.put(
        f"/api/v2/admin/users/{user}/worlds/{scope['world_id']}/roles",
        json={"roles": ["DM", "PLAYER"]},
    )
    assert granted.status_code == 200, granted.get_json()
    listed = human.get(root)
    assert listed.status_code == 200 and listed.headers["Cache-Control"] == "no-store"
    history = human.get(audit)
    assert history.status_code == 200 and history.headers["Cache-Control"] == "no-store"
    assert history.get_json() == {"interventions": [], "decisions": []}
    assert human.get(f"{audit}/events/{uuid.uuid4()}").status_code == 404
    rows = {item["name"]: item for item in listed.get_json()["tools"]}
    assert set(rows) == set(COMMAND_TOOLS) | set(SERVICE_TOOLS)
    assert rows["tabletop.spatial.move"]["requires_body"]
    assert rows["tabletop.entity.spawn"]["parameters"]["additionalProperties"] is False
    assert rows["checkpoint.capture"]["available"] is False
    assert invoke(human, scope, "kernel.arbitrary", {}, "unknown").status_code == 404
    assert (
        invoke(
            human, scope, "world.inspect", {}, "spoof", actor_id=str(scope["actor_id"])
        ).status_code
        == 400
    )
    assert (
        invoke(
            human,
            scope,
            "tabletop.spatial.move",
            {"dx": 1, "dy": 0, "hp": 200},
            "hp",
            command=True,
            body=card["entity_id"],
        ).status_code
        == 400
    )

    foreign = admin.post("/api/v2/worlds", json={"name": "Foreign camp"}).get_json()
    assert (
        human.get(operator_path({**scope, "branch_id": foreign["canonical_branch_id"]})).status_code
        == 403
    )
    outside = {"world_id": foreign["world_id"], "branch_id": foreign["canonical_branch_id"]}
    assert human.get(operator_path(outside)).status_code == 403
    assert human.get(operator_path(outside).removesuffix("/tools") + "/audit").status_code == 403


def test_campaign_audit_joins_a_committed_decision_to_its_explanation(monkeypatch, tmp_path):
    app = _app(monkeypatch, tmp_path)
    admin, player, card, _, path, run, _ = setup_bound_character(app)
    scope = app.extensions["demo_ids"]
    audit = operator_path(scope).removesuffix("/tools") + "/audit"
    handoff = player.post(
        path + "/control",
        json={
            "run_id": run,
            "expected_epoch": 0,
            "mode": "AUTONOMOUS",
            "max_steps": 1,
            "idempotency_key": "audit-stand-in",
        },
    )
    assert handoff.status_code == 200, handoff.get_json()
    assert app.extensions["character_runner"].run_once() == 1
    history = admin.get(audit).get_json()
    (decision,) = history["decisions"]
    assert decision["entity_id"] == card["entity_id"]
    event_path = f"{audit}/events/{decision['event_id']}"
    response = admin.get(event_path)
    assert response.status_code == 200 and response.headers["Cache-Control"] == "no-store"
    explanation = response.get_json()
    assert explanation["available"] is True
    assert explanation["chosen_action"] and explanation["rationale"]
    assert "SELF_PRIVATE_MAP" not in str(explanation)
    assert set(explanation) == {
        "event_id",
        "available",
        "chosen_action",
        "rationale",
        "decision_tier",
        "fallback_reason",
    }
    assert player.get(event_path).status_code == 403


def test_tool_commands_return_authoritative_receipts_without_secrets(monkeypatch, tmp_path):
    app = _app(monkeypatch, tmp_path)
    admin, player, card, _, _, _, _ = setup_bound_character(app)
    scope = app.extensions["demo_ids"]
    created = accepted_tool(
        admin,
        scope,
        "tabletop.campaign.setup",
        {"definition": starting_world(card["entity_id"])},
        "setup",
        command=True,
    )
    assert (
        accepted_tool(
            admin,
            scope,
            "tabletop.campaign.setup",
            {"definition": starting_world(card["entity_id"])},
            "setup",
            command=True,
        )
        == created
    )
    chest = str(uuid.uuid4())
    spawn = accepted_tool(
        admin,
        scope,
        "tabletop.entity.spawn",
        {
            "entity_id": chest,
            "name": "Sealed chest",
            "entity_type": "PROP",
            "public_state": {"x": 3, "y": 2},
            "secret_state": {"contents": "PRIVATE_MAP"},
        },
        "spawn",
        command=True,
    )
    inspected = accepted_tool(admin, scope, "world.inspect", {}, "inspect")
    assert inspected["state_hash"] == spawn["state_hash"]
    inspection = inspected["output"]
    assert inspection["campaign_configured"]
    assert any(
        row["entity_id"] == chest and row["location"]["x"] == 3 for row in inspection["entities"]
    )
    evidence = accepted_tool(
        admin, scope, "event.inspect", {"event_id": spawn["event_id"]}, "evidence"
    )
    assert evidence["output"]["payload"]["entity_id"] == chest
    assert "PRIVATE_MAP" not in str([spawn, inspection, evidence])
    assert player.get(operator_path(scope)).status_code == 403
    assert (
        invoke(
            admin,
            scope,
            "tabletop.spatial.move",
            {"dx": 1, "dy": 0},
            "wrong-controller",
            command=True,
            body=card["entity_id"],
        ).status_code
        == 403
    )


def test_world_inspection_keeps_hash_and_facts_in_one_read_lock(monkeypatch, tmp_path):
    app = _app(monkeypatch, tmp_path)
    admin, _, _, _, _, _, _ = setup_bound_character(app)
    scope = app.extensions["demo_ids"]
    source = app.extensions["simulation"]
    before = source.states.get(scope["branch_id"])
    captured = Event()
    continue_inspection = Event()
    read_facts = operator_tools.world_facts

    def inspect_facts(*args):
        facts = read_facts(*args)
        captured.set()
        assert continue_inspection.wait(3)
        return facts

    monkeypatch.setattr(operator_tools, "world_facts", inspect_facts)
    with ThreadPoolExecutor(max_workers=1) as pool:
        read = pool.submit(accepted_tool, admin, scope, "world.inspect", {}, "snapshot")
        try:
            assert captured.wait(3)
            acquired = source._reference_command_lock.acquire(blocking=False)
            if acquired:
                source._reference_command_lock.release()
            assert not acquired
        finally:
            continue_inspection.set()
        inspection = read.result()
    assert inspection["state_hash"] == before.state_hash
    assert inspection["output"]["projection_version"] == before.version
