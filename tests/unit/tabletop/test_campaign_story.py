from __future__ import annotations

import uuid
from copy import deepcopy

import pytest

from domains.tabletop.campaign.faction_plans import STOCKS
from domains.tabletop.campaign.setup import SETUP
from domains.tabletop.campaign.story import (
    CHOOSE,
    CONFIGURE,
    DIRECTOR,
    advance_story,
    visible_offers,
)
from tests.unit.kernel.test_world_time import advance, configure, reference, send
from tests.unit.tabletop.test_campaign_factions import faction_world

pytestmark = pytest.mark.unit


def adventure(hero_id: str) -> tuple[dict, dict]:
    world = faction_world(hero_id)
    wharf = world["locations"][0]["zone_id"]
    saltworks, raider = str(uuid.uuid4()), str(uuid.uuid4())
    informant = world["residents"][0]["entity_id"]
    world["locations"].append({"zone_id": saltworks, "name": "Saltworks", "resources": {"salt": 8}})
    world["residents"].append(
        {"entity_id": raider, "name": "Brigg", "zone_id": saltworks, "x": 16, "y": 14}
    )
    world["factions"][0]["members"].append(raider)
    world["factions"][1]["territory"].append(saltworks)
    raid = {
        "scene_id": "first_raid",
        "title": "Raid at the Saltworks",
        "strength": "REQUIRED_EVENT",
        "location_id": saltworks,
        "opens_seconds": 5,
        "deadline_seconds": 40,
        "effect": {
            "kind": "RAID",
            "attacker": "guild",
            "defender": "boats",
            "item": "salt",
            "units": 2,
        },
    }
    return world, {
        "set_pieces": [
            raid,
            {
                "scene_id": "crossroads",
                "title": "Mira's Warning",
                "strength": "OPPORTUNITY",
                "location_id": wharf,
                "opens_seconds": 8,
                "deadline_seconds": 25,
                "prerequisites": [{"scene_id": "first_raid"}],
                "participants": [{"entity_id": informant, "role": "INFORMANT"}],
                "effect": {
                    "kind": "CLUE",
                    "text": "Mira saw sacks carried away from the Saltworks.",
                    "choices": [
                        {"choice_id": "bargain", "text": "Offer terms", "ending": "Uneasy truce"},
                        {
                            "choice_id": "leave",
                            "text": "Leave by boat",
                            "ending": "Harbor abandoned",
                        },
                    ],
                },
            },
            {
                **raid,
                "scene_id": "second_raid",
                "title": "Follow-up Raid",
                "opens_seconds": 20,
                "prerequisites": [{"scene_id": "crossroads", "choice_id": "leave"}],
            },
        ]
    }


def install(app, scope, world, story):
    send(app, scope, SETUP, {"definition": world}, "world", input_origin="OPERATOR")
    configure(app, scope)
    return send(app, scope, CONFIGURE, {"definition": story}, "story", input_origin="OPERATOR")


def test_same_story_supports_distinct_endings_and_physical_consequences():
    reference_app, ids = reference()
    initial = reference_app.states.get(ids["branch_id"])
    hero = uuid.UUID(next(iter(initial.projections["tabletop.entities"])))
    world, story = adventure(str(hero))
    endings, stocks = [], []
    for choice in ("bargain", "leave"):
        app, scope = reference()
        install(app, scope, world, story)
        state = app.states.get(scope["branch_id"])
        position = deepcopy(state.projections["tabletop.spatial.positions"][str(hero)])
        assert visible_offers(state, hero) == ()
        advance(app, scope, 10)
        director = state.projections[DIRECTOR]["singleton"]
        assert director["scenes"]["first_raid"]["stage"] == "COMPLETED"
        assert director["scenes"]["first_raid"]["seconds"] == 5
        assert director["ending"] is None
        offers = visible_offers(state, hero)
        assert len(offers) == 1 and offers[0].scene_id == "crossroads"
        assert "ending" not in offers[0].model_dump()["choices"][0]
        send(
            app,
            scope,
            CHOOSE,
            {"scene_id": "crossroads", "choice_id": choice},
            "choice",
            embodied_entity_id=hero,
        )
        advance(app, scope, 40)
        director = state.projections[DIRECTOR]["singleton"]
        endings.append(director["ending"])
        stocks.append(
            state.projections[STOCKS][world["locations"][1]["zone_id"]]["resources"]["salt"]
        )
        assert state.projections["tabletop.spatial.positions"][str(hero)] == position
        assert app.replay(scope["branch_id"]).state_hash == state.state_hash
    assert endings == ["Uneasy truce", "Harbor abandoned"]
    assert stocks == [6, 4]


def test_missed_clue_preserves_raid_and_dead_informant_cannot_be_used():
    app, scope = reference()
    state = app.states.get(scope["branch_id"])
    hero = uuid.UUID(next(iter(state.projections["tabletop.entities"])))
    world, story = adventure(str(hero))
    install(app, scope, world, story)
    advance(app, scope, 10)
    assert visible_offers(state, hero)
    # Model a physical death at the next director boundary.
    working = state.working_copy()
    informant = world["residents"][0]["entity_id"]
    working.projections["tabletop.entities"][informant].update(dead=True, hp=0)
    assert visible_offers(working, hero) == ()
    advance_story(working, 11, uuid.uuid4())
    restored = working.projections[DIRECTOR]["singleton"]["scenes"]
    assert restored["crossroads"]["reason"] == "PARTICIPANTS_UNAVAILABLE"
    assert restored["first_raid"]["transferred_units"] == 2
    advance(app, scope, 25)
    assert state.projections[DIRECTOR]["singleton"]["scenes"]["crossroads"]["reason"] == "DEADLINE"


def test_story_setup_rejects_a_cycle_atomically():
    app, scope = reference()
    state = app.states.get(scope["branch_id"])
    hero = next(iter(state.projections["tabletop.entities"]))
    world, story = adventure(hero)
    send(app, scope, SETUP, {"definition": world}, "world", input_origin="OPERATOR")
    story["set_pieces"][0]["prerequisites"] = [{"scene_id": "crossroads"}]
    before = state.state_hash
    with pytest.raises(ValueError, match="form a cycle"):
        send(app, scope, CONFIGURE, {"definition": story}, "cycle", input_origin="OPERATOR")
    assert state.state_hash == before


def test_departed_party_member_cancels_opportunity_and_flags_conflicting_fixed_scene():
    app, scope = reference()
    state = app.states.get(scope["branch_id"])
    hero = uuid.UUID(next(iter(state.projections["tabletop.entities"])))
    world, story = adventure(str(hero))
    party = send(
        app,
        scope,
        "tabletop.party.create",
        {"name": "Wharf Party", "goal": "Protect the wharf"},
        "party",
        embodied_entity_id=hero,
    ).result.result["party_id"]
    optional = story["set_pieces"][1]
    optional["participants"].append({"entity_id": str(hero), "role": "INVITED", "party_id": party})
    fixed = deepcopy(optional)
    fixed.update(scene_id="fixed", title="Scheduled Meeting", strength="FIXED_SCENE")
    fixed["participants"][1]["role"] = "REQUIRED"
    story["set_pieces"].append(fixed)
    install(app, scope, world, story)
    advance(app, scope, 10)
    assert len(visible_offers(state, hero)) == 2
    send(
        app,
        scope,
        "tabletop.party.leave",
        {"party_id": party, "reason": "Sail alone"},
        "leave-party",
        embodied_entity_id=hero,
    )
    assert visible_offers(state, hero) == ()
    advance(app, scope, 20)
    stages = state.projections[DIRECTOR]["singleton"]["scenes"]
    assert stages["first_raid"]["stage"] == "COMPLETED"
    assert stages["crossroads"]["stage"] == "MISSED"
    assert stages["fixed"]["stage"] == "CONFLICT"
