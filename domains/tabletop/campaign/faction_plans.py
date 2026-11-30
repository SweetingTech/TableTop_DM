"""Faction leadership, limited local intelligence, and funded clock work."""

from __future__ import annotations

import uuid
from typing import Annotated, Literal

from pydantic import Field

from domains.tabletop.action_time import wait_seconds
from domains.tabletop.campaign.setup import (
    DEFINITION,
    ENTITIES,
    POSITIONS,
    ZONES,
    Amount,
    Faction,
    Label,
    SetupModel,
    Stock,
    WorldDefinition,
    Zone,
)
from domains.tabletop.rules import capable
from kernel.command_bus import CommandDefinition
from kernel.contracts import BranchKind, CommandProposal, CommandResult, StateDelta
from kernel.errors import AuthorizationDenied
from kernel.state import BranchState

FACTIONS = "tabletop.campaign.factions"
PLANS = "tabletop.campaign.faction_plans"
STOCKS = "tabletop.campaign.location_stocks"
CONFIGURE = "tabletop.faction.configure"
SCHEDULE = "tabletop.faction.schedule"

PlanKind = Literal["SCOUT", "GATHER"]
COST = {"SCOUT": 1, "GATHER": 2}


class Intelligence(SetupModel):
    seconds: int
    units: int


class FactionState(SetupModel):
    revision: int = 1
    faction: Faction
    intelligence: dict[uuid.UUID, dict[str, Intelligence]] = Field(default_factory=dict)


class ConfigureFaction(SetupModel):
    expected_revision: Annotated[int, Field(strict=True, ge=0)]
    faction_id: Label
    name: Label
    members: tuple[uuid.UUID, ...] = Field(max_length=64)
    leader_id: uuid.UUID | None = None
    territory: tuple[Zone, ...] = Field(max_length=32)
    goals: tuple[Label, ...] = Field(max_length=16)
    starting_gold: Amount | None = None
    starting_resources: Stock | None = None


class FactionVersion(SetupModel):
    faction_id: str
    revision: int


class SchedulePlan(SetupModel):
    faction_id: Label
    kind: PlanKind
    location_id: uuid.UUID
    item: Label
    due_seconds: Annotated[int, Field(strict=True, ge=1)]


class FactionPlan(SchedulePlan):
    plan_id: uuid.UUID
    leader_id: uuid.UUID


class PlanReceipt(SetupModel):
    plan_id: uuid.UUID


class FactionOutcome(SetupModel):
    plan_id: uuid.UUID
    faction_id: str
    seconds: int
    status: Literal["SCOUTED", "GATHERED", "UNAVAILABLE", "UNFUNDED", "STALE_INTELLIGENCE"]


def read_factions(state: BranchState) -> dict[str, FactionState]:
    current = state.projections.get(FACTIONS, {}).get("singleton")
    if current is not None:
        return {key: FactionState.model_validate(row) for key, row in current.items()}
    raw = state.projections.get(DEFINITION, {}).get("singleton")
    if not raw:
        return {}
    return {
        faction.faction_id: FactionState(faction=faction)
        for faction in WorldDefinition.model_validate(raw).factions
    }


def faction_rows(factions: dict[str, FactionState]) -> dict:
    return {key: row.model_dump(mode="json") for key, row in factions.items()}


def configure_faction(proposal: CommandProposal, state: BranchState) -> CommandResult:
    if proposal.input_origin != "OPERATOR" or proposal.embodied_entity_id is not None:
        raise AuthorizationDenied("faction configuration requires operator authority")
    if not state.projections.get(DEFINITION):
        raise ValueError("install a campaign definition first")
    request = ConfigureFaction.model_validate(proposal.parameters)
    factions = read_factions(state)
    current = factions.get(request.faction_id)
    revision = current.revision if current is not None else 0
    if revision != request.expected_revision:
        raise ValueError("faction revision changed")
    if current is None and len(factions) >= 16:
        raise ValueError("campaign faction limit reached")
    if current and (request.starting_gold is not None or request.starting_resources is not None):
        raise ValueError("only a new faction may set starting resources")
    bodies = state.projections.get(ENTITIES, {})
    zones = {"world", *state.projections.get(ZONES, {})}
    if (
        len(set(request.members)) != len(request.members)
        or any(str(member) not in bodies for member in request.members)
        or (request.leader_id is not None and request.leader_id not in request.members)
        or any(str(zone) not in zones for zone in request.territory)
    ):
        raise ValueError("a faction has invalid members, leadership, or territory")
    previous = current.faction if current else None
    faction = Faction(
        **request.model_dump(exclude={"expected_revision", "starting_gold", "starting_resources"}),
        gold=previous.gold if previous is not None else request.starting_gold or 0,
        resources=previous.resources if previous is not None else request.starting_resources or {},
    )
    intel = {
        zone: row
        for zone, row in (current.intelligence if current else {}).items()
        if zone in faction.territory
    }
    factions[faction.faction_id] = FactionState(
        revision=revision + 1, faction=faction, intelligence=intel
    )
    return CommandResult(
        result=FactionVersion(faction_id=faction.faction_id, revision=revision + 1).model_dump(),
        deltas=(StateDelta(projection=FACTIONS, operation="SET", values=faction_rows(factions)),),
        domain_tags=("tabletop", "operator", "faction_configuration"),
    )


def schedule_plan(proposal: CommandProposal, state: BranchState) -> CommandResult:
    from domains.tabletop.world_time import read_clock

    request = SchedulePlan.model_validate(proposal.parameters)
    row = read_factions(state).get(request.faction_id)
    leader = proposal.embodied_entity_id
    if not row or leader is None or leader != row.faction.leader_id:
        raise AuthorizationDenied("only the controlled faction leader may schedule its work")
    clock = read_clock(state)
    if not clock or clock.run_id != proposal.run_id:
        raise ValueError("faction plans require a clock for this run")
    if not clock.seconds < request.due_seconds <= clock.seconds + 30 * 86_400:
        raise ValueError("faction work must be scheduled within the next thirty simulated days")
    if request.location_id not in row.faction.territory:
        raise ValueError("faction work requires controlled territory")
    if len(state.projections.get(PLANS, {})) >= 64:
        raise ValueError("pending faction plan limit reached")
    plan = FactionPlan(
        **request.model_dump(),
        leader_id=leader,
        plan_id=uuid.uuid5(
            proposal.run_id, f"faction-plan:{proposal.actor_id}:{proposal.idempotency_key}"
        ),
    )
    return CommandResult(
        result=PlanReceipt(plan_id=plan.plan_id).model_dump(mode="json"),
        deltas=(
            StateDelta(
                projection=PLANS,
                operation="SET",
                entity_id=plan.plan_id,
                values=plan.model_dump(mode="json"),
            ),
        ),
        domain_tags=("tabletop", "operator", "faction_schedule"),
    )


def boundaries(state: BranchState, start: int, stop: int) -> set[int]:
    return {
        plan["due_seconds"]
        for plan in state.projections.get(PLANS, {}).values()
        if start < plan["due_seconds"] <= stop
    }


def starting_stock(state: BranchState, location_id: uuid.UUID) -> dict[str, int]:
    current = state.projections.get(STOCKS, {}).get(str(location_id))
    if current is not None:
        return dict(current["resources"])
    raw = state.projections[DEFINITION]["singleton"]
    for zone in raw["locations"]:
        if zone["zone_id"] == str(location_id):
            return dict(zone["resources"])
    return {}


def execute_plan(
    state: BranchState, factions: dict[str, FactionState], plan: FactionPlan, now: int
) -> FactionOutcome:
    row = factions[plan.faction_id]
    faction = row.faction
    key = str(plan.leader_id)
    body = state.projections.get(ENTITIES, {}).get(key, {})
    position = state.projections.get(POSITIONS, {}).get(key, body)
    cost = COST[plan.kind]
    known = row.intelligence.get(plan.location_id, {}).get(plan.item)
    outcome = FactionOutcome(
        plan_id=plan.plan_id, faction_id=plan.faction_id, seconds=now, status="UNAVAILABLE"
    )
    if (
        plan.leader_id != faction.leader_id
        or plan.location_id not in faction.territory
        or str(position.get("zone_id", "world")) != str(plan.location_id)
        or not capable(body)
        or wait_seconds(state, plan.leader_id, at_seconds=now)
    ):
        return outcome
    if faction.gold < cost:
        return outcome.model_copy(update={"status": "UNFUNDED"})
    stock = starting_stock(state, plan.location_id)
    units = stock.get(plan.item, 0)
    holdings = dict(faction.resources)
    if plan.kind == "GATHER":
        if known is None or known.units == 0 or units == 0:
            return outcome.model_copy(update={"status": "STALE_INTELLIGENCE"})
        if holdings.get(plan.item, 0) >= 1_000_000 or (
            plan.item not in holdings and len(holdings) >= 32
        ):
            return outcome
        holdings[plan.item] = holdings.get(plan.item, 0) + 1
        units -= 1
        stock[plan.item] = units
        state.projections.setdefault(STOCKS, {})[str(plan.location_id)] = {"resources": stock}

    intelligence = {zone: dict(items) for zone, items in row.intelligence.items()}
    site = intelligence.setdefault(plan.location_id, {})
    if plan.item not in site and len(site) >= 32:
        oldest = min(site, key=lambda item: (site[item].seconds, item))
        del site[oldest]
    site[plan.item] = Intelligence(seconds=now, units=units)
    factions[faction.faction_id] = FactionState(
        revision=row.revision + 1,
        faction=faction.model_copy(update={"gold": faction.gold - cost, "resources": holdings}),
        intelligence=intelligence,
    )
    return outcome.model_copy(update={"status": "SCOUTED" if plan.kind == "SCOUT" else "GATHERED"})


def advance_plans(state: BranchState, now: int) -> tuple[FactionOutcome, ...]:
    pending = state.projections.get(PLANS, {})
    due = sorted(
        (
            FactionPlan.model_validate(plan)
            for plan in pending.values()
            if plan["due_seconds"] <= now
        ),
        key=lambda plan: (plan.due_seconds, str(plan.plan_id)),
    )
    if not due:
        return ()
    factions = read_factions(state)
    results = []
    for plan in due:
        results.append(execute_plan(state, factions, plan, now))
        del pending[str(plan.plan_id)]
    state.projections.setdefault(FACTIONS, {})["singleton"] = faction_rows(factions)
    return tuple(results)


def command_definitions() -> tuple[CommandDefinition, ...]:
    return (
        CommandDefinition(
            command_type=CONFIGURE,
            required_capabilities=frozenset({"action.propose", "world.read.all", "faction.manage"}),
            allowed_branch_kinds=frozenset({BranchKind.CANONICAL}),
            handler=configure_faction,
            request_model=ConfigureFaction,
            result_model=FactionVersion,
        ),
        CommandDefinition(
            command_type=SCHEDULE,
            required_capabilities=frozenset({"action.propose", "entity.act"}),
            allowed_branch_kinds=frozenset({BranchKind.CANONICAL}),
            handler=schedule_plan,
            request_model=SchedulePlan,
            result_model=PlanReceipt,
            requires_controlled_entity=True,
        ),
    )
