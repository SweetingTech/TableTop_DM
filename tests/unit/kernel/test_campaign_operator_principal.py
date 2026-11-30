from __future__ import annotations

import uuid

import pytest

from domains.tabletop.campaign.operator.principal import MANAGEMENT, OPERATOR_ROLE, principal_id
from domains.tabletop.campaign.operator.tools import ToolInvocation, ToolScope
from kernel.contracts import ActorKind
from kernel.errors import AuthorizationDenied
from tests.unit.kernel.test_character_binding_api import _app, setup_bound_character
from tests.unit.tabletop.test_campaign_setup import starting_world

pytestmark = pytest.mark.unit


def grant_path(world_id):
    return f"/api/v2/worlds/{world_id}/operator/principal"


def test_reference_operator_grant_is_explicit_and_separate_from_human_role(monkeypatch, tmp_path):
    app = _app(monkeypatch, tmp_path)
    admin, human, card, _, _, _, user = setup_bound_character(app)
    demo = app.extensions["demo_ids"]
    world, branch, run = demo["world_id"], demo["branch_id"], demo["run_id"]
    url = grant_path(world)
    tools = app.extensions["campaign_operator_tools"]
    source = app.extensions["simulation"]
    operator = ToolScope(world, branch, principal_id(world))
    assert admin.get(url).get_json()["enabled"] is False
    assert human.get(url).status_code == 403
    assert (
        admin.put(
            f"/api/v2/admin/users/{user}/worlds/{world}/roles", json={"roles": ["DM", "PLAYER"]}
        ).status_code
        == 200
    )
    assert human.get(url).status_code == 200
    assert human.put(url, json={"enabled": True}).status_code == 403
    with pytest.raises(AuthorizationDenied):
        tools.inventory(operator)

    spoofed = source.create_actor(
        "Other agent", ActorKind.AGENT, {OPERATOR_ROLE}, set(MANAGEMENT), world_id=world
    )
    with pytest.raises(AuthorizationDenied):
        tools.inventory(ToolScope(world, branch, spoofed.actor_id))
    assert (
        admin.put(url, json={"enabled": True, "capabilities": ["canonical.promote"]}).status_code
        == 400
    )
    applied = admin.put(url, json={"enabled": True})
    assert applied.status_code == 200, applied.get_json()
    assert applied.get_json()["actor_id"] == str(operator.actor_id)
    assert admin.put(url, json={"enabled": True}).get_json() == applied.get_json()
    names = {tool["name"] for tool in tools.inventory(operator)}
    assert {"world.inspect", "tabletop.campaign.setup"} <= names
    assert {"checkpoint.begin", "revision.activate", "tabletop.recovery.resurrect"}.isdisjoint(
        names
    )
    with pytest.raises(AuthorizationDenied):
        tools.execute(
            operator,
            "checkpoint.begin",
            ToolInvocation(idempotency_key="no-grant", parameters={"request_id": uuid.uuid4()}),
        )
    body = uuid.uuid4()
    spawned = tools.execute(
        operator,
        "tabletop.entity.spawn",
        ToolInvocation(
            idempotency_key="operator-spawn",
            run_id=run,
            parameters={"entity_id": body, "name": "Watch captain", "entity_type": "NPC"},
        ),
    )
    assert source.events[spawned.event_id].actor_id == operator.actor_id
    assert "canonical.promote" not in source.authority(world, operator.actor_id).capabilities
    tools.execute(
        operator,
        "tabletop.campaign.setup",
        ToolInvocation(
            idempotency_key="agent-campaign-setup",
            run_id=run,
            parameters={"definition": starting_world(card["entity_id"])},
        ),
    )
    inspected = tools.execute(operator, "world.inspect", ToolInvocation(idempotency_key="facts"))
    assert inspected.output["zones"]
    inspected.output["zones"].clear()
    assert source.states.get(branch).state_hash == inspected.state_hash
    granted = admin.put(url, json={"enabled": True, "allow_revision": True})
    assert granted.get_json()["allow_revision"] is True
    assert "checkpoint.begin" in {tool["name"] for tool in tools.inventory(operator)}
    assert admin.put(url, json={"enabled": False}).get_json()["enabled"] is False
    with pytest.raises(AuthorizationDenied):
        tools.inventory(operator)
