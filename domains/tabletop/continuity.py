"""Concurrent embodied behavior. Private plans and interpretations never enter this projection."""

from __future__ import annotations

import uuid
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from domains.tabletop.rules import incapacitated
from kernel.command_bus import CommandDefinition
from kernel.contracts import BranchKind, CommandProposal, CommandResult, StateDelta
from kernel.perception_contracts import EventEmission, SensoryModality, SpatialAnchor
from kernel.state import BranchState

PROJECTION = "tabletop.occupations"
COMMAND = "tabletop.activity.perform"
MENU = "Perform an activity"
# Resource tokens are physical. Attention is a separate, divisible capacity.
# The weights define compatibility, not a claim about human psychology.
WORK: dict[str, tuple[str, int]] = {
    "eat": ("hand", 1),
    "drink": ("hand mouth", 1),
    "sit": ("legs", 0),
    "rest": ("legs", 0),
    "sleep": ("legs mouth eyes left right", 4),
    "read": ("eyes hand", 2),
    "study": ("eyes hand", 3),
    "cook": ("hand station", 2),
    "craft": ("left right station", 2),
    "shop": ("hand", 2),
    "train": ("legs hand", 2),
    "watch": ("eyes", 1),
    "listen": ("", 1),
    "hold": ("hand", 0),
    "work": ("hand station", 2),
    "walk": ("legs", 1),
    "speak": ("mouth", 1),
    "perform": ("mouth", 1),
    "socialize": ("", 1),
    "wait": ("", 0),
    "prepare food": ("hand station", 2),
    "nod": ("head", 0),
    "shake head": ("head", 0),
    "raise eyebrow": ("brow", 0),
    "smile": ("face", 0),
    "frown": ("face", 0),
    "laugh": ("face", 1),
    "look away": ("eyes", 1),
    "make eye contact": ("eyes", 1),
    "glance": ("eyes", 1),
    "point": ("hand", 0),
    "shrug": ("shoulders", 0),
    "stand": ("legs", 0),
    "raise fist": ("hand", 0),
    "set down": ("hand", 0),
    "signal": ("hand", 0),
}


class Intent(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    kind: str
    op: Literal["start", "pause", "resume", "cancel", "finish"] = "start"
    seconds: int | None = Field(default=None, gt=0, strict=True)
    hand: Literal["left", "right"] | None = None
    recurring: bool = False
    interruptible: bool = True

    @model_validator(mode="after")
    def check(self) -> Intent:
        if self.kind not in WORK:
            raise ValueError("unknown behavior")
        if self.hand and "hand" not in WORK[self.kind][0]:
            raise ValueError("no hand selection")
        if self.recurring and not self.seconds:
            raise ValueError("period required")
        return self

    def key(self) -> str:
        return self.kind + (":" + self.hand if self.hand else "")


class Job(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    intent: Intent
    start: int
    since: int
    bank: int = 0
    paused: bool = False
    uses: tuple[str, ...] = ()

    def elapsed(self, now: int) -> int:
        return self.bank + (0 if self.paused else max(0, now - self.since))

    def complete(self, now: int) -> bool:
        return (
            not self.intent.recurring
            and self.intent.seconds is not None
            and self.elapsed(now) >= self.intent.seconds
        )

    def visible(self, now: int) -> dict:
        progress = self.elapsed(now)
        period = self.intent.seconds
        cycle = 0
        if self.intent.recurring and period:
            cycle, progress = divmod(progress, period)
        return dict(
            kind=self.intent.kind,
            elapsed=progress,
            paused=self.paused,
            cycles=cycle,
            hands=[k for k in self.uses if k in ("left", "right")],
        )


class Body(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    jobs: dict[str, Job] = Field(default_factory=dict)

    def current(self, now: int) -> dict[str, Job]:
        return {k: j for k, j in self.jobs.items() if not j.complete(now)}

    def visible(self, now: int) -> list[dict]:
        return [j.visible(now) for _, j in sorted(self.current(now).items())]

    def change(self, now: int, p: Intent) -> Body:
        jobs = self.current(now)
        key = p.key()
        prior = jobs.get(key)
        if p.op != "start":
            if not prior:
                raise ValueError("activity absent")
            if p.op in ("pause", "cancel") and not prior.intent.interruptible:
                raise ValueError("activity cannot be interrupted")
            if p.op == "pause":
                if prior.paused:
                    raise ValueError("already paused")
                jobs[key] = prior.model_copy(update=dict(bank=prior.elapsed(now), paused=True))
            elif p.op == "resume":
                if not prior.paused:
                    raise ValueError("already running")
                jobs[key] = prior.model_copy(update=dict(since=now, paused=False))
            else:
                if p.op == "finish" and prior.intent.seconds and not prior.intent.recurring:
                    raise ValueError("work remaining")
                del jobs[key]
        else:
            if prior:
                raise ValueError("already active")
            used = {k for j in jobs.values() if not j.paused for k in j.uses}
            resources = WORK[p.kind][0].split()
            if "hand" in resources:
                resources[resources.index("hand")] = p.hand or (
                    "right" if "left" in used else "left"
                )
            jobs[key] = Job(intent=p, start=now, since=now, uses=tuple(resources))
        tokens = [t for j in jobs.values() if not j.paused for t in j.uses]
        attention = sum(WORK[j.intent.kind][1] for j in jobs.values() if not j.paused)
        if len(set(tokens)) != len(tokens) or attention > 4:
            raise ValueError("occupied resource or attention")
        return Body(jobs=jobs)


def occupations(state: BranchState, entity: uuid.UUID) -> Body:
    record = state.projections.get(PROJECTION, {}).get(str(entity), {})
    clock = state.projections.get("tabletop.clock", {}).get("singleton", {})
    if not clock.get("continuous") or record.get("run") != str(clock.get("run_id")):
        return Body()
    return Body.model_validate(record.get("body", {}))


def compatible(state: BranchState, proposal: CommandProposal, now: int) -> None:
    entity = proposal.embodied_entity_id
    if not entity:
        return
    kind = {"tabletop.dialogue.speak": "speak", "tabletop.spatial.move": "walk"}.get(
        proposal.command_type
    )
    if kind:
        body = occupations(state, entity)
        job = body.current(now).get(kind)
        if not job or job.paused:
            body.change(now, Intent(kind=kind))


class Result(BaseModel):
    kind: str
    op: str
    summary: str


def perform(proposal: CommandProposal, state: BranchState) -> CommandResult:
    entity = proposal.embodied_entity_id
    clock = state.projections.get("tabletop.clock", {}).get("singleton", {})
    person = state.projections.get("tabletop.entities", {}).get(str(entity), {})
    if (
        not entity
        or not clock.get("continuous")
        or clock["paused"]
        or str(clock["run_id"]) != str(proposal.run_id)
        or not person
        or person.get("hp", 0) <= 0
        or incapacitated(person)
    ):
        raise ValueError("behavior unavailable")
    p = Intent.model_validate(proposal.parameters)
    after = occupations(state, entity).change(clock["seconds"], p)
    return CommandResult(
        result=dict(kind=p.kind, op=p.op, summary=f"{p.op} {p.kind}"),
        deltas=(
            StateDelta(
                projection=PROJECTION,
                entity_id=entity,
                operation="SET",
                values=dict(run=str(proposal.run_id), body=after.model_dump(mode="json")),
            ),
        ),
        domain_tags=("tabletop", "activity"),
    )


def emit(
    proposal: CommandProposal, result: CommandResult, before: BranchState, after: BranchState
) -> EventEmission:
    return EventEmission(
        anchor=SpatialAnchor(entity_id=proposal.embodied_entity_id, phase="BEFORE"),
        modalities=(SensoryModality.SIGHT,),
        allowed_payload_fields=("kind", "op", "summary"),
        reason_codes=("visible.behavior",),
        intensity=1.0,
        max_range=8.0,
    )


def definition() -> CommandDefinition:
    return CommandDefinition(
        command_type=COMMAND,
        required_capabilities=frozenset({"action.propose", "entity.act"}),
        allowed_branch_kinds=frozenset({BranchKind.CANONICAL, BranchKind.TRIAL}),
        handler=perform,
        request_model=Intent,
        result_model=Result,
        requires_controlled_entity=True,
        emission_builder=emit,
    )
