"""Creatures act through their own bound controller using only personal experience."""

from __future__ import annotations

from collections.abc import Callable
from uuid import UUID

from cognition.choice_state import choice_frame
from cognition.context import CharacterContext
from cognition.engine import DecisionAction
from cognition.goal_motivation import LEVEL
from cognition.models import RelationshipVector
from domains.tabletop.creatures import PREFIX, Answer, Bond, Creature
from domains.tabletop.spatial import CreatureStep, MoveOrigin
from domains.tabletop.spatial.scene import SceneCoordinate
from persona.models import CompiledPersona

VERSION = "creature-agency-2"


def location(pos: SceneCoordinate) -> MoveOrigin:
    return MoveOrigin(zone_id=str(pos.zone_id), x=pos.x, y=pos.y, z=pos.z)


def creature_options(
    context: CharacterContext,
    profile: CompiledPersona,
    row: Creature,
    relationship: Callable[[UUID], RelationshipVector],
) -> CharacterContext:
    scene = context.scene
    if not context.actions:
        return context
    me = scene.observer_entity_id
    seen = {e.entity_id: e for e in scene.perceived_entities if e.knowledge_state == "VISIBLE"}
    body = seen.get(me)
    hold = DecisionAction(action="Stay alert here", command_type=PREFIX + "wait")
    if body is None or body.position is None:
        return context.model_copy(update={"actions": (hold,)})
    origin = body.position
    frame = choice_frame(scene, context.observations)
    threats = {t.entity_id for t in frame.threats} if frame else set()
    cautious = LEVEL.get(str(profile.deep_traits.get("risk_tolerance")), 0) < 0
    threshold = {"TIMID": 10, "STEADY": 30, "BOLD": 55}[row.temperament] - (5 if cautious else 0)
    hurt = bool(body.max_health and body.health is not None and body.health * 2 <= body.max_health)
    alarm = hurt or any(
        relationship(t).fear >= threshold or row.temperament == "TIMID" for t in threats
    )
    order = row.order
    if order and not order.accepted:
        bond = row.bonds.get(order.issuer_id, Bond())
        feeling = relationship(order.issuer_id)
        trained = order.instruction in row.training
        unsafe = alarm or feeling.fear >= threshold or order.issuer_id in threats
        affinity = bond.trust + bond.loyalty + feeling.trust - feeling.resentment - 2 * feeling.fear
        willingness = (1.0 if trained else -0.6) + max(-2.0, min(2.0, affinity / 35))
        options = tuple(
            DecisionAction(
                action=("Accept" if accept else "Refuse")
                + " the request to "
                + order.instruction.lower(),
                command_type=PREFIX + "answer",
                parameters=Answer(order_id=order.order_id, accept=accept).model_dump(mode="json"),
                utility_factors={"willingness": willingness if accept else -willingness},
            )
            for accept in (True, False)
            if not (accept and unsafe)
        )
        cues = (
            f"My nature is {row.temperament.lower()} and my instinct is to {row.instinct.lower()}.",
            "I know this signal." if trained else "This is unfamiliar.",
            "I feel unsafe."
            if unsafe
            else "I trust this handler."
            if affinity >= 20
            else "I have reservations.",
        )
        return context.model_copy(update={"actions": options, "personal_concerns": cues})

    positions = {
        k: v.position
        for k, v in seen.items()
        if v.position
        and v.detail_level in {"IDENTIFIED", "INSPECTED"}
        and (v.position.zone_id, v.position.z) == (origin.zone_id, origin.z)
        and v.status != "DEAD"
    }
    danger = [positions[k] for k in sorted(threats, key=str) if k in positions]
    companion = None
    if order and order.instruction == "FOLLOW" and order.issuer_id in positions:
        companion = order.issuer_id
    elif not order and row.instinct == "SOCIAL":
        contacts = [
            k
            for k, kinds in row.links.items()
            if "TRAVEL" in kinds
            and k in positions
            and relationship(k).fear < threshold
            and k not in threats
        ]
        if contacts:
            companion = min(contacts, key=lambda k: (-row.bonds.get(k, Bond()).trust, str(k)))
    flee = bool(danger and (alarm or row.temperament != "BOLD"))
    if flee:
        companion = None
    goal = positions.get(companion) if companion else None
    roam = order.instruction == "ROAM" if order else row.instinct == "EXPLORE"
    moves = []
    for action in context.actions:
        if action.command_type != "tabletop.spatial.move":
            continue
        dx, dy = action.parameters["dx"], action.parameters["dy"]

        def distance(dest: SceneCoordinate, x: int = 0, y: int = 0) -> int:
            return abs(dest.x - origin.x - x) + abs(dest.y - origin.y - y)

        if flee:
            if min(distance(d, dx, dy) for d in danger) <= min(distance(d) for d in danger):
                continue
        elif alarm:
            continue
        elif goal:
            if max(abs(goal.x - origin.x), abs(goal.y - origin.y)) <= 1 or distance(
                goal, dx, dy
            ) >= distance(goal):
                continue
        elif not roam:
            continue
        guard = CreatureStep(
            order_id=order.order_id if order else None,
            companion_id=companion,
            expected_companion_position=location(goal) if goal else None,
        )
        params = {
            "dx": dx,
            "dy": dy,
            "expected_origin": location(origin).model_dump(mode="json"),
            "creature_step": guard.model_dump(mode="json"),
        }
        moves.append(
            action.model_copy(update={"parameters": params, "utility_factors": {"instinct": 1.0}})
        )
    return context.model_copy(update={"actions": tuple(moves) or (hold,)})
