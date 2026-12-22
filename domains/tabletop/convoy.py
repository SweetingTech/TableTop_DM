"""Voluntary escort contracts. Only the traveller's controller can move the traveller."""

from __future__ import annotations

import random
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from cognition.engine import DecisionAction
from domains.tabletop.checks import Test, roll
from domains.tabletop.economy import body
from domains.tabletop.rules import capable
from domains.tabletop.spatial import MoveRequest, move_entity
from domains.tabletop.spatial.perception import GridSpatialPerceptionResolver
from kernel.command_bus import CommandDefinition
from kernel.contracts import BranchKind, CommandProposal, CommandResult, StateDelta
from kernel.perception_contracts import EventEmission, SensoryModality, SpatialAnchor
from kernel.randomness import ActionRandomness
from kernel.state import BranchState

STORE = "tabletop.convoys"
OPEN = "tabletop.convoy.open"
ACT = "tabletop.convoy.act"
GUIDE = "tabletop.convoy.guide"
PREFIX = "Escort · "
ACTIONS = {
    "join": "Join the escort",
    "decline": "Decline the escort",
    "scout": "Scout the crossing for threats",
    "guard": "Shield the traveller at close range",
    "assist": "Help another escort with the standoff",
    "divert": "Distract the opposition",
    "negotiate": "Negotiate safe passage",
    "slip": "Create an opening to slip through",
    "withdraw": "Propose retreat to the meeting place",
    "yield": "Vote to surrender",
    "rally": "Rally at the crossing for the last leg",
    "hold": "Ask the traveller to wait for stragglers",
}
ENDED = {"safe", "withdrawn", "surrendered", "lost", "declined"}


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Offer(Strict):
    traveller: UUID
    checkpoint: UUID
    destination: UUID
    start: UUID
    challenger: UUID
    company: tuple[UUID, ...] = Field(min_length=1, max_length=32)


class Action(Strict):
    step: str


class Guide(Strict):
    revision: int = Field(ge=0)


class Receipt(Strict):
    summary: str
    position: dict[str, int] | None = None
    randomness: ActionRandomness | None = None


class Convoy(Offer):
    run: UUID
    stage: str = "outbound"
    revision: int = 0
    deeds: dict[UUID, tuple[str, ...]] = {}
    hold_until: int = 0
    failed: int = 0
    outcome: str = ""

    def members(self, deed: str) -> list[UUID]:
        return [i for i in self.company if deed in self.deeds.get(i, ())]

    @property
    def target(self) -> UUID:
        if self.stage == "returning":
            return self.start
        if self.stage in ("crossing", "safe"):
            return self.destination
        return self.checkpoint


def current(state: BranchState, run: UUID) -> Convoy | None:
    row = state.projections.get(STORE, {}).get(str(run))
    return Convoy.model_validate(row) if row and row["run"] == str(run) else None


def point(state: BranchState, entity: UUID) -> dict:
    return state.projections["tabletop.spatial.positions"][str(entity)]


def distance(state: BranchState, a: UUID, b: UUID) -> int:
    x, y = point(state, a), point(state, b)
    if x["zone_id"] != y["zone_id"] or x.get("z", 0) != y.get("z", 0):
        return 1000000
    return abs(x["x"] - y["x"]) + abs(x["y"] - y["y"])


def now(state: BranchState) -> int:
    return int(state.projections.get("tabletop.clock", {}).get("singleton", {}).get("seconds", 0))


def change(c: Convoy, summary: str, move: CommandResult | None = None) -> CommandResult:
    return CommandResult(
        result=dict(summary=summary, position=move.result["destination"] if move else None),
        deltas=(
            StateDelta(
                projection=STORE, entity_id=c.run, operation="SET", values=c.model_dump(mode="json")
            ),
            *(move.deltas if move else ()),
        ),
        domain_tags=("tabletop", "convoy"),
    )


def open_contract(p: CommandProposal, state: BranchState) -> CommandResult:
    o = Offer.model_validate(p.parameters)
    sites = (o.start, o.checkpoint, o.destination)
    participants = (o.traveller, o.challenger, *o.company)
    if (
        current(state, p.run_id)
        or len(set((*sites, *participants))) != len(sites) + len(participants)
        or any(body(state, i).get("entity_type") != "LANDMARK" for i in sites)
        or any(body(state, i).get("entity_type") != "NPC" for i in (o.traveller, o.challenger))
        or any(not capable(body(state, i)) for i in participants)
        or distance(state, o.traveller, o.start)
        or distance(state, o.challenger, o.checkpoint)
        or any(
            not 0 < distance(state, a, b) < 1000000
            for a, b in (
                (o.start, o.checkpoint),
                (o.checkpoint, o.destination),
                (o.start, o.destination),
            )
        )
    ):
        raise ValueError("Invalid escort contract")
    return change(Convoy(**o.model_dump(), run=p.run_id), "An escort has been requested.")


def present(state: BranchState, c: Convoy, deed: str = "join") -> list[UUID]:
    return [
        a
        for a in c.members(deed)
        if capable(body(state, a)) and distance(state, a, c.traveller) <= 2
    ]


def allowed(c: Convoy, state: BranchState, a: UUID, visible: dict[UUID, float]) -> list[str]:
    done = c.deeds.get(a, ())
    if (
        a not in c.company
        or "decline" in done
        or c.stage in ENDED
        or not capable(body(state, a))
        or not capable(body(state, c.traveller))
    ):
        return []
    near = c.traveller in visible and distance(state, a, c.traveller) <= 2
    if "join" not in done:
        return ["join", "decline"] if c.stage == "outbound" or near else []
    ops = []
    if c.stage == "outbound" and distance(state, a, c.checkpoint) <= 2 and c.challenger in visible:
        ops.append("scout")
    if near:
        if c.stage in ("outbound", "crossing"):
            ops.append("hold")
        if c.stage in ("outbound", "standoff"):
            ops.append("guard")
        if c.stage == "crossing" and distance(state, c.traveller, c.checkpoint) == 0:
            ops.append("rally")
        if c.stage == "standoff" and c.challenger in visible:
            ops.extend(["assist", "divert", "negotiate", "slip"])
            if "yield" not in done and "withdraw" not in done:
                ops.extend(["withdraw", "yield"])
    return [k for k in ops if k not in done]


def menu(state: BranchState, run: UUID, actor: UUID) -> tuple[dict, tuple[DecisionAction, ...]]:
    c = current(state, run)
    if not c or actor not in c.company:
        return {}, ()
    visible = GridSpatialPerceptionResolver().visible_entities(state, actor)
    info = dict(
        traveller=body(state, c.traveller)["name"],
        route=[body(state, i)["name"] for i in (c.start, c.checkpoint, c.destination)],
        own=list(c.deeds.get(actor, ())),
    )
    if c.traveller in visible and distance(state, actor, c.traveller) <= 8:
        pos = point(state, c.traveller)
        info.update(
            stage=c.stage,
            traveller_here=dict(x=pos["x"], y=pos["y"]),
            near=distance(state, actor, c.traveller) <= 2,
            waiting=now(state) < c.hold_until,
            outcome=c.outcome,
        )
        if c.stage == "crossing":
            info["mustering"] = distance(state, c.traveller, c.checkpoint) == 0
    if "scout" in c.deeds.get(actor, ()) and info.get("stage") in ("outbound", "standoff"):
        info["scouted"] = "An armed group blocks the crossing. They want the traveller."
    opts = [
        DecisionAction(action=PREFIX + ACTIONS[k], command_type=ACT, parameters={"step": k})
        for k in allowed(c, state, actor, visible)
    ]
    if (
        c.stage == "standoff"
        and actor in present(state, c)
        and c.challenger in visible
        and distance(state, actor, c.challenger) <= 1
        and capable(body(state, c.challenger))
    ):
        opts.append(
            DecisionAction(
                action=PREFIX + "Strike the challenger",
                command_type="tabletop.combat.attack",
                parameters={"target_id": str(c.challenger)},
            )
        )
    return info, tuple(opts)


def act(p: CommandProposal, state: BranchState) -> CommandResult:
    c = current(state, p.run_id)
    a = p.embodied_entity_id
    step = Action.model_validate(p.parameters).step
    if (
        not c
        or not a
        or step
        not in allowed(c, state, a, GridSpatialPerceptionResolver().visible_entities(state, a))
    ):
        raise ValueError("Escort action unavailable")
    deeds = {**c.deeds, a: (*c.deeds.get(a, ()), step)}
    c = c.model_copy(update=dict(deeds=deeds, revision=c.revision + 1))
    summary = {
        "join": "Joined the escort.",
        "decline": "Declined the escort.",
        "scout": "Scouted an armed roadblock at the crossing.",
        "guard": "Took a protective position beside the traveller.",
        "assist": "Prepared to assist another escort.",
        "hold": "Asked the traveller to wait for the others.",
        "rally": "Regrouped with the traveller for the last leg.",
        "withdraw": "Proposed withdrawing to the meeting place.",
        "yield": "Voted to surrender.",
    }.get(step, "")
    if step == "hold":
        c = c.model_copy(update=dict(hold_until=now(state) + 12))
    if step == "decline" and len(c.members("decline")) == len(c.company):
        c = c.model_copy(update=dict(stage="declined"))
    if step in ("withdraw", "yield") and len(c.members(step)) * 2 > len(c.members("join")):
        retreat = step == "withdraw"
        c = c.model_copy(update=dict(stage="returning" if retreat else "surrendered", outcome=step))
        summary += " The company agreed to withdraw." if retreat else " The company surrendered."
    if step in ("divert", "negotiate", "slip"):
        if p.seed is None:
            raise ValueError("Missing check seed")
        skill: Literal["charisma", "dexterity"] = "dexterity" if step == "slip" else "charisma"
        helped = any(b != a for b in present(state, c, "assist"))
        dc = 12 - 2 * bool(present(state, c, "guard")) - 2 * bool(present(state, c, "scout"))
        check = roll(random.Random(p.seed), body(state, a), Test(ability=skill), assisted=helped)
        method = {"negotiate": "Negotiation", "divert": "Distraction", "slip": "Evasion"}[step]
        summary = f"{method} · d20 {list(check.dice)}, total {check.total} vs {dc}."
        if check.total >= dc:
            summary += " The traveller has safe passage."
            c = c.model_copy(update=dict(stage="crossing", outcome=step))
        else:
            failed = c.failed + 1
            lost = failed >= 3 + bool(present(state, c, "guard"))
            summary += " The traveller was taken." if lost else " The road is still blocked."
            c = c.model_copy(update=dict(failed=failed, stage="lost" if lost else "standoff"))
    return change(c, summary)


def guide(p: CommandProposal, state: BranchState) -> CommandResult:
    c = current(state, p.run_id)
    if (
        not c
        or p.embodied_entity_id != c.traveller
        or c.stage in ENDED
        or Guide.model_validate(p.parameters).revision != c.revision
    ):
        raise ValueError("Escort changed")
    c = c.model_copy(update=dict(revision=c.revision + 1))
    if not capable(body(state, c.traveller)):
        return change(
            c.model_copy(update=dict(stage="lost")), "The traveller can no longer continue."
        )
    if c.stage == "standoff":
        if capable(body(state, c.challenger)):
            raise ValueError("Road is still blocked")
        return change(
            c.model_copy(update=dict(stage="crossing", outcome="combat")), "The road is clear."
        )
    nearby = present(state, c)
    if not nearby or now(state) < c.hold_until:
        raise ValueError("Wait for an escort")
    if (
        c.stage == "crossing"
        and distance(state, c.traveller, c.checkpoint) == 0
        and not present(state, c, "rally")
    ):
        raise ValueError("Await regrouping")
    start = point(state, c.traveller)
    goal = point(state, c.target)
    before = distance(state, c.traveller, c.target)
    if before <= 0 or before >= 1000000:
        raise ValueError("Invalid leg")
    dx = goal["x"] - start["x"]
    dy = goal["y"] - start["y"]
    move = move_entity(
        state, c.traveller, MoveRequest(dx=(dx > 0) - (dx < 0), dy=0 if dx else (dy > 0) - (dy < 0))
    )
    summary = "Travelled with the escort."
    if before == 1:
        stage = {"outbound": "standoff", "crossing": "safe", "returning": "withdrawn"}[c.stage]
        c = c.model_copy(update=dict(stage=stage))
        summary = {
            "standoff": "An armed group blocks the crossing and demands the traveller.",
            "safe": "Reached the destination under escort.",
            "withdrawn": "Retreated safely to the meeting place.",
        }[stage]
    return change(c, summary, move)


def emission(proposal, result, before, after) -> EventEmission:
    return EventEmission(
        anchor=SpatialAnchor(entity_id=proposal.embodied_entity_id, phase="AFTER"),
        modalities=(SensoryModality.SIGHT,),
        max_range=3,
        allowed_payload_fields=("summary",),
        reason_codes=("convoy.interaction",),
    )


def command_definitions() -> tuple[CommandDefinition, ...]:
    return tuple(
        CommandDefinition(
            command_type=kind,
            handler=handler,
            request_model=model,
            result_model=Receipt,
            required_capabilities=frozenset(
                {"action.propose", "entity.act"}
                if kind == ACT
                else {"action.propose", "entity.control", "world.read.all"}
            ),
            allowed_branch_kinds=frozenset({BranchKind.CANONICAL, BranchKind.TRIAL}),
            requires_controlled_entity=kind != OPEN,
            uses_randomness=kind == ACT,
            emission_builder=emission if kind != OPEN else None,
        )
        for kind, handler, model in (
            (OPEN, open_contract, Offer),
            (ACT, act, Action),
            (GUIDE, guide, Guide),
        )
    )
