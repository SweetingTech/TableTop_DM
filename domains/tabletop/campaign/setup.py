"""Install a campaign and admit late arrivals through authorized kernel commands."""

from __future__ import annotations

import uuid
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from domains.tabletop.entities import SpawnEntityRequest, spawn
from domains.tabletop.rules import capable
from domains.tabletop.spatial.models import SpatialPosition, SpatialZone
from kernel.command_bus import CommandDefinition
from kernel.contracts import BranchKind, CommandProposal, CommandResult, EntityMutation, StateDelta
from kernel.errors import AuthorizationDenied
from kernel.state import BranchState

SETUP = "tabletop.campaign.setup"
ARRIVE = "tabletop.campaign.arrive"
DEFINITION = "tabletop.campaign.definition"
ENTITIES = "tabletop.entities"
POSITIONS = "tabletop.spatial.positions"
ZONES = "tabletop.spatial.zones"

Label = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
Zone = uuid.UUID | Literal["world"]
Coordinate = Annotated[int, Field(strict=True, ge=-(2**31), le=2**31 - 1)]
Amount = Annotated[int, Field(strict=True, ge=0, le=1_000_000)]
Stock = Annotated[dict[Label, Amount], Field(max_length=32)]


class SetupModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Location(SpatialZone):
    model_config = ConfigDict(extra="forbid", frozen=True)

    zone_id: uuid.UUID
    name: Label
    resources: Stock = Field(default_factory=dict)


class Placement(SetupModel):
    entity_id: uuid.UUID
    zone_id: Zone = "world"
    x: Coordinate
    y: Coordinate
    z: Coordinate = 0


class ArrivalOrigin(SetupModel):
    x: Coordinate
    y: Coordinate
    z: Coordinate = 0


class Arrival(Placement):
    expected_origin: ArrivalOrigin


class ArrivalRequest(SetupModel):
    campaign_id: uuid.UUID
    arrivals: tuple[Arrival, ...] = Field(min_length=1, max_length=32)


class ArrivalResult(SetupModel):
    campaign_id: uuid.UUID
    characters_placed: int


class Resident(Placement):
    name: Label
    max_hp: Annotated[int, Field(strict=True, ge=1, le=10_000)] = 10
    armor: Annotated[int, Field(strict=True, ge=0, le=100)] = 10
    speed: Annotated[int, Field(strict=True, ge=0, le=100)] = 6
    max_mana: Amount = 0
    gold: Amount = 0
    inventory: Stock = Field(default_factory=dict)


class Faction(SetupModel):
    faction_id: Label
    name: Label
    members: tuple[uuid.UUID, ...] = Field(default=(), max_length=64)
    leader_id: uuid.UUID | None = None
    territory: tuple[Zone, ...] = Field(default=(), max_length=32)
    goals: tuple[Label, ...] = Field(default=(), max_length=16)
    gold: Amount = 0
    resources: Stock = Field(default_factory=dict)


class Deity(SetupModel):
    deity_id: Label
    name: Label
    domains: tuple[Label, ...] = Field(min_length=1, max_length=12)
    motives: tuple[Label, ...] = Field(default=(), max_length=16)
    followers: tuple[uuid.UUID, ...] = Field(default=(), max_length=64)


class Relationship(SetupModel):
    subject_id: uuid.UUID
    target_id: uuid.UUID
    kind: Label


class Conflict(SetupModel):
    conflict_id: Label
    title: Label
    factions: tuple[Label, ...] = Field(min_length=2, max_length=16)
    location_id: Zone | None = None


class WorldDefinition(SetupModel):
    schema_version: Literal[1] = 1
    campaign_id: uuid.UUID
    title: Label
    locations: tuple[Location, ...] = Field(default=(), max_length=32)
    residents: tuple[Resident, ...] = Field(default=(), max_length=64)
    placements: tuple[Placement, ...] = Field(default=(), max_length=32)
    factions: tuple[Faction, ...] = Field(default=(), max_length=16)
    deities: tuple[Deity, ...] = Field(default=(), max_length=16)
    relationships: tuple[Relationship, ...] = Field(default=(), max_length=128)
    conflicts: tuple[Conflict, ...] = Field(default=(), max_length=32)


class SetupRequest(SetupModel):
    definition: WorldDefinition


class SetupResult(SetupModel):
    campaign_id: uuid.UUID
    schema_version: Literal[1]
    residents_created: int
    characters_placed: int


def validate_destinations(
    rows: tuple[Placement, ...], places: set[str], state: BranchState
) -> None:
    obstacles = {
        (row["x"], row["y"]) for row in state.projections.get("tabletop.obstacles", {}).values()
    }
    occluders = {
        (str(row.get("zone_id", "world")), row["x"], row["y"])
        for row in state.projections.get("tabletop.spatial.occluders", {}).values()
        if row.get("blocks_movement", True)
    }
    for row in rows:
        zone = str(row.zone_id)
        if zone not in places:
            raise ValueError("a campaign placement references an unknown location")
        if (row.x, row.y) in obstacles or (zone, row.x, row.y) in occluders:
            raise ValueError("a campaign placement is blocked")


def validate_setup(definition: WorldDefinition, state: BranchState) -> None:
    for identifiers in (
        tuple(row.zone_id for row in definition.locations),
        tuple(row.entity_id for row in (*definition.residents, *definition.placements)),
        tuple(row.faction_id for row in definition.factions),
        tuple(row.deity_id for row in definition.deities),
        tuple(row.conflict_id for row in definition.conflicts),
        tuple((row.subject_id, row.target_id, row.kind) for row in definition.relationships),
    ):
        if len(set(identifiers)) != len(identifiers):
            raise ValueError("campaign setup contains a duplicate definition")

    existing_zones = state.projections.get(ZONES, {})
    new_zones = {str(row.zone_id) for row in definition.locations}
    if new_zones.intersection(existing_zones):
        raise ValueError("a campaign location already exists")
    places = {"world", *existing_zones, *new_zones}
    existing_bodies = state.projections.get(ENTITIES, {})
    residents = {str(row.entity_id) for row in definition.residents}
    if residents.intersection(existing_bodies):
        raise ValueError("a campaign resident already exists")
    if any(str(row.entity_id) not in existing_bodies for row in definition.placements):
        raise ValueError("a character placement must identify an existing body")
    bodies = {*existing_bodies, *residents}

    validate_destinations((*definition.residents, *definition.placements), places, state)

    factions = {row.faction_id for row in definition.factions}
    for faction in definition.factions:
        if (
            len(set(faction.members)) != len(faction.members)
            or any(str(member) not in bodies for member in faction.members)
            or (faction.leader_id is not None and faction.leader_id not in faction.members)
            or any(str(territory) not in places for territory in faction.territory)
        ):
            raise ValueError("a faction has invalid members, leadership, or territory")
    for deity in definition.deities:
        if len(set(deity.followers)) != len(deity.followers) or any(
            str(follower) not in bodies for follower in deity.followers
        ):
            raise ValueError("a deity has invalid followers")
    for relation in definition.relationships:
        if relation.subject_id == relation.target_id or not {
            str(relation.subject_id),
            str(relation.target_id),
        }.issubset(bodies):
            raise ValueError("a campaign relationship must connect two existing bodies")
    for conflict in definition.conflicts:
        if (
            len(set(conflict.factions)) != len(conflict.factions)
            or not factions.issuperset(conflict.factions)
            or (conflict.location_id is not None and str(conflict.location_id) not in places)
        ):
            raise ValueError("a campaign conflict has invalid sides or location")


def placement_deltas(placement: Placement, state: BranchState) -> tuple[StateDelta, StateDelta]:
    body_id = placement.entity_id
    current = state.projections.get(POSITIONS, {}).get(str(body_id), {})
    position = SpatialPosition(
        **placement.model_dump(include={"entity_id", "zone_id", "x", "y", "z"}),
        facing=current.get("facing"),
    ).model_dump(mode="json", exclude={"entity_id"})
    return (
        StateDelta(projection=POSITIONS, operation="SET", entity_id=body_id, values=position),
        StateDelta(projection=ENTITIES, operation="MERGE", entity_id=body_id, values=position),
    )


def arrive(proposal: CommandProposal, state: BranchState) -> CommandResult:
    if proposal.input_origin != "OPERATOR" or proposal.embodied_entity_id is not None:
        raise AuthorizationDenied("campaign entry requires operator authority")
    request = ArrivalRequest.model_validate(proposal.parameters)
    campaign = state.projections.get(DEFINITION, {}).get("singleton", {})
    if campaign.get("campaign_id") != str(request.campaign_id):
        raise ValueError("the requested campaign is not installed")
    locations = {row["zone_id"] for row in campaign["locations"]}
    available = locations.intersection(state.projections.get(ZONES, {}))
    validate_destinations(request.arrivals, available, state)
    positions = state.projections.get(POSITIONS, {})
    occupied = {
        (str(p.get("zone_id", "world")), p["x"], p["y"], p.get("z", 0)) for p in positions.values()
    }
    placed = {row["entity_id"] for row in campaign["placements"]}
    deltas: list[StateDelta] = []
    for entry in request.arrivals:
        key = str(entry.entity_id)
        body = state.projections.get(ENTITIES, {}).get(key, {})
        current = positions.get(key, {})
        if (
            key in placed
            or body.get("entity_type") != "PLAYER_CHARACTER"
            or not capable(body)
            or current.get("zone_id") != "world"
            or any(current.get(k) != v for k, v in entry.expected_origin.model_dump().items())
        ):
            raise ValueError("arrival requires an unplaced player at the expected origin")
        destination = (str(entry.zone_id), entry.x, entry.y, entry.z)
        if destination in occupied:
            raise ValueError("arrival destination is occupied")
        placed.add(key)
        occupied.add(destination)
        deltas.extend(placement_deltas(entry, state))
    return CommandResult(
        result=ArrivalResult(
            campaign_id=request.campaign_id, characters_placed=len(request.arrivals)
        ).model_dump(mode="json"),
        deltas=tuple(deltas),
        domain_tags=("tabletop", "operator", "campaign_arrival"),
    )


def arrival_definition() -> CommandDefinition:
    return CommandDefinition(
        command_type=ARRIVE,
        required_capabilities=frozenset({"action.propose", "world.read.all", "entity.control"}),
        allowed_branch_kinds=frozenset({BranchKind.CANONICAL}),
        handler=arrive,
        request_model=ArrivalRequest,
        result_model=ArrivalResult,
        sensitive_parameters=frozenset({"arrivals"}),
    )


def setup_world(proposal: CommandProposal, state: BranchState) -> CommandResult:
    if proposal.input_origin != "OPERATOR" or proposal.embodied_entity_id is not None:
        raise AuthorizationDenied("campaign setup requires operator authority")
    if state.projections.get(DEFINITION):
        raise ValueError("a campaign definition is already installed on this timeline")
    definition = SetupRequest.model_validate(proposal.parameters).definition
    validate_setup(definition, state)

    deltas = [
        StateDelta(
            projection=ZONES,
            operation="SET",
            entity_id=location.zone_id,
            values=location.model_dump(mode="json", exclude={"zone_id", "resources"}),
        )
        for location in definition.locations
    ]
    mutations: list[EntityMutation] = []
    for resident in definition.residents:
        parameters = SpawnEntityRequest(
            entity_id=resident.entity_id,
            name=resident.name,
            entity_type="NPC",
            public_state={
                **resident.model_dump(mode="json", exclude={"entity_id", "name"}),
                "hp": resident.max_hp,
                "mana": resident.max_mana,
            },
        )
        result = spawn(proposal.model_copy(update={"parameters": parameters.model_dump()}), state)
        deltas.extend(result.deltas)
        mutations.extend(result.entity_mutations)

    for placement in definition.placements:
        deltas.extend(placement_deltas(placement, state))
    deltas.append(
        StateDelta(
            projection=DEFINITION, operation="SET", values=definition.model_dump(mode="json")
        )
    )
    return CommandResult(
        result=SetupResult(
            campaign_id=definition.campaign_id,
            schema_version=definition.schema_version,
            residents_created=len(definition.residents),
            characters_placed=len(definition.placements),
        ).model_dump(mode="json"),
        deltas=tuple(deltas),
        entity_mutations=tuple(mutations),
        domain_tags=("tabletop", "operator", "campaign_setup"),
    )


def command_definition() -> CommandDefinition:
    return CommandDefinition(
        command_type=SETUP,
        required_capabilities=frozenset(
            {
                "action.propose",
                "world.read.all",
                "entity.create",
                "entity.control",
                "faction.manage",
                "divine.invoke",
            }
        ),
        allowed_branch_kinds=frozenset({BranchKind.CANONICAL}),
        handler=setup_world,
        request_model=SetupRequest,
        result_model=SetupResult,
        sensitive_parameters=frozenset({"definition"}),
    )
