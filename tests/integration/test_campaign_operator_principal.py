from __future__ import annotations

import uuid

import pytest

from domains.tabletop.campaign.operator.principal import principal_id
from domains.tabletop.campaign.operator.tools import ToolInvocation, ToolScope
from kernel.database import transaction
from kernel.errors import AuthorizationDenied
from tests.integration.test_relationship_snapshot_repairs import fresh_client
from tests.integration.test_world_time import prepare
from tests.unit.kernel.test_campaign_operator_principal import grant_path

pytestmark = pytest.mark.integration


def test_world_operator_grant_survives_restart_and_stale_sync_cannot_restore_revocation(
    isolated_integration_stack, monkeypatch, tmp_path
):
    stack = isolated_integration_stack
    _, (admin, player, _, _, _, _, base) = prepare(stack, monkeypatch, tmp_path)
    world, branch = uuid.UUID(base["world_id"]), uuid.UUID(base["branch_id"])
    url = grant_path(world)
    assert player.put(url, json={"enabled": True}).status_code == 403
    grant = admin.put(url, json={"enabled": True, "allow_revision": True})
    assert grant.status_code == 200, grant.get_json()
    expected = grant.get_json()
    assert expected["actor_id"] == str(principal_id(world))
    stale_app, stale_admin = fresh_client(tmp_path)
    assert stale_admin.get(url).get_json() == expected
    tools = stale_app.extensions["campaign_operator_tools"]
    scope = ToolScope(world, branch, principal_id(world))
    assert "revision.activate" in {row["name"] for row in tools.inventory(scope)}
    other = stale_admin.post("/api/v2/worlds", json={"name": "Other world"}).get_json()
    with pytest.raises(AuthorizationDenied):
        tools.inventory(
            ToolScope(
                uuid.UUID(other["world_id"]),
                uuid.UUID(other["canonical_branch_id"]),
                scope.actor_id,
            )
        )
    result = tools.execute(scope, "world.inspect", ToolInvocation(idempotency_key="scope-check"))
    assert result.world_id == world and result.state_hash
    spawned = tools.execute(
        scope,
        "tabletop.entity.spawn",
        ToolInvocation(
            idempotency_key="agent-spawn",
            run_id=uuid.UUID(base["run_id"]),
            parameters={"entity_id": uuid.uuid4(), "name": "Sentinel", "entity_type": "NPC"},
        ),
    )
    assert tools.snapshot().events[spawned.event_id].actor_id == scope.actor_id
    with transaction(actor_id=scope.actor_id, dsn=stack.database_url) as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT sim.has_world_capability(%s,'action.commit'), "
                "sim.has_world_capability(%s,'canonical.promote'), "
                "sim.has_world_capability(%s,'action.commit')",
                (str(world), str(world), other["world_id"]),
            )
            assert cursor.fetchone() == (True, False, False)

    _, current = fresh_client(tmp_path)
    disabled = current.put(url, json={"enabled": False})
    assert disabled.status_code == 200 and disabled.get_json()["enabled"] is False
    assert (
        stale_admin.post("/api/v2/worlds", json={"name": "Stale sync trigger"}).status_code == 201
    )
    restarted, operator = fresh_client(tmp_path)
    assert operator.get(url).get_json() == disabled.get_json()
    with pytest.raises(AuthorizationDenied):
        restarted.extensions["campaign_operator_tools"].inventory(scope)
    with transaction(actor_id=scope.actor_id, dsn=stack.database_url) as connection:
        with connection.cursor() as cursor:
            cursor.execute("SELECT sim.has_world_capability(%s,'action.commit')", (str(world),))
            assert cursor.fetchone() == (False,)
