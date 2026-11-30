from __future__ import annotations

from copy import deepcopy

import pytest

from domains.tabletop.campaign.setup import DEFINITION, SETUP
from kernel.database import transaction
from tests.integration.test_campaign_corrections import state_at, submit
from tests.integration.test_relationship_snapshot_repairs import fresh_client
from tests.integration.test_world_time import prepare
from tests.unit.tabletop.test_campaign_setup import starting_world

pytestmark = pytest.mark.integration


def test_setup_commits_world_cast_and_operator_receipt_once_across_restart(
    isolated_integration_stack, monkeypatch, tmp_path
):
    stack = isolated_integration_stack
    app, (admin, player, card, path, _, _, scope) = prepare(stack, monkeypatch, tmp_path)
    definition = starting_world(card["entity_id"])
    original = state_at(app, scope)
    invalid = deepcopy(definition)
    invalid["relationships"][0]["target_id"] = invalid["relationships"][0]["subject_id"]
    assert submit(admin, scope, SETUP, {"definition": invalid}, "invalid").status_code == 400
    assert submit(player, scope, SETUP, {"definition": definition}, "player").status_code == 403
    assert state_at(app, scope).state_hash == original.state_hash

    accepted = submit(admin, scope, SETUP, {"definition": definition}, "valid")
    assert accepted.status_code == 200, accepted.get_json()
    receipt = accepted.get_json()
    restarted, operator = fresh_client(tmp_path)
    assert submit(operator, scope, SETUP, {"definition": definition}, "valid").get_json() == receipt
    duplicate = submit(operator, scope, SETUP, {"definition": definition}, "duplicate")
    assert duplicate.status_code == 400, duplicate.get_json()
    current = state_at(restarted, scope)
    assert current.state_hash == receipt["state_hash"]
    assert current.projections[DEFINITION]["singleton"]["conflicts"] == definition["conflicts"]
    resident = definition["residents"][0]["entity_id"]
    assert current.projections["tabletop.entities"][resident]["gold"] == 4
    scene = player.get(f"{path}/scene")
    assert scene.status_code == 200 and "Secret toll dispute" not in scene.get_data(as_text=True)
    event = receipt["event"]["event_id"]
    with transaction(dsn=stack.admin_url) as connection, connection.cursor() as cursor:
        cursor.execute("SELECT count(*) FROM sim.event_perceptions WHERE event_id=%s", (event,))
        assert cursor.fetchone() == (0,)
        cursor.execute(
            "SELECT count(*) FROM sim.command_log WHERE branch_id=%s AND command_type=%s",
            (scope["branch_id"], SETUP),
        )
        assert cursor.fetchone() == (1,)
    replay = operator.get(f"/api/v2/branches/{scope['branch_id']}/replay")
    assert replay.status_code == 200 and replay.get_json()["verified"]
    assert replay.get_json()["state_hash"] == receipt["state_hash"]
