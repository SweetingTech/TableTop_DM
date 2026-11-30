from __future__ import annotations

import uuid

import pytest

from domains.tabletop.campaign.divine_interventions import CONFIGURE_DEITY, DEITIES, PETITION
from domains.tabletop.campaign.setup import SETUP
from kernel.errors import AuthorizationDenied
from tests.unit.kernel.test_world_time import advance, configure, reference, send
from tests.unit.tabletop.test_campaign_setup import starting_world

pytestmark = pytest.mark.unit


def temple_world(follower: str) -> dict:
    world = starting_world(follower)
    world["deities"][0]["followers"] = [follower]
    return world


def rule_configuration() -> dict:
    rule = {
        "rule_id": "passage",
        "domain": "Sea",
        "motive": "Protect free passage",
        "condition": "PETITION",
        "blessing": "Safe passage",
        "cost": 2,
        "delay_seconds": 8,
        "duration_turns": 1,
        "cooldown_seconds": 20,
    }
    return {
        "deity_id": "tide",
        "expected_revision": 0,
        "starting_power": 3,
        "rules": [rule, {**rule, "rule_id": "wounds", "condition": "WOUNDED"}],
    }


def test_deity_uses_only_petition_knowledge_and_enforces_cost_cooldown_and_expiry():
    app, scope = reference()
    state = app.states.get(scope["branch_id"])
    follower = uuid.UUID(next(iter(state.projections["tabletop.entities"])))
    send(
        app,
        scope,
        SETUP,
        {"definition": temple_world(str(follower))},
        "setup",
        input_origin="OPERATOR",
    )
    configure(app, scope)
    rules = rule_configuration()
    with pytest.raises(AuthorizationDenied):
        send(app, scope, CONFIGURE_DEITY, rules, "unauthorized", input_origin="HUMAN_INPUT")
    send(app, scope, CONFIGURE_DEITY, rules, "rules", input_origin="OPERATOR")

    def pray(rule_id: str, key: str) -> None:
        send(
            app,
            scope,
            PETITION,
            {"deity_id": "tide", "rule_id": rule_id},
            key,
            embodied_entity_id=follower,
        )

    def status(until: int) -> str:
        return advance(app, scope, until).result.result["divine_outcomes"][0]["status"]

    pray("wounds", "healthy")
    assert status(8) == "CONDITION_UNMET"
    pray("passage", "accept")
    assert status(16) == "BLESSED"
    body = state.projections["tabletop.entities"][str(follower)]
    assert body["blessings"] == [
        {"name": "Safe passage", "remaining_turns": 1, "expires_seconds": 22}
    ]
    pray("passage", "cooldown")
    assert status(24) == "COOLDOWN"
    assert state.projections["tabletop.entities"][str(follower)]["blessings"] == []
    advance(app, scope, 36)
    pray("passage", "no-budget")
    assert status(44) == "UNFUNDED"
    deity = state.projections[DEITIES]["singleton"]["tide"]
    assert deity["power"] == 1 and deity["ready_seconds"] == 36
    assert app.replay(scope["branch_id"]).state_hash == state.state_hash
