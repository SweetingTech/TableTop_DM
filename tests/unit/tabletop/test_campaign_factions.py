from __future__ import annotations

import uuid

import pytest

from domains.tabletop.campaign.faction_plans import (
    CONFIGURE,
    PLANS,
    SCHEDULE,
    STOCKS,
    read_factions,
)
from domains.tabletop.campaign.setup import SETUP
from kernel.errors import AuthorizationDenied
from tests.unit.kernel.test_world_time import advance, configure, reference, send
from tests.unit.tabletop.test_campaign_setup import starting_world

pytestmark = pytest.mark.unit


def faction_world(leader: str) -> dict:
    world = starting_world(leader)
    boats = world["factions"][1]
    boats.update(leader_id=leader, gold=6, territory=[world["locations"][0]["zone_id"]])
    return world


def setup_faction():
    app, scope = reference()
    state = app.states.get(scope["branch_id"])
    body = uuid.UUID(next(iter(state.projections["tabletop.entities"])))
    world = faction_world(str(body))
    send(app, scope, SETUP, {"definition": world}, "initial", input_origin="OPERATOR")
    configure(app, scope)
    plan = {
        "faction_id": "boats",
        "kind": "SCOUT",
        "location_id": world["locations"][0]["zone_id"],
        "item": "timber",
        "due_seconds": 12,
    }
    return app, scope, state, body, plan


def test_faction_pays_for_local_intelligence_and_transfers_owned_territory_stock():
    app, scope, state, body, plan = setup_faction()
    rejected = {**plan, "faction_id": "guild"}
    with pytest.raises(AuthorizationDenied):
        send(app, scope, SCHEDULE, rejected, "wrong-leader", embodied_entity_id=body)
    send(app, scope, SCHEDULE, plan, "scout", embodied_entity_id=body)
    advance(app, scope, 6)
    gather = {**plan, "kind": "GATHER", "due_seconds": 25}
    send(app, scope, SCHEDULE, gather, "gather", embodied_entity_id=body)
    receipt = advance(app, scope, 60)
    assert [row["status"] for row in receipt.result.result["faction_outcomes"]] == [
        "SCOUTED",
        "GATHERED",
    ]
    assert [row["seconds"] for row in receipt.result.result["faction_outcomes"]] == [12, 25]
    faction = read_factions(state)["boats"]
    assert faction.faction.gold == 3 and faction.faction.resources == {"timber": 1}
    assert faction.intelligence[uuid.UUID(plan["location_id"])]["timber"].units == 7
    assert state.projections[STOCKS][plan["location_id"]]["resources"] == {"timber": 7}
    assert state.projections[PLANS] == {}
    assert app.replay(scope["branch_id"]).state_hash == state.state_hash


def test_faction_cannot_harvest_without_intelligence():
    app, scope, state, body, plan = setup_faction()
    gather = {**plan, "kind": "GATHER"}
    send(app, scope, SCHEDULE, gather, "unscouted", embodied_entity_id=body)
    receipt = advance(app, scope, 60)
    assert receipt.result.result["faction_outcomes"][0]["status"] == "STALE_INTELLIGENCE"
    assert read_factions(state)["boats"].faction.gold == 6
    assert STOCKS not in state.projections


def test_faction_management_creates_funded_groups_and_fences_displaced_leaders():
    app, scope, state, body, plan = setup_faction()
    configuration = {
        "expected_revision": 0,
        "faction_id": "wardens",
        "name": "Harbor Wardens",
        "members": [str(body)],
        "leader_id": str(body),
        "territory": [plan["location_id"]],
        "goals": ["Guard the harbor"],
        "starting_gold": 4,
    }
    with pytest.raises(AuthorizationDenied):
        send(app, scope, CONFIGURE, configuration, "human-input", input_origin="HUMAN_INPUT")
    send(app, scope, CONFIGURE, configuration, "new-faction", input_origin="OPERATOR")
    send(app, scope, SCHEDULE, {**plan, "faction_id": "wardens"}, "scout", embodied_entity_id=body)
    next_version = {**configuration, "expected_revision": 1, "leader_id": None}
    with pytest.raises(ValueError, match="only a new faction"):
        send(app, scope, CONFIGURE, next_version, "overwrite-funds", input_origin="OPERATOR")
    next_version.pop("starting_gold")
    send(app, scope, CONFIGURE, next_version, "remove-leader", input_origin="OPERATOR")
    receipt = advance(app, scope, 12)
    assert receipt.result.result["faction_outcomes"][0]["status"] == "UNAVAILABLE"
    wardens = read_factions(state)["wardens"]
    assert wardens.revision == 2 and wardens.faction.gold == 4
