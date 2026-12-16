"""A single, run-bound harbor job. All cargo and payment changes are kernel receipts."""

from __future__ import annotations

from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from cognition.engine import DecisionAction
from domains.tabletop.campaign.setup import (
    DEFINITION,
    ZONES,
    Placement,
    placement_deltas,
    validate_destinations,
)
from domains.tabletop.economy import body, contact
from domains.tabletop.rules import capable
from kernel.command_bus import CommandDefinition
from kernel.contracts import BranchKind, CommandProposal, CommandResult, StateDelta
from kernel.perception_contracts import EventEmission, SensoryModality, SpatialAnchor
from kernel.state import BranchState

SHIPMENT = "tabletop.harbor_shipment"
ACT = "tabletop.shipment.act"
OPEN = "tabletop.shipment.open"
CRATES = 3
NOTICE = (
    "Mira's lantern oil never arrived at Last Lantern Hearth. Last seen on East Causeway. "
    "One gold piece for a delivery, supper for helpers, extra provisions for all intact crates."
)
WITNESS = (
    "Rusk saw a damaged cart. The driver was struggling with a wheel and intended to stop "
    "near East Culvert. No arrival was reported."
)
FIND = (
    "A broken wheel, spilled oil, loose packing and an abandoned cart. Scavengers have "
    "disturbed the sheltered cargo. The driver's note says they went for help."
)


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Offer(Strict):
    mira: UUID
    rusk: UUID
    culvert: UUID
    company: tuple[UUID, ...] = Field(min_length=1, max_length=32)
    opening_campaign: UUID | None = None


class Job(Offer):
    run: UUID
    volunteers: tuple[UUID, ...] = ()
    interviewed: tuple[UUID, ...] = ()
    inspected: tuple[UUID, ...] = ()
    helpers: tuple[UUID, ...] = ()
    brace: UUID | None = None
    approach: str = ""
    repaired: bool = False
    loads: dict[UUID, int] = Field(default_factory=dict)
    porters: tuple[UUID, ...] = ()
    delivered: int = 0
    paid: bool = False
    paid_to: UUID | None = None
    lit: bool = False
    supper_for: tuple[UUID, ...] = ()
    provisions_for: tuple[UUID, ...] = ()

    @property
    def remaining(self) -> int:
        return CRATES - self.delivered - sum(self.loads.values())


class Act(Strict):
    step: Literal[
        "volunteer",
        "ask",
        "inspect",
        "bargain",
        "divert",
        "guard",
        "brace",
        "repair",
        "carry",
        "cart",
        "deliver",
        "settle",
    ]


class Result(Strict):
    summary: str


LABELS = {
    "volunteer": "Join the search and meet at East Causeway",
    "ask": "Ask Rusk about the oil cart",
    "inspect": "Search the shelter at East Culvert",
    "bargain": "Negotiate safe passage with the scavengers",
    "divert": "Distract the scavengers away from the crates",
    "guard": "Stand watch and warn the scavengers away",
    "brace": "Hold the cart steady for a companion",
    "repair": "Refit the wheel while a companion braces the cart",
    "carry": "Carry one intact crate by hand",
    "cart": "Load the remaining crates on the repaired cart",
    "deliver": "Hand the recovered oil to Mira",
    "settle": "Accept partial payment and leave the rest",
}


def current(state: BranchState, run: UUID) -> Job | None:
    raw = state.projections.get(SHIPMENT, {}).get(str(run))
    return Job.model_validate(raw) if raw and raw["run"] == str(run) else None


def change(job: Job, summary: str, *changes: StateDelta) -> CommandResult:
    return CommandResult(
        result={"summary": summary},
        deltas=(
            StateDelta(
                projection=SHIPMENT,
                entity_id=job.run,
                operation="SET",
                values=job.model_dump(mode="json"),
            ),
            *changes,
        ),
        domain_tags=("tabletop", "shipment"),
    )


def funds(actor: UUID, amount: int) -> StateDelta:
    return StateDelta(
        projection="tabletop.entities", operation="MERGE", entity_id=actor, values={"gold": amount}
    )


def post(proposal: CommandProposal, state: BranchState) -> CommandResult:
    offer = Offer.model_validate(proposal.parameters)
    ids = (offer.mira, offer.rusk, offer.culvert, *offer.company)
    if len(set(ids)) != len(ids) or current(state, proposal.run_id):
        raise ValueError("Shipment already posted or invalid company.")
    for person in ids:
        body(state, person)
    mira = body(state, offer.mira)
    gold = int(mira.get("gold", 0))
    if gold < 1 or not capable(mira):
        raise ValueError("Reward unavailable.")
    staging: list[StateDelta] = []
    if offer.opening_campaign:
        campaign = state.projections.get(DEFINITION, {}).get("singleton", {})
        if (
            proposal.input_origin != "OPERATOR"
            or proposal.embodied_entity_id
            or campaign.get("campaign_id") != str(offer.opening_campaign)
        ):
            raise ValueError("Only the installed campaign opening is available.")
        places = tuple(Placement.model_validate(row) for row in campaign["placements"])
        if {p.entity_id for p in places} != set(offer.company):
            raise ValueError("Opening company changed.")
        validate_destinations(places, set(state.projections.get(ZONES, {})), state)
        for place in places:
            if not capable(body(state, place.entity_id)):
                raise ValueError("A traveller is unavailable.")
            staging.extend(placement_deltas(place, state))
    return change(
        Job(**offer.model_dump(), run=proposal.run_id),
        NOTICE,
        funds(offer.mira, gold - 1),
        *staging,
    )


def near(state: BranchState, actor: UUID, other: UUID) -> bool:
    try:
        contact(state, actor, other)
    except ValueError:
        return False
    return True


def site(state: BranchState, actor: UUID, job: Job) -> bool:
    positions = state.projections.get("tabletop.spatial.positions", {})
    target = positions.get(str(job.culvert))
    here = positions.get(str(actor))
    return bool(
        here and target and all(here.get(k) == target.get(k) for k in ("zone_id", "x", "y", "z"))
    )


def options(state: BranchState, job: Job, actor: UUID) -> list[str]:
    if actor not in job.company or job.paid or not capable(body(state, actor)):
        return []
    steps = []
    if actor not in job.volunteers:
        steps.append("volunteer")
    if actor not in job.interviewed and near(state, actor, job.rusk):
        steps.append("ask")
    if near(state, actor, job.mira):
        if actor in job.loads:
            steps.append("deliver")
        elif job.delivered and not job.loads and actor in job.helpers:
            steps.append("settle")
    if site(state, actor, job) and job.remaining and actor not in job.loads:
        if actor not in job.inspected:
            steps.append("inspect")
        elif not job.approach:
            steps.extend(["bargain", "divert", "guard"])
        else:
            if job.repaired:
                steps.append("cart")
            elif (
                not job.brace
                or not site(state, job.brace, job)
                or not capable(body(state, job.brace))
            ):
                steps.append("brace")
            elif actor != job.brace and near(state, actor, job.brace):
                steps.append("repair")
            if actor not in job.porters:
                steps.append("carry")
    return steps


def menu(
    state: BranchState, run: UUID, actor: UUID
) -> tuple[dict[str, Any], tuple[DecisionAction, ...]]:
    job = current(state, run)
    if not job or actor not in job.company or job.paid:
        return {}, ()
    # A public notice, private first-hand discoveries and contacts in reach.
    info: dict[str, Any] = {
        "notice": NOTICE,
        "volunteered": actor in job.volunteers,
        "carrying": job.loads.get(actor, 0),
        "returned": actor in job.porters and actor not in job.loads,
    }
    if actor in job.interviewed:
        info["witness"] = WITNESS
    if actor in job.inspected:
        info["discovery"] = FIND
        if site(state, actor, job):
            info.update(
                crates_here=job.remaining,
                scavengers=job.approach or "present",
                cart_repaired=job.repaired,
                holding_cart=actor == job.brace,
            )
    elif site(state, actor, job) and not job.remaining:
        info["crates_here"] = 0
    if near(state, actor, job.mira):
        info["at_hearth"] = job.delivered
    info["companions_in_reach"] = [
        body(state, p).get("name", "companion")
        for p in job.volunteers
        if p != actor and near(state, actor, p)
    ]
    return info, tuple(
        DecisionAction(action="Shipment · " + LABELS[k], command_type=ACT, parameters={"step": k})
        for k in options(state, job, actor)
    )


def act(proposal: CommandProposal, state: BranchState) -> CommandResult:
    step = Act.model_validate(proposal.parameters).step
    job = current(state, proposal.run_id)
    actor = proposal.embodied_entity_id
    if not actor or not job or step not in options(state, job, actor):
        raise ValueError("Shipment action unavailable.")
    updates: dict[str, Any] = {}
    deltas = []
    if step == "volunteer":
        updates["volunteers"] = (*job.volunteers, actor)
        summary = "Volunteered to search together from East Causeway."
    elif step == "ask":
        updates["interviewed"] = (*job.interviewed, actor)
        summary = WITNESS
    elif step == "inspect":
        updates["inspected"] = (*job.inspected, actor)
        summary = FIND + f" {job.remaining} intact crates remain."
    elif step in ("bargain", "divert", "guard"):
        updates["approach"] = step
        summary = {
            "bargain": "Negotiated for the return of the intact cargo.",
            "divert": "Drew the scavengers away from the oil.",
            "guard": "Warned the scavengers off the crates.",
        }[step]
    elif step == "brace":
        updates["brace"] = actor
        summary = "Braced the cart for a companion to refit the wheel."
    elif step == "repair":
        updates.update(repaired=True, brace=None)
        summary = "Refitted the broken wheel with a companion holding the cart."
    elif step in ("carry", "cart"):
        count = job.remaining if step == "cart" else 1
        updates["loads"] = {**job.loads, actor: count}
        updates["porters"] = (*job.porters, actor)
        if actor == job.brace:
            updates["brace"] = None
        summary = f"Loaded {count} intact crate(s) " + (
            "on the repaired cart." if step == "cart" else "by hand."
        )
    else:
        delivered = job.delivered + job.loads.get(actor, 0)
        updates.update(
            delivered=delivered, loads={p: n for p, n in job.loads.items() if p != actor}
        )
        summary = f"Mira received {delivered} of {CRATES} intact crates so far."
        if delivered == CRATES or step == "settle":
            updates.update(
                paid=True,
                paid_to=actor,
                lit=True,
                brace=None,
                supper_for=job.helpers,
                provisions_for=job.helpers if delivered == CRATES else (),
            )
            deltas.append(funds(actor, int(body(state, actor).get("gold", 0)) + 1))
            summary = (
                f"Mira received {delivered} of {CRATES} intact crates, paid one gold to the "
                "company's representative, lit the hearth lanterns and offered supper."
            )
            if delivered == CRATES:
                summary += " Full recovery earned extra provisions."
    if step not in ("volunteer", "settle") and actor not in job.helpers:
        updates["helpers"] = (*job.helpers, actor)
    return change(job.model_copy(update=updates), summary, *deltas)


def emission(proposal, result, before, after) -> EventEmission:
    return EventEmission(
        anchor=SpatialAnchor(entity_id=proposal.embodied_entity_id, phase="AFTER"),
        modalities=(SensoryModality.SIGHT,),
        max_range=2,
        allowed_payload_fields=("summary",),
        reason_codes=("shipment.interaction",),
    )


def command_definitions() -> tuple[CommandDefinition, ...]:
    return tuple(
        CommandDefinition(
            command_type=kind,
            handler=handler,
            request_model=request,
            required_capabilities=frozenset(
                {"action.propose", "entity.control", "world.read.all"}
                if kind == OPEN
                else {"action.propose", "entity.act"}
            ),
            allowed_branch_kinds=frozenset({BranchKind.CANONICAL, BranchKind.TRIAL}),
            requires_controlled_entity=kind == ACT,
            emission_builder=emission if kind == ACT else None,
            result_model=Result,
        )
        for kind, handler, request in ((OPEN, post, Offer), (ACT, act, Act))
    )
