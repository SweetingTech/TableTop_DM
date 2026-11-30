"""Deferred divine responses grounded in petitions from known followers."""

from __future__ import annotations

import uuid
from typing import Annotated, Literal

from pydantic import Field, StringConstraints

from domains.tabletop.action_time import ROUND_SECONDS
from domains.tabletop.campaign.setup import DEFINITION, ENTITIES, Amount, Label, SetupModel
from domains.tabletop.divine import BlessRequest, bless_at
from domains.tabletop.rules import dead
from kernel.command_bus import CommandDefinition
from kernel.contracts import BranchKind, CommandProposal, CommandResult, StateDelta
from kernel.errors import AuthorizationDenied
from kernel.state import BranchState

DEITIES = "tabletop.campaign.deities"
PETITIONS = "tabletop.campaign.petitions"
CONFIGURE_DEITY = "tabletop.divine.configure"
PETITION = "tabletop.divine.petition"


class Intervention(SetupModel):
    rule_id: Label
    domain: Label
    motive: Label | None = None
    condition: Literal["PETITION", "WOUNDED"]
    blessing: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
    cost: Annotated[int, Field(strict=True, ge=1, le=1_000_000)]
    delay_seconds: Annotated[int, Field(strict=True, ge=1, le=86_400)]
    cooldown_seconds: Annotated[int, Field(strict=True, ge=0, le=30 * 86_400)]
    duration_turns: Annotated[int, Field(strict=True, ge=1, le=10_000)]


class ConfigureDeity(SetupModel):
    deity_id: Label
    expected_revision: Annotated[int, Field(strict=True, ge=0)]
    starting_power: Amount | None = None
    rules: tuple[Intervention, ...] = Field(min_length=1, max_length=16)


class DeityState(SetupModel):
    revision: int
    rules: tuple[Intervention, ...]
    power: Amount
    ready_seconds: int = 0


class DeityVersion(SetupModel):
    deity_id: str
    revision: int


class PetitionRequest(SetupModel):
    deity_id: Label
    rule_id: Label


class Petition(PetitionRequest):
    petition_id: uuid.UUID
    follower_id: uuid.UUID
    deity_revision: int
    due_seconds: int
    expires_if_blessed: int
    wounded_when_reported: bool


class PetitionReceipt(SetupModel):
    petition_id: uuid.UUID


class DivineOutcome(SetupModel):
    petition_id: uuid.UUID
    deity_id: str
    seconds: int
    status: Literal["BLESSED", "UNAVAILABLE", "CONDITION_UNMET", "COOLDOWN", "UNFUNDED"]


def configured_deity(state: BranchState, deity_id: str) -> dict:
    definition = state.projections.get(DEFINITION, {}).get("singleton", {})
    for deity in definition.get("deities", ()):
        if deity["deity_id"] == deity_id:
            return deity
    raise ValueError("deity is unavailable in this campaign")


def configure_deity(proposal: CommandProposal, state: BranchState) -> CommandResult:
    if proposal.input_origin != "OPERATOR" or proposal.embodied_entity_id is not None:
        raise AuthorizationDenied("deity configuration requires operator authority")
    request = ConfigureDeity.model_validate(proposal.parameters)
    definition = configured_deity(state, request.deity_id)
    heads = state.projections.get(DEITIES, {}).get("singleton", {})
    raw = heads.get(request.deity_id)
    current = DeityState.model_validate(raw) if raw is not None else None
    if request.expected_revision != (current.revision if current else 0):
        raise ValueError("deity rule revision changed")
    if current is not None and request.starting_power is not None:
        raise ValueError("starting power is only available at first configuration")
    if len({rule.rule_id for rule in request.rules}) != len(request.rules) or any(
        rule.domain not in definition["domains"]
        or (rule.motive is not None and rule.motive not in definition["motives"])
        for rule in request.rules
    ):
        raise ValueError("intervention rules require distinct IDs and declared domains and motives")
    updated = DeityState(
        revision=request.expected_revision + 1,
        rules=request.rules,
        power=current.power if current else request.starting_power or 0,
        ready_seconds=current.ready_seconds if current else 0,
    )
    return CommandResult(
        result=DeityVersion(deity_id=request.deity_id, revision=updated.revision).model_dump(),
        deltas=(
            StateDelta(
                projection=DEITIES,
                operation="MERGE",
                values={request.deity_id: updated.model_dump(mode="json")},
            ),
        ),
        domain_tags=("tabletop", "operator", "divine_policy"),
    )


def submit_petition(proposal: CommandProposal, state: BranchState) -> CommandResult:
    from domains.tabletop.world_time import read_clock

    request = PetitionRequest.model_validate(proposal.parameters)
    follower = proposal.embodied_entity_id
    definition = configured_deity(state, request.deity_id)
    if follower is None or str(follower) not in definition["followers"]:
        raise AuthorizationDenied("only a controlled follower may petition this deity")
    raw = state.projections.get(DEITIES, {}).get("singleton", {}).get(request.deity_id)
    if raw is None:
        raise ValueError("deity has no configured interventions")
    deity = DeityState.model_validate(raw)
    rule = next((item for item in deity.rules if item.rule_id == request.rule_id), None)
    if rule is None:
        raise ValueError("intervention rule is unavailable")
    clock = read_clock(state)
    if not clock or clock.run_id != proposal.run_id:
        raise ValueError("petitions require a clock for this run")
    pending = state.projections.get(PETITIONS, {})
    if len(pending) >= 64:
        raise ValueError("pending petition limit reached")
    if any(
        row["deity_id"] == request.deity_id and row["follower_id"] == str(follower)
        for row in pending.values()
    ):
        raise ValueError("this follower already has a pending petition")
    body = state.projections.get(ENTITIES, {}).get(str(follower), {})
    hp, maximum = int(body.get("hp", 0)), int(body.get("max_hp", 0))
    due = clock.seconds + rule.delay_seconds
    petition = Petition(
        **request.model_dump(),
        petition_id=uuid.uuid5(
            proposal.run_id, f"petition:{proposal.actor_id}:{proposal.idempotency_key}"
        ),
        follower_id=follower,
        deity_revision=deity.revision,
        due_seconds=due,
        expires_if_blessed=due + rule.duration_turns * ROUND_SECONDS,
        wounded_when_reported=0 < hp * 2 <= maximum,
    )
    return CommandResult(
        result=PetitionReceipt(petition_id=petition.petition_id).model_dump(mode="json"),
        deltas=(
            StateDelta(
                projection=PETITIONS,
                operation="SET",
                entity_id=petition.petition_id,
                values=petition.model_dump(mode="json"),
            ),
        ),
        domain_tags=("tabletop", "operator", "divine_petition"),
    )


def boundaries(state: BranchState, start: int, stop: int) -> set[int]:
    return {
        row[name]
        for row in state.projections.get(PETITIONS, {}).values()
        for name in ("due_seconds", "expires_if_blessed")
        if start < row[name] <= stop
    }


def respond(state: BranchState, petition: Petition, now: int) -> DivineOutcome:
    heads = state.projections.get(DEITIES, {}).get("singleton", {})
    raw = heads.get(petition.deity_id)
    body = state.projections.get(ENTITIES, {}).get(str(petition.follower_id), {})
    outcome = DivineOutcome(
        petition_id=petition.petition_id,
        deity_id=petition.deity_id,
        seconds=now,
        status="UNAVAILABLE",
    )
    if raw is None or not body or dead(body) or int(body.get("hp", 0)) < 1:
        return outcome
    deity = DeityState.model_validate(raw)
    if deity.revision != petition.deity_revision:
        return outcome
    rule = next((rule for rule in deity.rules if rule.rule_id == petition.rule_id), None)
    if rule is None:
        return outcome
    if rule.condition == "WOUNDED" and not petition.wounded_when_reported:
        return outcome.model_copy(update={"status": "CONDITION_UNMET"})
    if now < deity.ready_seconds:
        return outcome.model_copy(update={"status": "COOLDOWN"})
    if rule.cost > deity.power:
        return outcome.model_copy(update={"status": "UNFUNDED"})
    result = bless_at(
        state,
        BlessRequest(
            target_id=petition.follower_id,
            blessing=rule.blessing,
            duration_turns=rule.duration_turns,
        ),
        now,
    )
    for delta in result.deltas:
        state.apply(delta)
    heads[petition.deity_id] = deity.model_copy(
        update={"ready_seconds": now + rule.cooldown_seconds, "power": deity.power - rule.cost}
    ).model_dump(mode="json")
    return outcome.model_copy(update={"status": "BLESSED"})


def advance_petitions(state: BranchState, now: int) -> tuple[DivineOutcome, ...]:
    pending = state.projections.get(PETITIONS, {})
    due = sorted(
        (Petition.model_validate(row) for row in pending.values() if row["due_seconds"] <= now),
        key=lambda row: (row.due_seconds, str(row.petition_id)),
    )
    results = []
    for petition in due:
        results.append(respond(state, petition, now))
        del pending[str(petition.petition_id)]
    return tuple(results)


def command_definitions() -> tuple[CommandDefinition, ...]:
    return (
        CommandDefinition(
            command_type=CONFIGURE_DEITY,
            required_capabilities=frozenset({"action.propose", "world.read.all", "divine.invoke"}),
            allowed_branch_kinds=frozenset({BranchKind.CANONICAL}),
            handler=configure_deity,
            request_model=ConfigureDeity,
            result_model=DeityVersion,
        ),
        CommandDefinition(
            command_type=PETITION,
            required_capabilities=frozenset({"action.propose", "entity.act"}),
            allowed_branch_kinds=frozenset({BranchKind.CANONICAL}),
            handler=submit_petition,
            request_model=PetitionRequest,
            result_model=PetitionReceipt,
            requires_controlled_entity=True,
        ),
    )
