from __future__ import annotations

from copy import deepcopy
from datetime import timedelta

import pytest

from domains.tabletop.campaign.faction_plans import SCHEDULE, STOCKS, read_factions
from domains.tabletop.campaign.setup import SETUP
from domains.tabletop.campaign.story import CHOOSE, CONFIGURE, DIRECTOR
from domains.tabletop.world_time import read_clock
from tests.integration.test_campaign_corrections import state_at, submit
from tests.integration.test_relationship_snapshot_repairs import fresh_client
from tests.integration.test_world_time import prepare
from tests.unit.kernel.test_world_time import NOW, api_command
from tests.unit.tabletop.test_campaign_story import adventure

pytestmark = pytest.mark.integration


def test_story_raid_and_faction_work_continue_without_a_player_and_choices_keep_consequences(
    isolated_integration_stack, monkeypatch, tmp_path
):
    app, (admin, player, card, path, _, npc, scope) = prepare(
        isolated_integration_stack, monkeypatch, tmp_path
    )
    hero = card["entity_id"]
    world, story = adventure(hero)
    wharf, saltworks = [row["zone_id"] for row in world["locations"]]
    world["factions"][1].update(leader_id=npc, members=[hero, npc])
    world["placements"].append({"entity_id": npc, "zone_id": wharf, "x": 12, "y": 11})
    api_command(admin, scope, SETUP, {"definition": world}, "setup")
    api_command(admin, scope, CONFIGURE, {"definition": story}, "story")
    original_position = deepcopy(
        state_at(app, scope).projections["tabletop.spatial.positions"][hero]
    )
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
    faction = {
        "faction_id": "boats",
        "kind": "SCOUT",
        "location_id": wharf,
        "item": "timber",
        "due_seconds": 8,
    }
    planned = submit(admin, scope, SCHEDULE, faction, "scout", body=npc)
    assert planned.status_code == 200, planned.get_json()
    before = player.get(f"{path}/scene")
    assert before.status_code == 200 and "story_opportunities" not in before.get_json()

    restarted, operator = fresh_client(tmp_path)
    runner = restarted.extensions["world_runner"]
    assert runner.run_once(NOW + timedelta(seconds=1)) == 1
    opening = state_at(restarted, scope)
    assert opening.projections[STOCKS][saltworks]["resources"]["salt"] == 6
    assert opening.projections[DIRECTOR]["singleton"]["ending"] is None
    assert opening.projections["tabletop.spatial.positions"][hero] == original_position
    assert read_factions(opening)["boats"].faction.gold == 5
    available = player.get(f"{path}/scene").get_json()["story_opportunities"]
    assert [row["scene_id"] for row in available] == ["crossroads"]
    assert "Harbor abandoned" not in str(available)
    chosen = submit(
        player,
        scope,
        CHOOSE,
        {"scene_id": "crossroads", "choice_id": "leave"},
        "choose",
        body=hero,
    )
    assert chosen.status_code == 200, chosen.get_json()
    assert chosen.get_json()["result"]["result"]["ending"] == "Harbor abandoned"
    assert runner.run_once(NOW + timedelta(seconds=2)) == 1
    final = state_at(restarted, scope)
    assert final.projections[STOCKS][saltworks]["resources"]["salt"] == 4
    before_retry = final.state_hash
    assert runner.run_once(NOW + timedelta(seconds=2)) == 0
    assert state_at(restarted, scope).state_hash == before_retry
    replay = operator.get(f"/api/v2/branches/{scope['branch_id']}/replay")
    assert replay.status_code == 200 and replay.get_json()["verified"]
    assert replay.get_json()["state_hash"] == before_retry
