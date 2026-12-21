"""Private, run-bound intentions and rulings. A ruling never applies a narrated effect."""

from __future__ import annotations

import random
from typing import Annotated, Literal, Self
from uuid import UUID, uuid5

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from domains.tabletop.economy import body
from domains.tabletop.initiative import membership
from domains.tabletop.parties import party_contact
from domains.tabletop.rules import AbilityScores, body_training, capable
from kernel.command_bus import CommandDefinition
from kernel.contracts import BranchKind, CommandProposal, CommandResult, StateDelta
from kernel.event_factory import stable_event_id
from kernel.randomness import ActionRandomness
from kernel.reference_library import Citation
from kernel.state import BranchState, stable_hash

CHECKS = "tabletop.checks"
ATTEMPT = "tabletop.check.attempt"
HELP = "tabletop.check.help"
WITHDRAW = "tabletop.check.withdraw"
RESOLVE = "tabletop.check.resolve"
Ability = Literal["strength", "dexterity", "constitution", "intelligence", "wisdom", "charisma"]
Skill = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, min_length=1, max_length=48, pattern=r"^[A-Za-z][A-Za-z0-9 '-]*$"
    ),
]
Statement = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]
Outcome = Literal[
    "PENDING",
    "WITHDRAWN",
    "IMPOSSIBLE",
    "REFUSED",
    "SUCCESS",
    "COMPLICATION",
    "FAILURE",
    "CLARIFY",
    "UNSUPPORTED",
    "SUGGEST",
]
ActionHint = Literal["SPEAK", "MOVE", "GUARD", "REST", "TRADE", "CAST", "EQUIP", "STABILIZE"]
HINTS = {
    "SPEAK": "You can say this aloud using Command or dialogue.",
    "MOVE": "Choose a direction and use /move to try that step.",
    "GUARD": "Use /guard to try taking a defensive stance.",
    "REST": "Choose a rest using /rest if conditions allow.",
    "TRADE": "Choose an available trade offer to try this exchange.",
    "CAST": "Use /cast with a known spell and its target.",
    "EQUIP": "Use /equip with a weapon you carry.",
    "STABILIZE": "Use /stabilize to try helping a fallen companion.",
}
Question = Literal["GOAL", "METHOD", "TARGET", "STAKES"]
QUESTIONS = {
    "GOAL": "What are you trying to achieve?",
    "METHOD": "How will you try to do that?",
    "TARGET": "Who or what are you acting on?",
    "STAKES": "What are you willing to risk if this goes wrong?",
}


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Attempt(Strict):
    goal: Statement
    method: Statement
    target_id: UUID | None = None
    ask_dm: bool = Field(default=False, strict=True, exclude_if=lambda v: not v)


class Reference(Strict):
    attempt_id: UUID
    participant_id: UUID


class Help(Reference):
    method: Statement


class Test(Strict):
    ability: Ability
    skill: Skill | None = None


class RulingSource(Strict):
    scene_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    model_version: str = Field(min_length=1, max_length=256)
    prompt_version: Literal["adjudicate-1", "adjudicate-2"]
    seed: int
    references: tuple[Citation, ...] = Field(max_length=4)


class Ruling(Reference):
    mode: Literal[
        "AUTOMATIC", "IMPOSSIBLE", "REFUSED", "CHECK", "CLARIFY", "UNSUPPORTED", "SUGGEST"
    ]
    action: ActionHint | None = Field(default=None, exclude_if=lambda v: v is None)
    question: Question | None = Field(default=None, exclude_if=lambda v: v is None)
    source: RulingSource | None = Field(default=None, exclude_if=lambda v: v is None)
    test: Test | None = None
    difficulty: int | None = Field(default=None, strict=True, ge=1, le=40)
    opposition: Test | None = None
    complication_margin: int = Field(default=0, strict=True, ge=0, le=5)
    complication: Statement | None = None

    @model_validator(mode="after")
    def validate_terms(self) -> Self:
        if (self.mode == "SUGGEST") != (self.action is not None):
            raise ValueError("A suggestion requires one supported action.")
        if (self.mode == "CLARIFY") != (self.question is not None):
            raise ValueError("Clarification requires one question.")
        if self.mode == "CHECK":
            if not self.test or (self.difficulty is None) == (self.opposition is None):
                raise ValueError("Checks require an ability and either difficulty or opposition.")
            if bool(self.complication_margin) != bool(self.complication):
                raise ValueError("A complication requires a cost and a margin.")
        elif (
            self.test
            or self.difficulty is not None
            or self.opposition
            or self.complication_margin
            or self.complication
        ):
            raise ValueError("A direct ruling does not use a roll.")
        return self


class Roll(Test):
    dice: tuple[int, ...]
    modifier: int
    proficiency: int
    total: int


class Record(Reference, Attempt):
    voiced: bool = Field(default=False, exclude_if=lambda v: not v)
    action: ActionHint | None = Field(default=None, exclude_if=lambda v: v is None)
    run_id: UUID
    origin: tuple[str, int, int, int]
    helper_id: UUID | None = None
    assistance: Statement | None = None
    outcome: Outcome = "PENDING"
    roll: Roll | None = None
    opposed_roll: Roll | None = None
    threshold: int | None = None
    complication: Statement | None = None
    question: Question | None = Field(default=None, exclude_if=lambda v: v is None)
    source: RulingSource | None = Field(default=None, exclude_if=lambda v: v is None)

    @model_validator(mode="after")
    def valid_guidance(self) -> Record:
        if self.outcome == "CLARIFY" and self.question is None:
            raise ValueError("CLARIFY requires a question")
        if self.outcome == "SUGGEST" and self.action is None:
            raise ValueError("SUGGEST requires an action")
        return self

    def personal(self) -> dict:
        """Only fixed narration and the controller's own roll cross the privacy boundary."""
        data = self.model_dump(mode="json", include={"run_id", "attempt_id", "outcome", "roll"})
        if self.action:
            data["message"] = HINTS[self.action] + " No action has been taken."
        elif self.ask_dm or self.question:
            data["message"] = (
                QUESTIONS[self.question]
                if self.question
                else {
                    "PENDING": "Awaiting a DM ruling. You can withdraw or ask the table DM.",
                    "UNSUPPORTED": (
                        "This effect is unsupported. Try a smaller check, "
                        "use a known action or ask the table DM."
                    ),
                    "WITHDRAWN": "Attempt withdrawn.",
                    "IMPOSSIBLE": "This approach is impossible in the current situation.",
                    "REFUSED": "The request was refused.",
                    "SUCCESS": "The attempt succeeded. No separate world effect has been applied.",
                    "FAILURE": "The attempt failed.",
                    "COMPLICATION": (
                        "Success with a complication. Confirm the cost with the DM first."
                    ),
                }[self.outcome]
            )
        return data


class Result(Reference):
    outcome: Outcome
    summary: str
    roll: Roll | None = None
    opposed_roll: Roll | None = None
    threshold: int | None = None
    complication: Statement | None = None
    randomness: ActionRandomness | None = None


def slot(run: UUID, person: UUID) -> UUID:
    return uuid5(run, f"check:{person}")


def latest(state: BranchState, run: UUID, person: UUID) -> Record | None:
    raw = state.projections.get(CHECKS, {}).get(str(slot(run, person)))
    return Record.model_validate(raw) if raw else None


def pending(state: BranchState, run: UUID, ref: Reference) -> Record:
    row = latest(state, run, ref.participant_id)
    if not row or row.outcome != "PENDING" or row.run_id != run or row.attempt_id != ref.attempt_id:
        raise ValueError("Check unavailable.")
    return row


def position(state: BranchState, person: UUID) -> tuple[str, int, int, int]:
    row = body(state, person)
    if not capable(row):
        raise ValueError("Participant unavailable.")
    place = state.projections.get("tabletop.spatial.positions", {}).get(str(person), row)
    if "x" not in place or "y" not in place:
        raise ValueError("Missing position.")
    return (
        str(place.get("zone_id", "world")),
        int(place["x"]),
        int(place["y"]),
        int(place.get("z", 0)),
    )


def validate_scene(state: BranchState, row: Record) -> None:
    if position(state, row.participant_id) != row.origin:
        raise ValueError("The participant moved. Withdraw and try again.")
    encounter = membership(state, row.participant_id)
    if encounter and encounter.run_id != row.run_id:
        raise ValueError("Participant unavailable.")
    for other in (row.target_id, row.helper_id):
        if other:
            party_contact(state, row.participant_id, other)
            if membership(state, other) != encounter:
                raise ValueError("Participants are in separate encounters.")


def ruling_facts(state: BranchState, row: Record) -> dict:
    """The context used at inference is recomputed by the handler under the write lock."""
    from domains.tabletop.spatial.perception import GridSpatialPerceptionResolver

    validate_scene(state, row)
    positions = state.projections.get("tabletop.spatial.positions", {})
    entities = state.projections.get("tabletop.entities", {})
    clock = state.projections.get("tabletop.clock", {}).get("singleton", {})
    if clock.get("paused") or (clock.get("run_id") and str(clock["run_id"]) != str(row.run_id)):
        raise ValueError("Inactive clock.")
    sight = GridSpatialPerceptionResolver().visible_entities(state, row.participant_id)
    subjects = {}
    for role, person in (
        ("actor", row.participant_id),
        ("target", row.target_id),
        ("helper", row.helper_id),
    ):
        if person:
            sheet = body(state, person)
            subjects[role] = {
                "position": position(state, person),
                **{
                    k: sheet[k]
                    for k in (
                        "ability_scores",
                        "trained_skills",
                        "proficiency_bonus",
                        "hp",
                        "conditions",
                        "inventory",
                        "equipped_weapon",
                        "level",
                    )
                    if k in sheet
                },
            }
    nearby = []
    for person, confidence in sorted(sight.items(), key=lambda pair: str(pair[0])):
        if person == row.participant_id:
            continue
        key = str(person)
        other = entities.get(key, {})
        place = positions.get(key, other)
        nearby.append(
            {
                "position": {k: place[k] for k in ("x", "y", "z", "zone_id") if k in place},
                "name": other.get("name") if confidence >= 0.5 else None,
                "hp": other.get("hp") if confidence >= 0.8 else None,
            }
        )
        if len(nearby) == 16:
            break
    return {
        "request": row.model_dump(mode="json", exclude={"source"}),
        "subjects": subjects,
        "visible": nearby,
        "campaign": state.projections.get("tabletop.campaign.definition", {})
        .get("singleton", {})
        .get("title"),
        "encounter": str(membership(state, row.participant_id)),
    }


def change(row: Record, summary: str) -> CommandResult:
    result = Result(
        attempt_id=row.attempt_id,
        participant_id=row.participant_id,
        outcome=row.outcome,
        summary=summary,
        roll=row.roll,
        opposed_roll=row.opposed_roll,
        threshold=row.threshold,
        complication=row.complication,
    )
    return CommandResult(
        result=result.model_dump(mode="json"),
        deltas=(
            StateDelta(
                projection=CHECKS,
                entity_id=slot(row.run_id, row.participant_id),
                operation="SET",
                values=row.model_dump(mode="json"),
            ),
        ),
        domain_tags=("tabletop", "check"),
    )


def participate(p: CommandProposal, state: BranchState) -> CommandResult:
    person = p.embodied_entity_id
    if person is None:
        raise ValueError("Requires a controlled participant.")
    if p.command_type == ATTEMPT:
        args = Attempt.model_validate(p.parameters)
        previous = latest(state, p.run_id, person)
        if previous and previous.outcome == "PENDING":
            raise ValueError("Resolve or withdraw the current intention first.")
        row = Record(
            **args.model_dump(),
            participant_id=person,
            attempt_id=stable_event_id(p),
            run_id=p.run_id,
            origin=position(state, person),
        )
        validate_scene(state, row)
        return change(row, "Attempt recorded. Awaiting a ruling.")
    if p.command_type == HELP:
        help_request = Help.model_validate(p.parameters)
        row = pending(state, p.run_id, help_request)
        if row.helper_id or person in {row.target_id, row.participant_id}:
            raise ValueError("Assistance unavailable.")
        row = row.model_copy(update={"helper_id": person, "assistance": help_request.method})
        validate_scene(state, row)
        return change(row, "Help offered for this attempt.")
    row = pending(state, p.run_id, Reference.model_validate(p.parameters))
    if person == row.participant_id:
        return change(row.model_copy(update={"outcome": "WITHDRAWN"}), "Attempt withdrawn.")
    if person == row.helper_id:
        return change(
            row.model_copy(update={"helper_id": None, "assistance": None}), "Help withdrawn."
        )
    raise ValueError("Check unavailable.")


def roll(rng: random.Random, entity: dict, test: Test, assisted: bool = False) -> Roll:
    scores = AbilityScores.model_validate(entity.get("ability_scores", {}))
    modifier = (getattr(scores, test.ability) - 10) // 2
    trained = {s.casefold() for s in entity.get("trained_skills", ()) if isinstance(s, str)}
    bonus = (
        body_training(entity).proficiency_bonus
        if test.skill and test.skill.casefold() in trained
        else 0
    )
    dice = tuple(rng.randint(1, 20) for _ in range(2 if assisted else 1))
    return Roll(
        **test.model_dump(),
        dice=dice,
        modifier=modifier,
        proficiency=bonus,
        total=max(dice) + modifier + bonus,
    )


def resolve(p: CommandProposal, state: BranchState) -> CommandResult:
    if p.embodied_entity_id is not None:
        raise ValueError("A ruling is a DM action.")
    rule = Ruling.model_validate(p.parameters)
    row = pending(state, p.run_id, rule)
    validate_scene(state, row)
    if rule.source:
        if not row.ask_dm or stable_hash(ruling_facts(state, row)) != rule.source.scene_hash:
            raise ValueError("The scene changed before this ruling.")
    row = row.model_copy(
        update={"question": rule.question, "action": rule.action, "source": rule.source}
    )
    if rule.mode != "CHECK":
        outcome: Outcome = "SUCCESS" if rule.mode == "AUTOMATIC" else rule.mode
        return change(row.model_copy(update={"outcome": outcome}), f"Ruling: {outcome.lower()}.")
    if p.seed is None or not rule.test:
        raise ValueError("Missing trusted roll.")
    rng = random.Random(p.seed)
    actor = roll(rng, body(state, row.participant_id), rule.test, row.helper_id is not None)
    opposed = None
    threshold = rule.difficulty
    if rule.opposition:
        if not row.target_id:
            raise ValueError("Opposition requires a declared target.")
        opposed = roll(rng, body(state, row.target_id), rule.opposition)
        threshold = opposed.total + 1
    assert threshold is not None
    gap = threshold - actor.total
    outcome = (
        "SUCCESS" if gap <= 0 else "COMPLICATION" if gap <= rule.complication_margin else "FAILURE"
    )
    updated = row.model_copy(
        update={
            "roll": actor,
            "opposed_roll": opposed,
            "threshold": threshold,
            "outcome": outcome,
            "complication": rule.complication if outcome == "COMPLICATION" else None,
        }
    )
    return change(updated, f"Check: {outcome.lower()}. No follow-up effects applied.")


def command_definitions() -> tuple[CommandDefinition, ...]:
    return tuple(
        CommandDefinition(
            command_type=name,
            required_capabilities=frozenset(
                {"action.propose", "entity.control", "world.read.all"}
                if name == RESOLVE
                else {"action.propose", "entity.act"}
            ),
            allowed_branch_kinds=frozenset({BranchKind.CANONICAL, BranchKind.TRIAL}),
            handler=resolve if name == RESOLVE else participate,
            request_model=request,
            result_model=Result,
            requires_controlled_entity=name != RESOLVE,
            uses_randomness=name == RESOLVE,
            sensitive_parameters=frozenset(
                {"goal", "method", "complication", "source"}.intersection(request.model_fields)
            ),
        )
        for name, request in (
            (ATTEMPT, Attempt),
            (HELP, Help),
            (WITHDRAW, Reference),
            (RESOLVE, Ruling),
        )
    )
