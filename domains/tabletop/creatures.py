"""Private, branch-local creature relationships. The existing entity is the only body."""

from __future__ import annotations

from typing import TYPE_CHECKING, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from domains.tabletop.parties import party_contact
from domains.tabletop.rules import capable, dead
from domains.tabletop.spatial.perception import GridSpatialPerceptionResolver
from kernel.command_bus import CommandDefinition, CommandHandler
from kernel.contracts import BranchKind, CommandProposal, CommandResult, StateDelta
from kernel.errors import ActionTargetUnavailable
from kernel.event_factory import stable_event_id
from kernel.perception_contracts import EventEmission, SensoryModality, SpatialAnchor
from kernel.state import BranchState

if TYPE_CHECKING:
    from domains.tabletop.spatial import CreatureStep

CREATURES = "tabletop.creatures"
BODIES = "tabletop.entities"
PREFIX = "tabletop.creature."
Link = Literal["HANDLER", "RIDER", "SUMMONER", "MAGIC", "CARETAKER", "TRAVEL"]
Instruction = Literal["FOLLOW", "STAY", "ROAM"]
MAX_CONTACTS = 64


class Strict(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Target(Strict):
    target_id: UUID


class Traits(Strict):
    intelligence: Literal["INSTINCTIVE", "REASONING"] = "INSTINCTIVE"
    temperament: Literal["TIMID", "STEADY", "BOLD"] = "STEADY"
    instinct: Literal["EXPLORE", "SOCIAL", "SHELTER"] = "SOCIAL"
    training: tuple[Instruction, ...] = Field(default=(), max_length=3)


class Configure(Target, Traits):
    owner_id: UUID | None = None


class LinkRequest(Target):
    person_id: UUID
    kind: Link
    grant: bool = Field(strict=True)


class Ownership(Target):
    action: Literal["ABANDON", "OFFER", "ADOPT", "CANCEL"]
    successor_id: UUID | None = None


class RequestOrder(Target):
    instruction: Instruction


class Answer(Strict):
    order_id: UUID
    accept: bool = Field(strict=True)


class Wait(Strict):
    pass


class Bond(Strict):
    trust: int = Field(default=0, ge=0, le=100)
    loyalty: int = Field(default=0, ge=0, le=100)
    meals: int = Field(default=0, ge=0)
    last_care: UUID | None = None
    last_answer: Literal["ACCEPTED", "REFUSED"] | None = None


class Order(Strict):
    order_id: UUID
    run_id: UUID
    issuer_id: UUID
    instruction: Instruction
    expires: int
    accepted: bool = False


class Creature(Traits):
    owner_id: UUID | None = None
    offered_to: UUID | None = None
    links: dict[UUID, tuple[Link, ...]] = Field(default_factory=dict)
    bonds: dict[UUID, Bond] = Field(default_factory=dict)
    order: Order | None = None
    next_meal_check: int


class Result(Strict):
    kind: str
    summary: str
    order_id: UUID | None = Field(default=None, exclude_if=lambda v: v is None)


def clock(state: BranchState, run: UUID) -> int:
    row = state.projections.get("tabletop.clock", {}).get("singleton")
    if not row or row["run_id"] != str(run):
        raise ValueError("Configure the current run's clock first.")
    return int(row["seconds"])


def body(state: BranchState, who: UUID) -> dict:
    row = state.projections.get(BODIES, {}).get(str(who))
    if not row or dead(row):
        raise ValueError("Living participant required.")
    return row


def read(state: BranchState, who: UUID) -> Creature:
    raw = state.projections.get(CREATURES, {}).get(str(who))
    if not raw:
        raise ValueError("Creature unavailable.")
    return Creature.model_validate(raw)


def save(who: UUID, row: Creature) -> StateDelta:
    if len(set(row.links) | set(row.bonds)) > MAX_CONTACTS:
        raise ValueError("Creature contact limit reached.")
    return StateDelta(
        projection=CREATURES, entity_id=who, operation="SET", values=row.model_dump(mode="json")
    )


def recorded(
    who: UUID,
    row: Creature,
    kind: str,
    summary: str,
    *deltas: StateDelta,
    order_id: UUID | None = None,
) -> CommandResult:
    return CommandResult(
        result=Result(kind=kind, summary=summary, order_id=order_id).model_dump(mode="json"),
        deltas=(save(who, row), *deltas),
        domain_tags=("tabletop", "creature", kind.lower()),
    )


def configure(p: CommandProposal, state: BranchState) -> CommandResult:
    req = Configure.model_validate(p.parameters)
    key = str(req.target_id)
    now = clock(state, p.run_id)
    rows = state.projections.get(CREATURES, {})
    target = body(state, req.target_id)
    if (
        key in rows
        or len(rows) >= 64
        or target.get("entity_type") not in {"CREATURE", "NPC"}
        or not capable(target)
    ):
        raise ValueError("Use an unconfigured, capable NPC or creature body.")
    if req.owner_id:
        body(state, req.owner_id)
        if req.owner_id == req.target_id:
            raise ValueError("A creature cannot own itself.")
    row = Creature(**req.model_dump(exclude={"target_id"}), next_meal_check=now + 60)
    return recorded(req.target_id, row, "CONFIGURED", "Registered the existing creature.")


def link(p: CommandProposal, state: BranchState) -> CommandResult:
    req = LinkRequest.model_validate(p.parameters)
    row = read(state, req.target_id)
    if req.person_id == req.target_id:
        raise ValueError("Links need distinct participants.")
    if req.grant:
        body(state, req.target_id)
        body(state, req.person_id)
    links = dict(row.links)
    kinds = set(links.get(req.person_id, ()))
    if req.grant == (req.kind in kinds):
        raise ValueError("Link already in requested state.")
    if req.grant:
        kinds.add(req.kind)
    else:
        kinds.remove(req.kind)
    if kinds:
        links[req.person_id] = tuple(sorted(kinds))
    else:
        links.pop(req.person_id)
    order = row.order
    if order and "HANDLER" not in links.get(order.issuer_id, ()):
        order = None
    return recorded(
        req.target_id,
        row.model_copy(update={"links": links, "order": order}),
        "LINKED" if req.grant else "UNLINKED",
        "Updated one creature relationship.",
    )


def participant(p: CommandProposal) -> UUID:
    if not p.embodied_entity_id:
        raise ValueError("A controlled body is required.")
    return p.embodied_entity_id


def ownership(p: CommandProposal, state: BranchState) -> CommandResult:
    req = Ownership.model_validate(p.parameters)
    person = participant(p)
    if (req.action == "OFFER") != (req.successor_id is not None):
        raise ValueError("Only an offer names a successor.")
    row = read(state, req.target_id)
    body(state, req.target_id)
    if req.action == "ADOPT":
        party_contact(state, person, req.target_id)
        if row.owner_id:
            if row.offered_to != person:
                raise ValueError("Ownership unavailable.")
            party_contact(state, person, row.owner_id)
        elif row.bonds.get(person, Bond()).trust < 20:
            raise ValueError("Adoption requires an established bond.")
        row = row.model_copy(update={"owner_id": person, "offered_to": None})
    elif row.owner_id != person:
        raise ValueError("Only the current owner can do that.")
    elif req.action == "ABANDON":
        row = row.model_copy(update={"owner_id": None, "offered_to": None})
    elif req.action == "OFFER":
        assert req.successor_id
        if req.successor_id in {person, req.target_id} or row.offered_to:
            raise ValueError("Ownership offer unavailable.")
        party_contact(state, person, req.target_id)
        party_contact(state, person, req.successor_id)
        row = row.model_copy(update={"offered_to": req.successor_id})
    else:
        if not row.offered_to:
            raise ValueError("No pending offer.")
        row = row.model_copy(update={"offered_to": None})
    return recorded(req.target_id, row, req.action, "Updated the ownership arrangement.")


def care(p: CommandProposal, state: BranchState) -> CommandResult:
    person = participant(p)
    target = Target.model_validate(p.parameters).target_id
    party_contact(state, person, target)
    row = read(state, target)
    food = dict(body(state, person).get("inventory", {}))
    animal = body(state, target)
    hunger = int(animal.get("hunger", 0))
    if int(food.get("food", 0)) <= 0 or hunger <= 0:
        raise ValueError("Feeding requires food and a hungry creature.")
    food["food"] = int(food["food"]) - 1
    old = row.bonds.get(person, Bond())
    bond = old.model_copy(
        update={
            "trust": min(100, old.trust + 20),
            "loyalty": min(100, old.loyalty + 10),
            "meals": old.meals + 1,
            "last_care": stable_event_id(p),
        }
    )
    return recorded(
        target,
        row.model_copy(update={"bonds": {**row.bonds, person: bond}}),
        "FED",
        "Offered a meal to the creature.",
        StateDelta(
            projection=BODIES, entity_id=person, operation="MERGE", values={"inventory": food}
        ),
        StateDelta(
            projection=BODIES,
            entity_id=target,
            operation="MERGE",
            values={
                "hunger": max(0, hunger - 14400),
                "meals_eaten": int(animal.get("meals_eaten", 0)) + 1,
            },
        ),
    )


def order_emission(
    p: CommandProposal, result: CommandResult, before: BranchState, after: BranchState
) -> EventEmission:
    return EventEmission(
        anchor=SpatialAnchor(entity_id=participant(p), phase="BEFORE"),
        modalities=(SensoryModality.SOUND,),
        max_range=3,
        allowed_payload_fields=("summary",),
        reason_codes=("creature.audible_request",),
    )


def request_order(p: CommandProposal, state: BranchState) -> CommandResult:
    req = RequestOrder.model_validate(p.parameters)
    issuer = participant(p)
    party_contact(state, issuer, req.target_id)
    row = read(state, req.target_id)
    now = clock(state, p.run_id)
    if "HANDLER" not in row.links.get(issuer, ()):
        raise ValueError("This body has no permission to issue orders.")
    if (
        row.order
        and not row.order.accepted
        and row.order.expires > now
        and row.order.run_id == p.run_id
    ):
        raise ValueError("An order is awaiting a decision.")
    order = Order(
        order_id=stable_event_id(p),
        run_id=p.run_id,
        issuer_id=issuer,
        instruction=req.instruction,
        expires=now + 120,
    )
    result = recorded(
        req.target_id,
        row.model_copy(update={"order": order}),
        "ASKED",
        f"Asked a creature to {req.instruction.lower()}.",
        order_id=order.order_id,
    )
    audience = GridSpatialPerceptionResolver().resolve(
        event_id=order.order_id,
        proposal=p,
        emission=order_emission(p, result, state, state),
        before=state,
        after=state,
    )
    if not any(
        g.observer_entity_id == req.target_id and SensoryModality.SOUND in g.modalities
        for g in audience.perceptions
    ):
        raise ValueError("Order did not reach the creature.")
    return result


def answer(p: CommandProposal, state: BranchState) -> CommandResult:
    req = Answer.model_validate(p.parameters)
    who = participant(p)
    row = read(state, who)
    order = row.order
    if (
        not order
        or order.order_id != req.order_id
        or order.accepted
        or order.run_id != p.run_id
        or order.expires <= clock(state, p.run_id)
        or "HANDLER" not in row.links.get(order.issuer_id, ())
    ):
        raise ValueError("Order is no longer pending.")
    body(state, order.issuer_id)
    kind: Literal["ACCEPTED", "REFUSED"] = "ACCEPTED" if req.accept else "REFUSED"
    bond = row.bonds.get(order.issuer_id, Bond()).model_copy(update={"last_answer": kind})
    updated = row.model_copy(
        update={
            "order": order.model_copy(update={"accepted": True}) if req.accept else None,
            "bonds": {**row.bonds, order.issuer_id: bond},
        }
    )
    return recorded(
        who,
        updated,
        kind,
        "The creature accepted." if req.accept else "The creature refused.",
        order_id=req.order_id,
    )


def validate_step(state: BranchState, p: CommandProposal, step: CreatureStep) -> None:
    """Reject obsolete movement after a revocation or loss of sight."""
    who = participant(p)
    row = read(state, who)
    order = row.order
    if (order.order_id if order else None) != step.order_id or (
        order
        and (
            not order.accepted
            or order.run_id != p.run_id
            or order.expires <= clock(state, p.run_id)
        )
    ):
        raise ActionTargetUnavailable("Creature order changed.")
    other = step.companion_id
    if other is None:
        return
    following = (
        (order.issuer_id == other and order.instruction == "FOLLOW")
        if order
        else "TRAVEL" in row.links.get(other, ())
    )
    if (
        not following
        or GridSpatialPerceptionResolver().visible_entities(state, who).get(other, 0) < 0.5
    ):
        raise ActionTargetUnavailable("Companion unavailable.")
    position = state.projections.get("tabletop.spatial.positions", {}).get(
        str(other), body(state, other)
    )
    at = step.expected_companion_position
    if not at or (at.zone_id, at.x, at.y, at.z) != (
        str(position.get("zone_id", "world")),
        position.get("x"),
        position.get("y"),
        position.get("z", 0),
    ):
        raise ActionTargetUnavailable("Companion has moved.")


def wait(p: CommandProposal, state: BranchState) -> CommandResult:
    who = participant(p)
    read(state, who)
    return CommandResult(
        result={"kind": "WAITED", "summary": "The creature stayed in place."},
        domain_tags=("tabletop", "creature", "waited"),
    )


def advance_creatures(state: BranchState, until: int) -> None:
    """Advance only the clock handler's working copy. Resident routines own their needs."""
    from domains.tabletop.action_time import wait_seconds

    run = state.projections["tabletop.clock"]["singleton"]["run_id"]
    for key, row in sorted(state.projections.get(CREATURES, {}).items()):
        order = row["order"]
        if order and (order["expires"] <= until or order["run_id"] != run):
            row["order"] = None
        if row["next_meal_check"] > until:
            continue
        animal = state.projections.get(BODIES, {}).get(key, {})
        first = row["next_meal_check"]
        row["next_meal_check"] += 60 * ((until - first) // 60 + 1)
        if not capable(animal) or state.projections.get("tabletop.routines", {}).get(key, {}).get(
            "enabled"
        ):
            continue
        active = state.projections.get("tabletop.activities", {}).get(key, {})
        if active.get("status") in {"RUNNING", "WAITING"}:
            continue
        who = UUID(key)
        for at in range(first, until + 1, 60):
            animal["hunger"] = int(animal.get("hunger", 0)) + 60
            animal["fatigue"] = int(animal.get("fatigue", 0)) + 60
            if wait_seconds(state, who, at_seconds=at):
                continue
            stock = animal.get("inventory", {})
            if animal["hunger"] >= 14400 and int(stock.get("food", 0)) > 0:
                stock["food"] = int(stock["food"]) - 1
                animal["hunger"] -= 14400
                animal["meals_eaten"] = int(animal.get("meals_eaten", 0)) + 1
            elif animal["fatigue"] >= 3600:
                animal["fatigue"] -= 120


def with_creature_deaths(handler: CommandHandler) -> CommandHandler:
    """Break live ties on actual death, including clock deaths. Keep memories and gear."""

    def execute(proposal: CommandProposal, state: BranchState) -> CommandResult:
        result = handler(proposal, state)
        if not result.accepted or not state.projections.get(CREATURES):
            return result
        changed = {
            d.entity_id
            for d in result.deltas
            if d.projection == BODIES
            and d.entity_id
            and (d.operation == "DELETE" or dead(d.values))
        }
        if not changed:
            return result
        after = state.working_copy()
        for delta in result.deltas:
            after.apply(delta)
        bodies = after.projections.get(BODIES, {})
        gone = {k for k in changed if str(k) not in bodies or dead(bodies[str(k)])}
        extra = []
        for key, raw in sorted(after.projections.get(CREATURES, {}).items()):
            who = UUID(key)
            row = Creature.model_validate(raw)
            owner = None if who in gone or row.owner_id in gone else row.owner_id
            updated = row.model_copy(
                update={
                    "owner_id": owner,
                    "offered_to": row.offered_to if owner and row.offered_to not in gone else None,
                    "links": {
                        k: v for k, v in row.links.items() if k not in gone and who not in gone
                    },
                    "order": row.order
                    if row.order and row.order.issuer_id not in gone and who not in gone
                    else None,
                }
            )
            if updated != row:
                extra.append(save(who, updated))
        return result.model_copy(update={"deltas": (*result.deltas, *extra)}) if extra else result

    return execute


def command_definitions() -> tuple[CommandDefinition, ...]:
    entries: tuple[tuple[str, type[Strict], CommandHandler], ...] = (
        ("configure", Configure, configure),
        ("link", LinkRequest, link),
        ("ownership", Ownership, ownership),
        ("care", Target, care),
        ("order", RequestOrder, request_order),
        ("answer", Answer, answer),
        ("wait", Wait, wait),
    )
    return tuple(
        CommandDefinition(
            command_type=PREFIX + name,
            required_capabilities=frozenset(
                {"action.propose", "entity.act" if controlled else "entity.control"}
            ),
            allowed_branch_kinds=frozenset({BranchKind.CANONICAL, BranchKind.TRIAL}),
            handler=handler,
            request_model=model,
            result_model=Result,
            requires_controlled_entity=controlled,
            emission_builder=order_emission if name == "order" else None,
        )
        for name, model, handler in entries
        for controlled in (name not in {"configure", "link"},)
    )
