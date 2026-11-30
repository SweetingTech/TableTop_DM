from __future__ import annotations

from datetime import timedelta

import pytest

from domains.tabletop.campaign.faction_plans import SCHEDULE, STOCKS, read_factions
from domains.tabletop.campaign.setup import SETUP
from domains.tabletop.world_time import read_clock
from tests.integration.test_campaign_corrections import state_at, submit
from tests.integration.test_relationship_snapshot_repairs import fresh_client
from tests.integration.test_world_time import prepare
from tests.unit.kernel.test_world_time import NOW, api_command
from tests.unit.tabletop.test_campaign_factions import faction_world

pytestmark = pytest.mark.integration


def test_faction_clock_executes_funded_plans_with_no_players_present_after_restart(
    isolated_integration_stack, monkeypatch, tmp_path
):
    app, (admin, player, card, _, _, _, scope) = prepare(
        isolated_integration_stack, monkeypatch, tmp_path
    )
    leader = card["entity_id"]
    definition = faction_world(leader)
    api_command(admin, scope, SETUP, {"definition": definition}, "setup")
    clock = read_clock(state_at(app, scope))
    assert clock is not None
    api_command(
        admin,
        scope,
        "tabletop.clock.configure",
        {
            "expected_epoch": clock.epoch,
            "executor_actor_id": str(clock.executor_actor_id),
            "paused": False,
            "seconds_per_tick": 10,
            "wall_time": NOW.isoformat(),
        },
        "running-clock",
    )
    plan = {
        "faction_id": "boats",
        "kind": "SCOUT",
        "location_id": definition["locations"][0]["zone_id"],
        "item": "timber",
        "due_seconds": 10,
    }
    scout = submit(player, scope, SCHEDULE, plan, "scout", body=leader)
    assert scout.status_code == 200, scout.get_json()
    assert app.extensions["world_runner"].run_once(NOW + timedelta(seconds=1)) == 1
    gather = submit(
        player,
        scope,
        SCHEDULE,
        {**plan, "kind": "GATHER", "due_seconds": 20},
        "gather",
        body=leader,
    )
    assert gather.status_code == 200, gather.get_json()

    restarted, operator = fresh_client(tmp_path)
    runner = restarted.extensions["world_runner"]
    assert runner.run_once(NOW + timedelta(seconds=2)) == 1
    assert runner.run_once(NOW + timedelta(seconds=2)) == 0
    state = state_at(restarted, scope)
    assert read_factions(state)["boats"].faction.resources == {"timber": 1}
    assert state.projections[STOCKS][plan["location_id"]]["resources"]["timber"] == 7
    replay = operator.get(f"/api/v2/branches/{scope['branch_id']}/replay")
    assert replay.status_code == 200 and replay.get_json()["verified"]
    assert replay.get_json()["state_hash"] == state.state_hash
