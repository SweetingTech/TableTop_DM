"""Private, temporary campaign constraints evaluated before physical harm commits."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from domains.tabletop.campaign.story import DIRECTOR
from domains.tabletop.rules import dead
from domains.tabletop.world_time import CLOCK, read_clock
from kernel.command_bus import CommandDefinition
from kernel.contracts import BranchKind, CommandProposal, CommandResult, StateDelta
from kernel.errors import ActionTargetUnavailable, AuthorizationDenied
from kernel.event_factory import stable_event_id
from kernel.state import BranchState

PROTECTIONS = "tabletop.campaign.protections"
INTERVENTIONS = "tabletop.campaign.protection_interventions"
DamageSource = Literal["MELEE", "SPELL"]
Behavior = Literal["NONLETHAL", "PAUSE"]


class ProtectionTarget(BaseModel):
    model_config = ConfigDict(extra="forbid")
    entity_id: uuid.UUID
    expected_revision: int = Field(ge=0, strict=True)


class ConfigureProtection(ProtectionTarget):
    scope: Literal["ANY_DAMAGE", "MELEE", "SPELL"]
    behavior: Behavior
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
    expires_seconds: int = Field(ge=1, strict=True)
    until_scene_id: str | None = Field(default=None, min_length=1, max_length=64)


class ProtectionReceipt(BaseModel):
    entity_id: uuid.UUID
    revision: int = Field(ge=1)
    enabled: bool


def current_rule(state: BranchState, proposal: CommandProposal, target: ProtectionTarget) -> dict:
    if (
        proposal.input_origin != "OPERATOR"
        or proposal.embodied_entity_id is not None
        or proposal.decision_authorship == "CHARACTER_POLICY"
    ):
        raise AuthorizationDenied("protection requires operator authority")
    rule = state.projections.get(PROTECTIONS, {}).get(str(target.entity_id), {})
    if target.expected_revision != rule.get("revision", 0):
        raise ValueError("protection revision changed")
    return rule


def change_rule(target: ProtectionTarget, *, enabled: bool, values: dict) -> CommandResult:
    receipt = ProtectionReceipt(
        entity_id=target.entity_id, revision=target.expected_revision + 1, enabled=enabled
    )
    return CommandResult(
        result=receipt.model_dump(mode="json"),
        deltas=(
            StateDelta(
                projection=PROTECTIONS,
                operation="SET",
                entity_id=target.entity_id,
                values={**values, "revision": receipt.revision, "enabled": enabled},
            ),
        ),
        domain_tags=("operator", "protection_policy"),
    )


def milestone_stage(state: BranchState, scene_id: str) -> str | None:
    return (
        state.projections.get(DIRECTOR, {})
        .get("singleton", {})
        .get("scenes", {})
        .get(scene_id, {})
        .get("stage")
    )


def configure(proposal: CommandProposal, state: BranchState) -> CommandResult:
    request = ConfigureProtection.model_validate(proposal.parameters)
    current_rule(state, proposal, request)
    body = state.projections.get("tabletop.entities", {}).get(str(request.entity_id))
    if not body or dead(body) or int(body.get("hp", 0)) <= 0:
        raise ActionTargetUnavailable("protection requires a living, undefeated subject")
    clock = read_clock(state)
    if clock is None or clock.run_id != proposal.run_id or request.expires_seconds <= clock.seconds:
        raise ValueError("protection requires a future expiry on this run's clock")
    if request.until_scene_id is not None and milestone_stage(
        state, request.until_scene_id
    ) not in {"PENDING", "OFFERED"}:
        raise ValueError("protection milestone must be an unfinished story scene")
    return change_rule(
        request,
        enabled=True,
        values=request.model_dump(mode="json", exclude={"entity_id", "expected_revision"}),
    )


def cancel(proposal: CommandProposal, state: BranchState) -> CommandResult:
    request = ProtectionTarget.model_validate(proposal.parameters)
    rule = current_rule(state, proposal, request)
    if not rule.get("enabled"):
        raise ValueError("no protection rule is enabled for this subject")
    return change_rule(request, enabled=False, values={})


@dataclass(frozen=True)
class ProtectedDamage:
    damage: int
    paused: bool = False
    deltas: tuple[StateDelta, ...] = ()


def guard_damage(
    proposal: CommandProposal,
    state: BranchState,
    entity_id: uuid.UUID,
    source: DamageSource,
    hp: int,
    damage: int,
) -> ProtectedDamage:
    if hp <= 0 or damage < hp:
        return ProtectedDamage(damage)
    rule = state.projections.get(PROTECTIONS, {}).get(str(entity_id), {})
    if not rule.get("enabled") or rule.get("scope") not in {"ANY_DAMAGE", source}:
        return ProtectedDamage(damage)
    clock = read_clock(state)
    if clock is None or clock.seconds >= rule["expires_seconds"]:
        return ProtectedDamage(damage)
    milestone = rule.get("until_scene_id")
    if milestone is not None and milestone_stage(state, milestone) == "COMPLETED":
        return ProtectedDamage(damage)

    paused = rule["behavior"] == "PAUSE"
    applied = 0 if paused else hp - 1
    deltas = [
        StateDelta(
            projection=INTERVENTIONS,
            operation="SET",
            entity_id=entity_id,
            values={
                "revision": rule["revision"],
                "event_id": str(stable_event_id(proposal)),
                "seconds": clock.seconds,
                "source": source,
                "behavior": rule["behavior"],
                "proposed_damage": damage,
                "applied_damage": applied,
            },
        )
    ]
    if paused and not clock.paused:
        stopped = clock.model_copy(update={"paused": True, "epoch": clock.epoch + 1, "step": 0})
        deltas.append(
            StateDelta(projection=CLOCK, operation="SET", values=stopped.model_dump(mode="json"))
        )
    return ProtectedDamage(applied, paused, tuple(deltas))


def command_definitions() -> tuple[CommandDefinition, ...]:
    return (
        CommandDefinition(
            command_type="tabletop.protection.configure",
            required_capabilities=frozenset({"action.propose", "entity.control", "world.read.all"}),
            allowed_branch_kinds=frozenset({BranchKind.CANONICAL}),
            handler=configure,
            request_model=ConfigureProtection,
            result_model=ProtectionReceipt,
            sensitive_parameters=frozenset({"reason"}),
        ),
        CommandDefinition(
            command_type="tabletop.protection.cancel",
            required_capabilities=frozenset({"action.propose", "entity.control", "world.read.all"}),
            allowed_branch_kinds=frozenset({BranchKind.CANONICAL}),
            handler=cancel,
            request_model=ProtectionTarget,
            result_model=ProtectionReceipt,
        ),
    )
