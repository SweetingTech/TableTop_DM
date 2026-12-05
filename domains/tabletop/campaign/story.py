"""Authored story opportunities and physical world events on the campaign clock."""

from __future__ import annotations

import uuid
from graphlib import CycleError, TopologicalSorter
from typing import Annotated, Literal, Self

from pydantic import Field, StringConstraints, model_validator

from domains.tabletop.campaign.faction_plans import (
    FACTIONS,
    STOCKS,
    FactionState,
    faction_rows,
    read_factions,
    starting_stock,
)
from domains.tabletop.campaign.setup import (
    DEFINITION,
    ENTITIES,
    POSITIONS,
    ZONES,
    Label,
    SetupModel,
)
from domains.tabletop.parties import PARTIES
from domains.tabletop.rules import capable, dead
from domains.tabletop.spatial.perception import GridSpatialPerceptionResolver
from kernel.command_bus import CommandDefinition
from kernel.contracts import BranchKind, CommandProposal, CommandResult, StateDelta
from kernel.errors import AuthorizationDenied
from kernel.event_factory import stable_event_id
from kernel.state import BranchState

STORY = "tabletop.campaign.story"
DIRECTOR = "tabletop.campaign.director"
CONFIGURE = "tabletop.campaign.configure_story"
CHOOSE = "tabletop.campaign.choose"

Seconds = Annotated[int, Field(strict=True, ge=0, le=2**53 - 1)]
Strength = Literal["OPPORTUNITY", "REQUIRED_EVENT", "FIXED_SCENE"]
Stage = Literal["PENDING", "OFFERED", "COMPLETED", "MISSED", "CONFLICT"]


class Participant(SetupModel):
    entity_id: uuid.UUID
    role: Literal["INFORMANT", "REQUIRED", "INVITED"]
    party_id: uuid.UUID | None = None


class Prerequisite(SetupModel):
    scene_id: Label
    choice_id: Label | None = None


class FactionTrigger(SetupModel):
    faction_id: Label
    item: Label
    minimum: Annotated[int, Field(strict=True, ge=1, le=1_000_000)]


class ChoiceView(SetupModel):
    choice_id: Label
    text: Label


class Choice(ChoiceView):
    ending: Label | None = None


class Clue(SetupModel):
    kind: Literal["CLUE"]
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=600)]
    choices: tuple[Choice, ...] = Field(min_length=1, max_length=8)


class Raid(SetupModel):
    kind: Literal["RAID"]
    attacker: Label
    defender: Label
    item: Label
    units: Annotated[int, Field(strict=True, ge=1, le=100)]


class SetPiece(SetupModel):
    scene_id: Label
    title: Label
    strength: Strength
    location_id: uuid.UUID
    opens_seconds: Seconds
    deadline_seconds: Seconds
    prerequisites: tuple[Prerequisite, ...] = Field(default=(), max_length=8)
    faction_trigger: FactionTrigger | None = None
    participants: tuple[Participant, ...] = Field(default=(), max_length=16)
    effect: Annotated[Clue | Raid, Field(discriminator="kind")]

    @model_validator(mode="after")
    def valid_scene(self) -> Self:
        if self.deadline_seconds <= self.opens_seconds:
            raise ValueError("a set piece must have time to resolve after its trigger")
        if self.strength == "REQUIRED_EVENT":
            if not isinstance(self.effect, Raid) or self.participants:
                raise ValueError("required events must be independent of character participation")
        elif not isinstance(self.effect, Clue) or not any(
            participant.role == "INFORMANT" for participant in self.participants
        ):
            raise ValueError("choice scenes require a clue and at least one informant")
        required = any(participant.role == "REQUIRED" for participant in self.participants)
        if (self.strength == "FIXED_SCENE") != required:
            raise ValueError("fixed scenes require named presence; other scene types cannot")
        if isinstance(self.effect, Clue):
            keys = {choice.choice_id for choice in self.effect.choices}
            if len(keys) != len(self.effect.choices):
                raise ValueError("scene choices must have distinct IDs")
        return self


class StoryDefinition(SetupModel):
    schema_version: Literal[1] = 1
    set_pieces: tuple[SetPiece, ...] = Field(min_length=1, max_length=32)


class ConfigureStory(SetupModel):
    definition: StoryDefinition


class StoryReceipt(SetupModel):
    schema_version: Literal[1]
    set_piece_count: int


class ChooseRoute(SetupModel):
    scene_id: Label
    choice_id: Label


class ChoiceReceipt(ChooseRoute):
    ending: str | None = None


class StoryProgress(SetupModel):
    stage: Stage = "PENDING"
    seconds: int | None = None
    reason: str | None = None
    choice_id: str | None = None
    event_id: uuid.UUID | None = None
    entity_id: uuid.UUID | None = None
    transferred_units: int | None = None


class Director(SetupModel):
    scenes: dict[str, StoryProgress]
    threat: int = 0
    ending: str | None = None


class StoryOutcome(SetupModel):
    scene_id: str
    progress: StoryProgress


class StoryOffer(SetupModel):
    scene_id: str
    title: str
    clue: str
    choices: tuple[ChoiceView, ...]
    informant_ids: tuple[uuid.UUID, ...] = Field(default=(), exclude=True)


def loaded_story(state: BranchState) -> tuple[StoryDefinition, Director] | None:
    definition = state.projections.get(STORY, {}).get("singleton")
    if definition is None:
        return None
    return (
        StoryDefinition.model_validate(definition),
        Director.model_validate(state.projections[DIRECTOR]["singleton"]),
    )


def story_order(definition: StoryDefinition) -> tuple[str, ...]:
    return tuple(
        TopologicalSorter(
            {
                scene.scene_id: [row.scene_id for row in scene.prerequisites]
                for scene in definition.set_pieces
            }
        ).static_order()
    )


def configure_story(proposal: CommandProposal, state: BranchState) -> CommandResult:
    if proposal.input_origin != "OPERATOR" or proposal.embodied_entity_id is not None:
        raise AuthorizationDenied("story configuration requires operator authority")
    if not state.projections.get(DEFINITION):
        raise ValueError("install a campaign definition first")
    if state.projections.get(STORY):
        raise ValueError("a story definition is already installed on this timeline")
    definition = ConfigureStory.model_validate(proposal.parameters).definition
    scenes = {scene.scene_id: scene for scene in definition.set_pieces}
    if len(scenes) != len(definition.set_pieces):
        raise ValueError("story scene IDs must be distinct")
    zones = state.projections.get(ZONES, {})
    bodies = state.projections.get(ENTITIES, {})
    parties = state.projections.get(PARTIES, {})
    factions = read_factions(state)
    for scene in definition.set_pieces:
        if str(scene.location_id) not in zones:
            raise ValueError("a set piece references an unknown location")
        if any(
            str(row.entity_id) not in bodies
            or (row.party_id is not None and str(row.party_id) not in parties)
            for row in scene.participants
        ):
            raise ValueError("a set piece references an unknown participant or party")
        if isinstance(scene.effect, Raid) and (
            scene.effect.attacker == scene.effect.defender
            or {scene.effect.attacker, scene.effect.defender}.difference(factions)
        ):
            raise ValueError("a raid needs two defined opposing factions")
        if scene.faction_trigger and scene.faction_trigger.faction_id not in factions:
            raise ValueError("a story trigger references an unknown faction")
        for requirement in scene.prerequisites:
            source = scenes.get(requirement.scene_id)
            if (
                source is None
                or source.opens_seconds >= scene.deadline_seconds
                or (
                    requirement.choice_id is not None
                    and (
                        not isinstance(source.effect, Clue)
                        or requirement.choice_id
                        not in {row.choice_id for row in source.effect.choices}
                    )
                )
            ):
                raise ValueError("a set piece has an invalid prerequisite")
    try:
        order = story_order(definition)
    except CycleError as error:
        raise ValueError("story prerequisites form a cycle") from error
    director = Director(scenes={key: StoryProgress() for key in order})
    return CommandResult(
        result=StoryReceipt(
            schema_version=definition.schema_version, set_piece_count=len(scenes)
        ).model_dump(),
        deltas=(
            StateDelta(
                projection=STORY, operation="SET", values=definition.model_dump(mode="json")
            ),
            StateDelta(
                projection=DIRECTOR, operation="SET", values=director.model_dump(mode="json")
            ),
        ),
        domain_tags=("tabletop", "operator", "story_configuration"),
    )


def in_location(state: BranchState, entity_id: uuid.UUID, location_id: uuid.UUID) -> bool:
    key = str(entity_id)
    body = state.projections.get(ENTITIES, {}).get(key, {})
    place = state.projections.get(POSITIONS, {}).get(key, body)
    return capable(body) and str(place.get("zone_id")) == str(location_id)


def participant_available(state: BranchState, row: Participant) -> bool:
    body = state.projections.get(ENTITIES, {}).get(str(row.entity_id))
    if body is None or dead(body):
        return False
    if row.party_id is None:
        return True
    party = state.projections.get(PARTIES, {}).get(str(row.party_id), {})
    return str(row.entity_id) in party.get("member_ids", ())


def visible_offers(state: BranchState, observer: uuid.UUID) -> tuple[StoryOffer, ...]:
    active = loaded_story(state)
    if active is None:
        return ()
    definition, director = active
    visible = None
    offers: list[StoryOffer] = []
    for scene in definition.set_pieces:
        if (
            director.scenes[scene.scene_id].stage != "OFFERED"
            or not isinstance(scene.effect, Clue)
            or not in_location(state, observer, scene.location_id)
        ):
            continue
        invitations = tuple(row for row in scene.participants if row.role == "INVITED")
        if invitations and not any(
            row.entity_id == observer and participant_available(state, row) for row in invitations
        ):
            continue
        if any(
            row.role == "REQUIRED"
            and (
                not participant_available(state, row)
                or not in_location(state, row.entity_id, scene.location_id)
            )
            for row in scene.participants
        ):
            continue
        if visible is None:
            visible = GridSpatialPerceptionResolver().visible_entities(state, observer, max_range=2)
        informants = tuple(
            row.entity_id
            for row in scene.participants
            if row.role == "INFORMANT"
            and row.entity_id != observer
            and visible.get(row.entity_id, 0) >= 0.5
            and participant_available(state, row)
            and in_location(state, row.entity_id, scene.location_id)
        )
        if informants:
            offers.append(
                StoryOffer(
                    scene_id=scene.scene_id,
                    title=scene.title,
                    clue=scene.effect.text,
                    choices=tuple(
                        ChoiceView(choice_id=choice.choice_id, text=choice.text)
                        for choice in scene.effect.choices
                    ),
                    informant_ids=informants,
                )
            )
    return tuple(offers)


def choose_route(proposal: CommandProposal, state: BranchState) -> CommandResult:
    request = ChooseRoute.model_validate(proposal.parameters)
    active = loaded_story(state)
    observer = proposal.embodied_entity_id
    if active is None or observer is None:
        raise ValueError("story opportunity is unavailable")
    definition, director = active
    if not any(offer.scene_id == request.scene_id for offer in visible_offers(state, observer)):
        raise ValueError("story opportunity is unavailable")
    scene = next(row for row in definition.set_pieces if row.scene_id == request.scene_id)
    assert isinstance(scene.effect, Clue)
    choice = next((row for row in scene.effect.choices if row.choice_id == request.choice_id), None)
    if choice is None:
        raise ValueError("story opportunity or choice is unavailable")
    if choice.ending is not None and director.ending is not None:
        raise ValueError("this story already has an ending")
    now = state.projections.get("tabletop.clock", {}).get("singleton", {}).get("seconds", 0)
    completed = StoryProgress(
        stage="COMPLETED",
        seconds=now,
        choice_id=choice.choice_id,
        event_id=stable_event_id(proposal),
        entity_id=observer,
    )
    updated = director.model_copy(
        update={
            "scenes": {**director.scenes, request.scene_id: completed},
            "ending": choice.ending or director.ending,
        }
    )
    return CommandResult(
        result=ChoiceReceipt(**request.model_dump(), ending=choice.ending).model_dump(),
        deltas=(
            StateDelta(
                projection=DIRECTOR, operation="SET", values=updated.model_dump(mode="json")
            ),
        ),
        domain_tags=("tabletop", "director", "story_choice"),
    )


def boundaries(state: BranchState, start: int, stop: int) -> set[int]:
    active = loaded_story(state)
    if active is None:
        return set()
    definition, director = active
    return {
        boundary
        for scene in definition.set_pieces
        if director.scenes[scene.scene_id].stage in {"PENDING", "OFFERED"}
        for boundary in (scene.opens_seconds, scene.deadline_seconds)
        if start < boundary <= stop
    }


def raid_stock(
    state: BranchState, scene: SetPiece, raid: Raid, factions: dict[str, FactionState]
) -> int:
    attacker = factions[raid.attacker]
    defender = factions[raid.defender].faction
    if scene.location_id not in defender.territory or not any(
        in_location(state, member, scene.location_id) for member in attacker.faction.members
    ):
        return 0
    stock = starting_stock(state, scene.location_id)
    resources = dict(attacker.faction.resources)
    current = resources.get(raid.item, 0)
    if raid.item not in resources and len(resources) >= 32:
        return 0
    taken = min(raid.units, stock.get(raid.item, 0), 1_000_000 - current)
    if taken <= 0:
        return 0
    stock[raid.item] -= taken
    resources[raid.item] = current + taken
    factions[raid.attacker] = attacker.model_copy(
        update={
            "revision": attacker.revision + 1,
            "faction": attacker.faction.model_copy(update={"resources": resources}),
        }
    )
    state.projections.setdefault(STOCKS, {})[str(scene.location_id)] = {"resources": stock}
    state.projections.setdefault(FACTIONS, {})["singleton"] = faction_rows(factions)
    return taken


def next_scene(
    state: BranchState,
    scene: SetPiece,
    stages: dict[str, StoryProgress],
    factions: dict[str, FactionState],
    now: int,
) -> StoryProgress | None:
    current = stages[scene.scene_id]
    if current.stage not in {"PENDING", "OFFERED"} or now < scene.opens_seconds:
        return None
    failure: Stage = "MISSED" if scene.strength == "OPPORTUNITY" else "CONFLICT"
    for requirement in scene.prerequisites:
        original = stages[requirement.scene_id]
        if original.stage in {"MISSED", "CONFLICT"}:
            return StoryProgress(stage=failure, seconds=now, reason="PREREQUISITE_FAILED")
        if original.stage == "COMPLETED" and requirement.choice_id is not None:
            if original.choice_id != requirement.choice_id:
                return StoryProgress(stage="MISSED", seconds=now, reason="ALTERNATIVE_ROUTE")
    if now >= scene.deadline_seconds:
        return StoryProgress(stage=failure, seconds=now, reason="DEADLINE")
    if any(stages[row.scene_id].stage != "COMPLETED" for row in scene.prerequisites):
        return None
    trigger = scene.faction_trigger
    if trigger and factions[trigger.faction_id].faction.resources.get(trigger.item, 0) < (
        trigger.minimum
    ):
        return None
    if isinstance(scene.effect, Raid):
        taken = raid_stock(state, scene, scene.effect, factions)
        if taken:
            return StoryProgress(stage="COMPLETED", seconds=now, transferred_units=taken)
        return None

    for role in ("INFORMANT", "INVITED"):
        group = tuple(row for row in scene.participants if row.role == role)
        if group and not any(participant_available(state, row) for row in group):
            return StoryProgress(stage=failure, seconds=now, reason="PARTICIPANTS_UNAVAILABLE")
    required = tuple(row for row in scene.participants if row.role == "REQUIRED")
    if any(not participant_available(state, row) for row in required):
        return StoryProgress(
            stage="CONFLICT", seconds=now, reason="REQUIRED_PARTICIPANT_UNAVAILABLE"
        )
    if any(not in_location(state, row.entity_id, scene.location_id) for row in required):
        return None
    if current.stage == "PENDING":
        return StoryProgress(stage="OFFERED", seconds=now)
    return None


def advance_story(
    state: BranchState, now: int, event_id: uuid.UUID | None
) -> tuple[StoryOutcome, ...]:
    active = loaded_story(state)
    if active is None:
        return ()
    definition, director = active
    scenes = {scene.scene_id: scene for scene in definition.set_pieces}
    factions = read_factions(state)
    stages = dict(director.scenes)
    outcomes = []
    threat = director.threat
    for key in story_order(definition):
        scene = scenes[key]
        progress = next_scene(state, scene, stages, factions, now)
        if progress is None:
            continue
        progress = progress.model_copy(update={"event_id": event_id})
        stages[key] = progress
        outcomes.append(StoryOutcome(scene_id=key, progress=progress))
        if progress.stage == "COMPLETED" and isinstance(scene.effect, Raid):
            threat += 1
    if outcomes:
        state.projections[DIRECTOR]["singleton"] = director.model_copy(
            update={"scenes": stages, "threat": threat}
        ).model_dump(mode="json")
    return tuple(outcomes)


def command_definitions() -> tuple[CommandDefinition, ...]:
    return (
        CommandDefinition(
            command_type=CONFIGURE,
            required_capabilities=frozenset({"action.propose", "world.read.all", "entity.control"}),
            allowed_branch_kinds=frozenset({BranchKind.CANONICAL}),
            handler=configure_story,
            request_model=ConfigureStory,
            result_model=StoryReceipt,
            sensitive_parameters=frozenset({"definition"}),
        ),
        CommandDefinition(
            command_type=CHOOSE,
            required_capabilities=frozenset({"action.propose", "entity.act"}),
            allowed_branch_kinds=frozenset({BranchKind.CANONICAL}),
            handler=choose_route,
            request_model=ChooseRoute,
            result_model=ChoiceReceipt,
            requires_controlled_entity=True,
        ),
    )
