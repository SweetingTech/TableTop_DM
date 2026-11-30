from __future__ import annotations

from datetime import timedelta

import pytest

from domains.tabletop.campaign.divine_interventions import (
    CONFIGURE_DEITY,
    DEITIES,
    PETITION,
    PETITIONS,
)
from domains.tabletop.campaign.setup import SETUP
from domains.tabletop.world_time import read_clock
from tests.integration.test_campaign_corrections import state_at, submit
from tests.integration.test_relationship_snapshot_repairs import fresh_client
from tests.integration.test_world_time import prepare
from tests.unit.kernel.test_world_time import NOW, api_command
from tests.unit.tabletop.test_campaign_deities import rule_configuration, temple_world

pytestmark = pytest.mark.integration


def test_follower_petition_survives_restart_and_the_world_clock_expires_the_blessing(
    isolated_integration_stack, monkeypatch, tmp_path
):
    app, (admin, player, card, _, _, _, scope) = prepare(
        isolated_integration_stack, monkeypatch, tmp_path
    )
    follower = card["entity_id"]
    api_command(admin, scope, SETUP, {"definition": temple_world(follower)}, "setup")
    api_command(admin, scope, CONFIGURE_DEITY, rule_configuration(), "rules")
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
    request = {"deity_id": "tide", "rule_id": "passage"}
    accepted = submit(player, scope, PETITION, request, "petition", body=follower)
    assert accepted.status_code == 200, accepted.get_json()
    assert {delta["projection"] for delta in accepted.get_json()["result"]["deltas"]}.isdisjoint(
        {PETITIONS, DEITIES}
    )
    restarted, operator = fresh_client(tmp_path)
    runner = restarted.extensions["world_runner"]
    assert runner.run_once(NOW + timedelta(seconds=1)) == 1
    blessed = state_at(restarted, scope)
    assert (
        blessed.projections["tabletop.entities"][follower]["blessings"][0]["expires_seconds"] == 14
    )
    assert blessed.projections[DEITIES]["singleton"]["tide"]["power"] == 1
    assert runner.run_once(NOW + timedelta(seconds=2)) == 1
    final = state_at(restarted, scope)
    assert final.projections["tabletop.entities"][follower]["blessings"] == []
    assert final.projections[DEITIES]["singleton"]["tide"]["power"] == 1
    replay = operator.get(f"/api/v2/branches/{scope['branch_id']}/replay")
    assert replay.status_code == 200 and replay.get_json()["verified"]
    assert replay.get_json()["state_hash"] == final.state_hash
