from __future__ import annotations

import uuid
from copy import deepcopy

import pytest

from domains.tabletop.campaign.setup import SETUP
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
