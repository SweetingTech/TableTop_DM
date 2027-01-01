"""Typed deterministic world time over the existing atomic branch projection store."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from math import ceil
from typing import Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator

from domains.tabletop.activities import (
    ACTIVITIES,
    SCHEDULE,
    WEATHER,
    ActivityRecord,
    advance_activities,
    position,
)
from domains.tabletop.campaign.divine_interventions import DEITIES, PETITIONS, DivineOutcome
from domains.tabletop.campaign.faction_plans import FACTIONS, PLANS, STOCKS, FactionOutcome
from domains.tabletop.campaign.story import DIRECTOR, StoryOutcome, loaded_story
from domains.tabletop.initiative import active
from kernel.command_bus import CommandDefinition
from kernel.contracts import BranchKind, CommandProposal, CommandResult, StateDelta
from kernel.event_factory import stable_event_id
from kernel.state import BranchState

CLOCK = "tabletop.clock"
MAX_ARRIVAL_TICK_SECONDS = 60
CONVERSATION_TICKS_PER_SECOND = 4
WORDS_PER_MINUTE = 160
MAX_CONVERSATION_SECONDS = 12


class ArrivalPoint(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    x: int = Field(ge=-(2**31), le=2**31 - 1)
    y: int = Field(ge=-(2**31), le=2**31 - 1)
    z: int = Field(default=0, ge=-(2**31), le=2**31 - 1)


class ClockArrival(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    entity_id: uuid.UUID
    zone_id: uuid.UUID | Literal["world"]
    point: ArrivalPoint | None = None

    def reached(self, state: BranchState) -> bool:
        entity = str(self.entity_id)
        body = state.projections.get("tabletop.entities", {}).get(entity)
        if body is None or body.get("dead", False):
            return False
        actual = position(state, entity)
        return actual["zone_id"] == str(self.zone_id) and (
            self.point is None
            or (actual["x"], actual["y"], actual["z"]) == (self.point.x, self.point.y, self.point.z)
        )


class Clock(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    run_id: uuid.UUID
    executor_actor_id: uuid.UUID
    seconds: int = Field(default=0, ge=0)
    epoch: int = Field(ge=1)
    step: int = Field(default=0, ge=0)
    paused: bool = True
    seconds_per_tick: int = Field(default=1, ge=1, le=3600)
    adaptive: bool = Field(default=False, strict=True, exclude_if=lambda v: not v)
    continuous: bool = Field(default=False, strict=True, exclude_if=lambda v: not v)
    conversation_until: int = Field(default=0, ge=0, exclude_if=lambda v: not v)
    conversation_ticks: int = Field(
        default=0, ge=0, lt=CONVERSATION_TICKS_PER_SECOND, exclude_if=lambda v: not v
    )
    offline_policy: Literal["FREEZE", "CATCH_UP"] = "FREEZE"
    max_catch_up_ticks: int = Field(default=10, ge=1, le=60)
    until_seconds: int | None = Field(default=None, ge=0)
    until_arrival: ClockArrival | None = Field(default=None, exclude_if=lambda value: value is None)
    arrived_at: int | None = Field(default=None, ge=0, exclude_if=lambda value: value is None)
    next_due: AwareDatetime


def next_second(wall_time: datetime) -> datetime:
    try:
        return wall_time.astimezone(UTC) + timedelta(seconds=1)
    except OverflowError:
        raise ValueError("wall_time must allow a subsequent UTC clock tick") from None


class ConfigureRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_epoch: int = Field(ge=0)
    executor_actor_id: uuid.UUID
    paused: bool = True
    seconds_per_tick: int = Field(default=1, ge=1, le=3600)
    adaptive: bool = Field(default=False, strict=True, exclude_if=lambda v: not v)
    continuous: bool = Field(default=False, strict=True, exclude_if=lambda v: not v)
    offline_policy: Literal["FREEZE", "CATCH_UP"] = "FREEZE"
    max_catch_up_ticks: int = Field(default=10, ge=1, le=60)
    until_seconds: int | None = Field(default=None, ge=0)
    until_arrival: ClockArrival | None = Field(default=None, exclude_if=lambda value: value is None)
    wall_time: AwareDatetime

    @field_validator("wall_time")
    @classmethod
    def representable_tick(cls, value: datetime) -> datetime:
        next_second(value)
        return value


class TickRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    epoch: int = Field(ge=1)
    step: int = Field(ge=0)
    wall_time: AwareDatetime
    lease_token: uuid.UUID | None = None


class AdvanceRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_epoch: int = Field(ge=1)
    expected_seconds: int = Field(ge=0)
    to_seconds: int = Field(ge=1)


class ClockResult(BaseModel):
    seconds: int = Field(ge=0)
    epoch: int = Field(ge=1)
    step: int = Field(default=0, ge=0)
    activity_records: tuple[ActivityRecord, ...] = ()
    faction_outcomes: tuple[FactionOutcome, ...] = ()
    divine_outcomes: tuple[DivineOutcome, ...] = ()
    story_outcomes: tuple[StoryOutcome, ...] = ()


def read_clock(state: BranchState) -> Clock | None:
    raw = state.projections.get(CLOCK, {}).get("singleton")
    return Clock.model_validate(raw) if raw else None


def conversation_window(
    proposal: CommandProposal, state: BranchState, text: str
) -> StateDelta | None:
    """Only a committed line can open a window. Never add parallel lines together."""
    clock = read_clock(state)
    if not clock or not clock.adaptive or clock.paused or clock.run_id != proposal.run_id:
        return None
    if any(encounter.run_id == clock.run_id for encounter in active(state)):
        return None
    # Round the reading time plus a 200 ms handoff upward to a whole world second.
    words = len(text.split())
    reading = ceil(words * 60 / WORDS_PER_MINUTE + 0.2)
    until = clock.seconds + min(MAX_CONVERSATION_SECONDS, max(2, reading))
    if until <= clock.conversation_until:
        return None
    return StateDelta(projection=CLOCK, operation="MERGE", values={"conversation_until": until})


def _story_limit(state: BranchState, seconds: int) -> int | None:
    """A fast idle tick must land on an opening before the actor can miss it."""
    story = loaded_story(state)
    limit = None
    if story:
        definition, director = story
        for scene in definition.set_pieces:
            progress = director.scenes[scene.scene_id]
            if progress.stage == "OFFERED":
                # A week-long offer is not a week of continuous interaction.
                if (
                    progress.seconds is None
                    or seconds < progress.seconds + MAX_CONVERSATION_SECONDS
                ):
                    return 1
                distance = max(1, scene.deadline_seconds - seconds - 1)
            elif progress.stage == "PENDING" and scene.opens_seconds >= seconds:
                # A scene can be installed at its opening second, including zero.
                distance = max(1, scene.opens_seconds - seconds)
            else:
                continue
            limit = distance if limit is None else min(limit, distance)
    return limit


def configure(proposal: CommandProposal, state: BranchState) -> CommandResult:
    request = ConfigureRequest.model_validate(proposal.parameters)
    if request.continuous and (
        request.adaptive or request.seconds_per_tick != 1 or request.offline_policy != "FREEZE"
    ):
        raise ValueError("continuous clocks advance by individual simulated seconds")
    old = read_clock(state)
    if request.expected_epoch != (old.epoch if old else 0):
        raise ValueError("clock epoch changed")
    seconds = old.seconds if old else 0
    if request.until_seconds is not None and request.until_seconds <= seconds:
        raise ValueError("clock boundary must be in the future")
    arrival = request.until_arrival
    if arrival is not None and (
        request.paused
        or request.seconds_per_tick > MAX_ARRIVAL_TICK_SECONDS
        or str(arrival.entity_id) not in state.projections.get("tabletop.entities", {})
        or (
            arrival.zone_id != "world"
            and str(arrival.zone_id) not in state.projections.get("tabletop.spatial.zones", {})
        )
    ):
        raise ValueError("arrival needs a running clock, known body and place, and a bounded tick")
    already_arrived = arrival is not None and arrival.reached(state)
    # Keep relationships across runs, never an instruction from the previous run.
    cancellations = tuple(
        StateDelta(
            projection="tabletop.creatures",
            entity_id=uuid.UUID(key),
            operation="MERGE",
            values={"order": None},
        )
        for key, row in sorted(state.projections.get("tabletop.creatures", {}).items())
        if row.get("order") and row["order"]["run_id"] != str(proposal.run_id)
    )
    clock = Clock(
        **request.model_dump(exclude={"expected_epoch", "wall_time", "paused"}),
        run_id=proposal.run_id,
        seconds=seconds,
        epoch=request.expected_epoch + 1,
        paused=request.paused or already_arrived,
        arrived_at=seconds if already_arrived else None,
        next_due=next_second(request.wall_time),
    )
    if old and old.run_id == clock.run_id and old.adaptive and clock.adaptive:
        clock = clock.model_copy(
            update={
                "conversation_until": old.conversation_until,
                "conversation_ticks": old.conversation_ticks,
            }
        )
    return CommandResult(
        result={"epoch": clock.epoch, "seconds": clock.seconds},
        deltas=(
            StateDelta(projection=CLOCK, operation="SET", values=clock.model_dump(mode="json")),
            *cancellations,
        ),
        domain_tags=("operator", "clock_configuration"),
    )


def advance_result(
    state: BranchState, clock: Clock, until: int, event_id: uuid.UUID | None = None, **updates
) -> CommandResult:
    working = state.working_copy()
    arrival = clock.until_arrival if not clock.paused else None
    until, records, faction_outcomes, divine_outcomes, story_outcomes = advance_activities(
        working, until, event_id, stop_when=arrival.reached if arrival is not None else None
    )
    if arrival is not None and arrival.reached(working):
        updates.update(paused=True, arrived_at=until)
    updated = clock.model_copy(update={"seconds": until, "step": clock.step + 1, **updates})
    deltas = [StateDelta(projection=CLOCK, operation="SET", values=updated.model_dump(mode="json"))]
    current = working.projections.get(ACTIVITIES, {})
    ordered = sorted(records.values(), key=lambda row: (row.updated_seconds, row.activity_id))
    # Clock events are restricted to their submitting actor and world read-all.
    # Persist phases replaced within the same command without growing branch state.
    replaced = tuple(
        ActivityRecord.model_validate(phase, from_attributes=True)
        for phase in ordered
        if current.get(str(phase.entity_id), {}).get("activity_id") != str(phase.activity_id)
    )
    for projection in (
        ACTIVITIES,
        WEATHER,
        SCHEDULE,
        "tabletop.entities",
        "tabletop.vitals",
        "tabletop.trade_offers",
        "tabletop.population",
        "tabletop.population_transitions",
        "tabletop.routines",
        "tabletop.creatures",
        "tabletop.obligations",
        "tabletop.spatial.positions",
        FACTIONS,
        PLANS,
        STOCKS,
        DEITIES,
        PETITIONS,
        DIRECTOR,
    ):
        before, after = (
            state.projections.get(projection, {}),
            working.projections.get(projection, {}),
        )
        for key in sorted(before.keys() | after.keys()):
            identity = None if key == "singleton" else uuid.UUID(key)
            if key not in after:
                deltas.append(
                    StateDelta(projection=projection, operation="DELETE", entity_id=identity)
                )
            elif before.get(key) != after[key]:
                deltas.append(
                    StateDelta(
                        projection=projection,
                        operation="SET",
                        entity_id=identity,
                        values=after[key],
                    )
                )
    return CommandResult(
        result=ClockResult(
            seconds=until,
            epoch=updated.epoch,
            step=updated.step,
            activity_records=replaced,
            faction_outcomes=faction_outcomes,
            divine_outcomes=divine_outcomes,
            story_outcomes=story_outcomes,
        ).model_dump(
            mode="json",
            exclude={
                name
                for name, rows in (
                    ("activity_records", replaced),
                    ("faction_outcomes", faction_outcomes),
                    ("divine_outcomes", divine_outcomes),
                    ("story_outcomes", story_outcomes),
                )
                if not rows
            },
        ),
        deltas=tuple(deltas),
        domain_tags=("operator", "world_time"),
    )


def tick(proposal: CommandProposal, state: BranchState) -> CommandResult:
    request = TickRequest.model_validate(proposal.parameters)
    clock = read_clock(state)
    if clock is None or clock.paused or clock.run_id != proposal.run_id:
        raise ValueError("clock is not running for this run")
    if (request.epoch, request.step, proposal.actor_id) != (
        clock.epoch,
        clock.step,
        clock.executor_actor_id,
    ):
        raise ValueError("clock owner or epoch/step changed")
    if request.wall_time < clock.next_due:
        raise ValueError("clock tick is not due")
    count = (
        1
        if clock.offline_policy == "FREEZE"
        else min(
            clock.max_catch_up_ticks, int((request.wall_time - clock.next_due).total_seconds()) + 1
        )
    )
    if clock.until_arrival is not None:
        count = min(count, MAX_ARRIVAL_TICK_SECONDS // clock.seconds_per_tick)
    jump = count * clock.seconds_per_tick
    next_due = (
        request.wall_time.astimezone(UTC) if clock.offline_policy == "FREEZE" else clock.next_due
    ) + timedelta(seconds=count)
    if clock.adaptive:
        # Anchor ordinary worker jitter to the scheduled cadence. If the next
        # deadline itself has passed, start fresh instead of spending a backlog.
        paced_due = next_second(clock.next_due)
        if paced_due <= request.wall_time:
            paced_due = next_second(request.wall_time)
        if clock.offline_policy == "FREEZE":
            next_due = paced_due
        combat = any(encounter.run_id == clock.run_id for encounter in active(state))
        if combat or clock.seconds < clock.conversation_until:
            # Operational deadlines stay live. Never bank a burst of catch-up ticks.
            next_due = paced_due
            jump = 1
            credit = 0 if combat else clock.conversation_ticks + 1
            if 0 < credit < CONVERSATION_TICKS_PER_SECOND:
                arrived = clock.until_arrival is not None and clock.until_arrival.reached(state)
                held = clock.model_copy(
                    update={
                        "next_due": next_due,
                        "step": clock.step + 1,
                        "conversation_ticks": credit,
                        "paused": arrived,
                        "arrived_at": clock.seconds if arrived else None,
                    }
                )
                return CommandResult(
                    result=ClockResult(
                        seconds=held.seconds, epoch=held.epoch, step=held.step
                    ).model_dump(exclude_defaults=True),
                    deltas=(
                        StateDelta(
                            projection=CLOCK, operation="SET", values=held.model_dump(mode="json")
                        ),
                    ),
                    domain_tags=("operator", "world_time"),
                )
            clock = clock.model_copy(
                update={
                    "conversation_ticks": 0,
                    "conversation_until": 0
                    if combat or clock.conversation_until <= clock.seconds + 1
                    else clock.conversation_until,
                }
            )
        elif jump > 1 or clock.offline_policy == "CATCH_UP":
            limit = _story_limit(state, clock.seconds)
            if limit is not None and limit <= jump:
                jump = limit
                next_due = paced_due
    until = clock.seconds + jump
    if clock.until_seconds is not None:
        until = min(until, clock.until_seconds)
    return advance_result(
        state,
        clock,
        until,
        stable_event_id(proposal),
        next_due=next_due,
        paused=clock.until_seconds is not None and until == clock.until_seconds,
    )


def advance_to(proposal: CommandProposal, state: BranchState) -> CommandResult:
    request = AdvanceRequest.model_validate(proposal.parameters)
    clock = read_clock(state)
    if clock is None or not clock.paused or clock.run_id != proposal.run_id:
        raise ValueError("manual advance requires this run's paused clock")
    if (request.expected_epoch, request.expected_seconds) != (clock.epoch, clock.seconds):
        raise ValueError("clock changed")
    if not clock.seconds < request.to_seconds <= clock.seconds + 86400:
        raise ValueError("advance must be forward and at most one simulated day")
    return advance_result(
        state,
        clock,
        request.to_seconds,
        stable_event_id(proposal),
        conversation_until=0,
        conversation_ticks=0,
    )


def command_definitions() -> tuple[CommandDefinition, ...]:
    return tuple(
        CommandDefinition(
            command_type=name,
            version=version,
            required_capabilities=frozenset(
                {"action.propose", "entity.control"}
                if name != "tabletop.clock.tick"
                else {"action.propose", "world.read"}
            ),
            allowed_branch_kinds=frozenset({BranchKind.CANONICAL, BranchKind.TRIAL}),
            handler=handler,
            request_model=model,
            result_model=ClockResult,
            sensitive_parameters=frozenset({"lease_token"})
            if model is TickRequest
            else frozenset(),
        )
        for name, handler, model, version in (
            ("tabletop.clock.configure", configure, ConfigureRequest, "1.1.0"),
            ("tabletop.clock.tick", tick, TickRequest, "1.11.0"),
            ("tabletop.clock.advance", advance_to, AdvanceRequest, "1.10.0"),
        )
    )
