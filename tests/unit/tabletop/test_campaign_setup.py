from __future__ import annotations

import uuid
from copy import deepcopy

import pytest

from domains.tabletop.campaign.setup import ARRIVE, DEFINITION, ENTITIES, POSITIONS, SETUP
from domains.tabletop.receipts import present_command_result
from kernel.errors import AuthorizationDenied
from tests.unit.kernel.test_world_time import reference, send

pytestmark = pytest.mark.unit


def starting_world(character_id: str) -> dict:
    zone_id, resident_id = str(uuid.uuid4()), str(uuid.uuid4())
    return {
        "schema_version": 1,
        "campaign_id": str(uuid.uuid4()),
        "title": "Salt Road",
        "locations": [{"zone_id": zone_id, "name": "Salt Wharf", "resources": {"timber": 8}}],
        "residents": [
            {
                "entity_id": resident_id,
                "name": "Mira",
                "zone_id": zone_id,
                "x": 10,
                "y": 11,
                "inventory": {"healing_herb": 3},
                "gold": 4,
            }
        ],
        "placements": [{"entity_id": character_id, "zone_id": zone_id, "x": 11, "y": 11}],
        "factions": [
            {
                "faction_id": "guild",
                "name": "Dock Guild",
                "members": [resident_id],
                "leader_id": resident_id,
                "territory": [zone_id],
                "goals": ["Control the salt trade"],
            },
            {"faction_id": "boats", "name": "Free Boats", "members": [character_id]},
        ],
        "deities": [
            {
                "deity_id": "tide",
                "name": "The Tide",
                "domains": ["Sea", "Trade"],
                "motives": ["Protect free passage"],
                "followers": [resident_id],
            },
        ],
        "relationships": [{"subject_id": resident_id, "target_id": character_id, "kind": "DEBT"}],
        "conflicts": [
            {
                "conflict_id": "tolls",
                "title": "Secret toll dispute",
                "factions": ["guild", "boats"],
                "location_id": zone_id,
            }
        ],
    }


def test_reference_setup_uses_spawn_and_never_emits_private_world_facts():
    app, scope = reference()
    state = app.states.get(scope["branch_id"])
    character_id = next(iter(state.projections["tabletop.entities"]))
    world = starting_world(character_id)
    source_hp = state.projections["tabletop.entities"][character_id]["hp"]
    with pytest.raises(AuthorizationDenied):
        send(app, scope, SETUP, {"definition": world}, "not-operator", input_origin="HUMAN_INPUT")
    receipt = send(app, scope, SETUP, {"definition": world}, "setup", input_origin="OPERATOR")
    resident = world["residents"][0]["entity_id"]
    assert state.projections["tabletop.entities"][resident]["inventory"] == {"healing_herb": 3}
    assert state.projections["tabletop.entities"][character_id]["hp"] == source_hp
    assert (
        state.projections["tabletop.spatial.positions"][character_id]["zone_id"]
        == (world["locations"][0]["zone_id"])
    )
    assert receipt.perceptions == () and "Secret toll dispute" not in str(receipt.event.payload)
    public = present_command_result(receipt.result, include_private=False)
    assert public["deltas"] == []
    assert "Secret toll dispute" not in str(public)
    assert app.replay(scope["branch_id"]).state_hash == receipt.state_hash


@pytest.mark.parametrize("bad_reference", ["leader", "follower", "location", "conflict"])
def test_reference_setup_rejects_bad_references_without_partial_writes(bad_reference):
    app, scope = reference()
    state = app.states.get(scope["branch_id"])
    world = starting_world(next(iter(state.projections["tabletop.entities"])))
    before = deepcopy(state.projections)
    invalid_id = str(uuid.uuid4())
    if bad_reference == "leader":
        world["factions"][0]["leader_id"] = invalid_id
    elif bad_reference == "follower":
        world["deities"][0]["followers"].append(invalid_id)
    elif bad_reference == "location":
        world["residents"][0]["zone_id"] = invalid_id
    else:
        world["conflicts"][0]["factions"][1] = "missing"
    with pytest.raises(ValueError):
        send(app, scope, SETUP, {"definition": world}, "invalid", input_origin="OPERATOR")
    assert state.projections == before


def test_late_arrival_is_an_atomic_operator_transition_and_replays():
    app, scope = reference()
    state = app.states.get(scope["branch_id"])
    hero = str(scope["hero_id"])
    world = starting_world(hero)
    row = world["placements"].pop()
    row["expected_origin"] = {"x": 2, "y": 3}
    request = {"campaign_id": world["campaign_id"], "arrivals": [row]}

    def admit(key, fields=request, **options):
        return send(app, scope, ARRIVE, fields, key, input_origin="OPERATOR", **options)

    with pytest.raises(ValueError, match="not installed"):
        admit("early")
    send(app, scope, SETUP, {"definition": world}, "setup", input_origin="OPERATOR")
    before = deepcopy(state.projections)
    with pytest.raises(AuthorizationDenied):
        send(app, scope, ARRIVE, request, "client", input_origin="HUMAN_INPUT")
    with pytest.raises(AuthorizationDenied):
        admit("embodied", embodied_entity_id=scope["hero_id"])
    with pytest.raises(ValueError, match="not installed"):
        admit("wrong-campaign", {**request, "campaign_id": str(uuid.uuid4())})
    for key, change in {
        "stale": {"expected_origin": {"x": 2, "y": 4}},
        "resident": {"entity_id": world["residents"][0]["entity_id"]},
        "unknown": {"entity_id": str(uuid.uuid4())},
        "same-zone": {"zone_id": "world"},
        "unknown-zone": {"zone_id": str(uuid.uuid4())},
        "occupied": {"x": 10},
    }.items():
        with pytest.raises(ValueError):
            admit(key, {**request, "arrivals": [{**row, **change}]})
    with pytest.raises(ValueError):
        admit("duplicate-body", {**request, "arrivals": [row, {**row, "x": 12}]})
    assert state.projections == before

    receipt = admit("arrive")
    assert receipt.result.result["characters_placed"] == 1
    assert receipt.perceptions == ()
    assert state.projections[DEFINITION] == before[DEFINITION]
    position = state.projections[POSITIONS][hero]
    assert position["zone_id"] == row["zone_id"] and position["x"] == 11
    assert state.projections[ENTITIES][hero] == {**before[ENTITIES][hero], **position}
    assert "expected_origin" not in position
    assert admit("arrive").event.event_id == receipt.event.event_id
    with pytest.raises(ValueError):
        admit("again")
    assert app.replay(scope["branch_id"]).state_hash == receipt.state_hash
