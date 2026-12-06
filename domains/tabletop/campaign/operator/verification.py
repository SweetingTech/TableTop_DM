"""Typed, read-only checks against one authoritative campaign snapshot."""

from __future__ import annotations

import uuid
from itertools import combinations
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from domains.tabletop.campaign.faction_plans import read_factions
from domains.tabletop.campaign.protection import PROTECTIONS, milestone_stage
from domains.tabletop.campaign.setup import DEFINITION, ENTITIES
from domains.tabletop.campaign.story import DIRECTOR, Stage
from domains.tabletop.parties import INVITATIONS
from domains.tabletop.quests.contracts import QUESTS
from domains.tabletop.world_time import Clock, ClockArrival, read_clock
from kernel.state import BranchState

FactionID = Annotated[str, StringConstraints(min_length=1, max_length=120)]


class StateCondition(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class RivalFactions(StateCondition):
    kind: Literal["FACTION_RIVALRY"]
    faction_ids: tuple[FactionID, ...] = Field(min_length=2, max_length=16)
    previous_faction_ids: tuple[FactionID, ...] | None = Field(
        default=None, exclude_if=lambda value: value is None
    )


class ArrivalCondition(StateCondition):
    kind: Literal["CLOCK_ARRIVAL"]
    target: ClockArrival


class LivingBody(StateCondition):
    kind: Literal["BODY_ALIVE"]
    entity_id: uuid.UUID


class ProtectedBody(StateCondition):
    kind: Literal["BODY_PROTECTED"]
    entity_id: uuid.UUID


class RunningClock(StateCondition):
    kind: Literal["CLOCK_RUNNING"]


class StoryStage(StateCondition):
    kind: Literal["STORY_STAGE"]
    scene_id: Annotated[str, StringConstraints(min_length=1, max_length=120)]
    stage: Stage


class QuestStatus(StateCondition):
    kind: Literal["QUEST_STATUS"]
    quest_id: uuid.UUID
    status: Literal["OFFERED", "ACTIVE", "READY", "CLAIMED", "CANCELLED"]


class PartyInvitation(StateCondition):
    kind: Literal["PARTY_INVITATION"]
    party_id: uuid.UUID
    invitee_ids: tuple[uuid.UUID, ...] = Field(min_length=1, max_length=8)


class RestoredCheckpoint(StateCondition):
    kind: Literal["RESTORED_CHECKPOINT"]
    checkpoint_id: uuid.UUID
    source_branch_id: uuid.UUID | None = Field(default=None, exclude_if=lambda value: value is None)


Condition = Annotated[
    RivalFactions
    | ArrivalCondition
    | LivingBody
    | ProtectedBody
    | RunningClock
    | StoryStage
    | QuestStatus
    | PartyInvitation
    | RestoredCheckpoint,
    Field(discriminator="kind"),
]


class WorldVerificationRequest(StateCondition):
    conditions: tuple[Condition, ...] = Field(min_length=1, max_length=16)
    wait_until_seconds: int | None = Field(default=None, ge=0)


def check_condition(
    state: BranchState,
    clock: Clock | None,
    condition: Condition,
    restoration: dict[str, str] | None = None,
) -> tuple[bool, dict[str, Any]]:
    match condition:
        case RivalFactions():
            factions = read_factions(state)
            definition = state.projections.get(DEFINITION, {}).get("singleton", {})
            rivals = {
                frozenset(pair)
                for conflict in definition.get("conflicts", ())
                for pair in combinations(conflict["factions"], 2)
            }
            found = sorted(set(condition.faction_ids).intersection(factions))
            pairs = [
                pair
                for pair in combinations(sorted(set(condition.faction_ids)), 2)
                if frozenset(pair) in rivals
            ]
            complete = len(found) == len(condition.faction_ids) and len(pairs) == (
                len(found) * (len(found) - 1) // 2
            )
            observed = {"factions": found, "rivalries": pairs}
            if condition.previous_faction_ids is not None:
                previous = set(condition.previous_faction_ids)
                additions = set(factions) - previous
                complete = complete and previous.issubset(factions) and additions == set(found)
                observed["new_factions"] = sorted(additions)
            return complete, observed
        case ArrivalCondition():
            arrived = (
                clock.arrived_at
                if clock and clock.paused and clock.until_arrival == condition.target
                else None
            )
            return arrived is not None, {"arrived_at": arrived}
        case LivingBody():
            body = state.projections.get(ENTITIES, {}).get(str(condition.entity_id))
            alive = body is not None and not body.get("dead", False)
            return alive, {"alive": alive, "hp": body.get("hp") if body else None}
        case ProtectedBody():
            rule = state.projections.get(PROTECTIONS, {}).get(str(condition.entity_id), {})
            milestone = rule.get("until_scene_id")
            protected = (
                bool(rule.get("enabled"))
                and rule.get("scope") == "ANY_DAMAGE"
                and clock is not None
                and clock.seconds < rule["expires_seconds"]
                and (milestone is None or milestone_stage(state, milestone) != "COMPLETED")
            )
            return protected, {"protected": protected}
        case RunningClock():
            running = clock is not None and not clock.paused
            return running, {"running": running}
        case StoryStage():
            scene = state.projections.get(DIRECTOR, {}).get("singleton", {}).get("scenes", {})
            actual = scene.get(condition.scene_id, {}).get("stage")
            return actual == condition.stage, {"stage": actual}
        case QuestStatus():
            quest = state.projections.get(QUESTS, {}).get(str(condition.quest_id), {})
            actual = quest.get("status")
            return actual == condition.status, {"status": actual}
        case PartyInvitation():
            allowed = {str(entity) for entity in condition.invitee_ids}
            matching = sorted(
                key
                for key, row in state.projections.get(INVITATIONS, {}).items()
                if row["party_id"] == str(condition.party_id)
                and row["invitee_id"] in allowed
                and row["status"] in {"PENDING", "ACCEPTED"}
            )
            return bool(matching), {"invitation_ids": matching}
        case RestoredCheckpoint():
            restored = restoration or {}
            matched = restored.get("checkpoint_id") == str(condition.checkpoint_id) and (
                condition.source_branch_id is None
                or restored.get("source_branch_id") == str(condition.source_branch_id)
            )
            return matched, restored


def verify_conditions(
    state: BranchState,
    request: WorldVerificationRequest,
    restoration: dict[str, str] | None = None,
) -> tuple[Literal["DONE", "PENDING", "REJECTED"], dict[str, Any]]:
    clock = read_clock(state)
    checks = []
    for condition in request.conditions:
        matched, actual = check_condition(state, clock, condition, restoration)
        checks.append(
            {"expected": condition.model_dump(mode="json"), "matched": matched, "observed": actual}
        )
    if all(check["matched"] for check in checks):
        status: Literal["DONE", "PENDING", "REJECTED"] = "DONE"
    elif (
        clock is not None
        and not clock.paused
        and (
            clock.seconds < request.wait_until_seconds
            if request.wait_until_seconds is not None
            else any(
                isinstance(condition, ArrivalCondition) and condition.target == clock.until_arrival
                for condition in request.conditions
            )
        )
    ):
        status = "PENDING"
    else:
        status = "REJECTED"
    return status, {"checks": checks, "simulated_seconds": clock.seconds if clock else None}
