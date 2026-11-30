from __future__ import annotations

import uuid

import pytest

from domains.tabletop.campaign.protection import INTERVENTIONS, PROTECTIONS, guard_damage
from domains.tabletop.campaign.story import DIRECTOR
from domains.tabletop.combat import attack
from domains.tabletop.world_time import CLOCK
from kernel.contracts import CommandProposal
from kernel.errors import AuthorizationDenied
from tests.unit.kernel.test_world_time import configure, reference, send

pytestmark = pytest.mark.unit
PRIVATE_REASON = "The ferryman has the only safe route across the marsh"


def parameters(entity_id, **changes):
    return {
        "entity_id": str(entity_id),
        "expected_revision": 0,
        "scope": "ANY_DAMAGE",
        "behavior": "NONLETHAL",
        "reason": PRIVATE_REASON,
        "expires_seconds": 20,
        **changes,
    }


def test_exact_expiry_scope_and_story_milestone_are_deterministic():
    app, ids = reference()
    configure(app, ids)
    state = app.states.get(ids["branch_id"])
    body = uuid.UUID(next(iter(state.projections["tabletop.entities"])))
    state.projections[DIRECTOR] = {"singleton": {"scenes": {"passage": {"stage": "OFFERED"}}}}
    send(
        app,
        ids,
        "tabletop.protection.configure",
        parameters(body, scope="MELEE", until_scene_id="passage"),
        "configure",
        input_origin="OPERATOR",
    )
    state = app.states.get(ids["branch_id"])
    proposal = CommandProposal(**ids, command_type="tabletop.combat.attack", idempotency_key="hit")
    before = state.state_hash
    intervention = guard_damage(proposal, state, body, "MELEE", 2, 3)
    assert intervention.damage == 1 and intervention.deltas[0].projection == INTERVENTIONS
    assert guard_damage(proposal, state, body, "MELEE", 2, 3) == intervention
    assert guard_damage(proposal, state, body, "SPELL", 2, 3).damage == 3
    assert not guard_damage(proposal, state, body, "MELEE", 4, 3).deltas
    assert state.state_hash == before
    state.projections[DIRECTOR]["singleton"]["scenes"]["passage"]["stage"] = "COMPLETED"
    assert not guard_damage(proposal, state, body, "MELEE", 2, 3).deltas
    state.projections[DIRECTOR]["singleton"]["scenes"]["passage"]["stage"] = "OFFERED"
    state.projections[CLOCK]["singleton"]["seconds"] = 19
    assert guard_damage(proposal, state, body, "MELEE", 1, 3).damage == 0
    state.projections[CLOCK]["singleton"]["seconds"] = 20
    assert not guard_damage(proposal, state, body, "MELEE", 2, 3).deltas


def test_rule_requires_operator_future_expiry_and_exact_revision():
    app, ids = reference()
    configure(app, ids)
    body = next(iter(app.states.get(ids["branch_id"]).projections["tabletop.entities"]))
    kind = "tabletop.protection.configure"

    def submit(values, key, command=kind, **origin):
        return send(app, ids, command, values, key, **{"input_origin": "OPERATOR", **origin})

    with pytest.raises(AuthorizationDenied):
        submit(parameters(body), "client", input_origin="POLICY_ADVICE")
    with pytest.raises(ValueError, match="unfinished story scene"):
        submit(parameters(body, until_scene_id="unknown"), "unknown-scene")
    with pytest.raises(ValueError, match="parameters"):
        submit(parameters(body, expires_seconds=0), "expired")
    with pytest.raises(ValueError, match="parameters"):
        submit(parameters(body, reason="  "), "no-reason")
    written = submit(parameters(body), "set")
    assert PRIVATE_REASON not in str(written.event.payload)
    assert not written.perceptions
    assert submit(parameters(body), "set") == written
    with pytest.raises(ValueError, match="revision changed"):
        submit(parameters(body), "race")
    cancelled = submit(
        {"entity_id": body, "expected_revision": 1}, "cancel", "tabletop.protection.cancel"
    )
    assert cancelled.result.result == {"entity_id": body, "revision": 2, "enabled": False}
    assert app.states.get(ids["branch_id"]).projections[PROTECTIONS][body] == {
        "revision": 2,
        "enabled": False,
    }


def test_melee_reports_actual_damage_without_a_private_explanation():
    app, ids = reference()
    configure(app, ids)
    state = app.states.get(ids["branch_id"])
    attacker, target = tuple(state.projections["tabletop.entities"])[:2]
    entities = state.projections["tabletop.entities"]
    entities[attacker].update(x=0, y=0, hp=10, defeated=False)
    entities[target].update(x=1, y=0, hp=2, armor=1, defeated=False)
    send(
        app,
        ids,
        "tabletop.protection.configure",
        parameters(target),
        "protect-melee",
        input_origin="OPERATOR",
    )
    state = app.states.get(ids["branch_id"])
    proposal = CommandProposal(
        **ids,
        command_type="tabletop.combat.attack",
        idempotency_key="melee",
        embodied_entity_id=uuid.UUID(attacker),
        seed=5,
        parameters={"target_id": target},
    )
    result = attack(proposal, state)
    assert result.accepted and result.result["hit"]
    assert result.result["damage"] == 1 and result.result["hp_after"] == 1
    assert "protection_policy" not in result.domain_tags
    assert PRIVATE_REASON not in str(result.result)
