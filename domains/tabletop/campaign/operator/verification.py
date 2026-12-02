"""Typed, read-only checks against one authoritative campaign snapshot."""

from __future__ import annotations

import uuid
from itertools import combinations
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from domains.tabletop.campaign.faction_plans import read_factions
from domains.tabletop.campaign.setup import DEFINITION, ENTITIES
from domains.tabletop.campaign.story import DIRECTOR, Stage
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


class RunningClock(StateCondition):
    kind: Literal["CLOCK_RUNNING"]


class StoryStage(StateCondition):
    kind: Literal["STORY_STAGE"]
    scene_id: Annotated[str, StringConstraints(min_length=1, max_length=120)]
    stage: Stage


class RestoredCheckpoint(StateCondition):
    kind: Literal["RESTORED_CHECKPOINT"]
    checkpoint_id: uuid.UUID


Condition = Annotated[
    RivalFactions | ArrivalCondition | LivingBody | RunningClock | StoryStage | RestoredCheckpoint,
    Field(discriminator="kind"),
]


class WorldVerificationRequest(StateCondition):
    conditions: tuple[Condition, ...] = Field(min_length=1, max_length=16)
    wait_until_seconds: int | None = Field(default=None, ge=0)


def check_condition(
    state: BranchState,
    clock: Clock | None,
    condition: Condition,
    restored_checkpoint_id: str | None = None,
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
        case RunningClock():
            running = clock is not None and not clock.paused
            return running, {"running": running}
        case StoryStage():
            scene = state.projections.get(DIRECTOR, {}).get("singleton", {}).get("scenes", {})
            actual = scene.get(condition.scene_id, {}).get("stage")
            return actual == condition.stage, {"stage": actual}
        case RestoredCheckpoint():
            return restored_checkpoint_id == str(condition.checkpoint_id), {
                "checkpoint_id": restored_checkpoint_id
            }


def verify_conditions(
    state: BranchState,
    request: WorldVerificationRequest,
    restored_checkpoint_id: str | None = None,
) -> tuple[Literal["DONE", "PENDING", "REJECTED"], dict[str, Any]]:
    clock = read_clock(state)
    checks = []
    for condition in request.conditions:
        matched, actual = check_condition(state, clock, condition, restored_checkpoint_id)
        checks.append(
            {"expected": condition.model_dump(mode="json"), "matched": matched, "observed": actual}
        )
    if all(check["matched"] for check in checks):
        status: Literal["DONE", "PENDING", "REJECTED"] = "DONE"
    elif (
        clock is not None
        and not clock.paused
        and request.wait_until_seconds is not None
        and clock.seconds < request.wait_until_seconds
    ):
        status = "PENDING"
    else:
        status = "REJECTED"
    return status, {"checks": checks, "simulated_seconds": clock.seconds if clock else None}
