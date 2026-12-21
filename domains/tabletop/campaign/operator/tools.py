"""Closed operator tool inventory built on the existing command and campaign services."""

from __future__ import annotations

import uuid
from collections.abc import Callable
from copy import deepcopy
from dataclasses import dataclass
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from domains.tabletop.campaign.divine_interventions import DEITIES
from domains.tabletop.campaign.faction_plans import STOCKS, faction_rows, read_factions
from domains.tabletop.campaign.operator.principal import REVISE, require_service_principal
from domains.tabletop.campaign.operator.verification import (
    RestoredCheckpoint,
    WorldVerificationRequest,
    verify_conditions,
)
from domains.tabletop.campaign.protection import PROTECTIONS
from domains.tabletop.campaign.setup import DEFINITION, ENTITIES, POSITIONS, ZONES
from domains.tabletop.campaign.story import DIRECTOR, STORY
from domains.tabletop.checks import CHECKS, RESOLVE
from domains.tabletop.parties import INVITATIONS, PARTIES
from domains.tabletop.quests.contracts import QUESTS
from domains.tabletop.world_time import read_clock
from kernel.application import SimulationApplication
from kernel.campaign_activation import ACTIVATE_CAMPAIGN_REVISION
from kernel.campaign_revisions import PostgresCampaignRevisions, PrepareCampaignRevision
from kernel.checkpoint_holds import CHECKPOINT_AUTHORITY, CheckpointHolds
from kernel.contracts import Actor, ActorKind, BranchKind, CommandProposal
from kernel.errors import AuthorizationDenied
from kernel.postgres_campaign_checkpoints import PostgresCampaignCheckpoints
from kernel.revision_activation import PostgresRevisionActivation
from kernel.revision_resume import PostgresRevisionResume, ResumeCampaignRevision
from kernel.state import BranchState

INSPECT_AUTHORITY = frozenset({"world.read.all", "entity.control"})

# A newly registered command stays unavailable here until its operator use is reviewed.
COMMAND_TOOLS = (
    RESOLVE,
    "tabletop.campaign.setup",
    "tabletop.entity.spawn",
    "tabletop.spatial.move",
    "tabletop.map.configure",
    "tabletop.faction.configure",
    "tabletop.faction.adjust_reputation",
    "tabletop.faction.schedule",
    "tabletop.divine.configure",
    "tabletop.divine.bless",
    "tabletop.party.create",
    "tabletop.creature.configure",
    "tabletop.creature.link",
    "tabletop.creature.care",
    "tabletop.creature.ownership",
    "tabletop.creature.order",
    "tabletop.party.invite",
    "tabletop.party.respond",
    "tabletop.party.leave",
    "tabletop.party.plan",
    "tabletop.party.follow",
    "tabletop.party.transfer_leadership",
    "tabletop.party.supplies",
    "tabletop.campaign.configure_story",
    "tabletop.clock.configure",
    "tabletop.clock.advance",
    "tabletop.protection.configure",
    "tabletop.protection.cancel",
    "tabletop.timeline.correct",
    "tabletop.recovery.resurrect",
)


class EmptyRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")


class EventRequest(EmptyRequest):
    event_id: uuid.UUID


class HoldRequest(EmptyRequest):
    request_id: uuid.UUID


class CaptureRequest(HoldRequest):
    label: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]


class CheckpointRequest(EmptyRequest):
    checkpoint_id: uuid.UUID


class CheckpointIndexRequest(EmptyRequest):
    label: (
        Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]
        | None
    ) = None
    limit: int = Field(default=20, ge=1, le=50)


class RevisionResumeRequest(ResumeCampaignRevision):
    revision_request_id: uuid.UUID


class ToolInvocation(EmptyRequest):
    idempotency_key: str = Field(min_length=1, max_length=200)
    run_id: uuid.UUID | None = None
    body_id: uuid.UUID | None = None
    parameters: dict[str, Any] = Field(default_factory=dict)


class ToolReceipt(BaseModel):
    tool: str
    world_id: uuid.UUID
    branch_id: uuid.UUID
    run_id: uuid.UUID | None = None
    status: Literal["DONE", "PENDING", "REJECTED"] = "DONE"
    event_id: uuid.UUID | None = None
    state_hash: str | None = None
    output: dict[str, Any]


@dataclass(frozen=True)
class ToolScope:
    world_id: uuid.UUID
    branch_id: uuid.UUID
    actor_id: uuid.UUID


@dataclass(frozen=True)
class DurableTools:
    archives: PostgresCampaignCheckpoints
    revisions: PostgresCampaignRevisions
    activation: PostgresRevisionActivation
    resume: PostgresRevisionResume
    refresh: Callable[[], None]


@dataclass(frozen=True)
class ServiceTool:
    request_model: type[BaseModel]
    capabilities: frozenset[str]
    durable: bool = False


SERVICE_TOOLS = {
    "world.inspect": ServiceTool(EmptyRequest, INSPECT_AUTHORITY),
    "world.verify": ServiceTool(WorldVerificationRequest, INSPECT_AUTHORITY),
    "event.inspect": ServiceTool(EventRequest, INSPECT_AUTHORITY),
    "checkpoint.begin": ServiceTool(HoldRequest, CHECKPOINT_AUTHORITY),
    "checkpoint.status": ServiceTool(HoldRequest, CHECKPOINT_AUTHORITY),
    "checkpoint.release": ServiceTool(HoldRequest, CHECKPOINT_AUTHORITY),
    "checkpoint.capture": ServiceTool(CaptureRequest, CHECKPOINT_AUTHORITY, True),
    "checkpoint.list": ServiceTool(CheckpointIndexRequest, CHECKPOINT_AUTHORITY, True),
    "checkpoint.inspect": ServiceTool(CheckpointRequest, CHECKPOINT_AUTHORITY, True),
    "revision.prepare": ServiceTool(PrepareCampaignRevision, CHECKPOINT_AUTHORITY, True),
    "revision.inspect": ServiceTool(HoldRequest, CHECKPOINT_AUTHORITY, True),
    "revision.cancel": ServiceTool(HoldRequest, CHECKPOINT_AUTHORITY, True),
    "revision.activate": ServiceTool(HoldRequest, CHECKPOINT_AUTHORITY, True),
    "revision.resume": ServiceTool(RevisionResumeRequest, CHECKPOINT_AUTHORITY, True),
}

TIMELINE_TOOLS = frozenset(
    name for name in SERVICE_TOOLS if name.startswith(("checkpoint.", "revision."))
) | {"tabletop.timeline.correct", "tabletop.recovery.resurrect"}


def can_use_tool(actor: Actor, name: str, required: frozenset[str]) -> bool:
    if actor.kind is ActorKind.AGENT and name in TIMELINE_TOOLS:
        required |= {REVISE}
    return actor.has_capabilities(required)


def world_facts(source: SimulationApplication, scope: ToolScope, state: BranchState) -> dict:
    world = source.worlds[scope.world_id]
    clock = read_clock(state)
    positions = state.projections.get(POSITIONS, {})
    entities = []
    for entity_id, body in sorted(state.projections.get(ENTITIES, {}).items()):
        entity = source.entities.get((scope.branch_id, uuid.UUID(entity_id)))
        if entity is None:
            continue
        position = positions.get(entity_id, body)
        entities.append(
            {
                "entity_id": entity_id,
                "name": entity.name,
                "type": entity.entity_type,
                **{key: body[key] for key in ("hp", "max_hp", "dead", "defeated") if key in body},
                "location": {
                    key: position[key] for key in ("zone_id", "x", "y", "z") if key in position
                },
            }
        )
    return {
        "name": world.name,
        "canonical_branch_id": str(world.canonical_branch_id),
        "continuation_epoch": world.continuation_epoch,
        "projection_version": state.version,
        "continuations": [
            {
                "branch_id": str(branch.branch_id),
                "active": branch.branch_id == world.canonical_branch_id,
            }
            for branch in sorted(source.states.all(), key=lambda item: item.branch_id)
            if branch.world_id == scope.world_id and branch.kind is BranchKind.CANONICAL
        ],
        "clock": clock.model_dump(mode="json") if clock is not None else None,
        "entities": entities,
        "pending_checks": [
            deepcopy(row)
            for _, row in sorted(state.projections.get(CHECKS, {}).items())
            if row["outcome"] == "PENDING"
        ],
        "check_sources": [
            {
                "attempt_id": row["attempt_id"],
                "outcome": row["outcome"],
                "source": deepcopy(row["source"]),
            }
            for _, row in sorted(state.projections.get(CHECKS, {}).items())
            if row.get("source")
        ],
        "campaign_configured": bool(state.projections.get(DEFINITION)),
        "zones": state.projections.get(ZONES, {}),
        "factions": {"singleton": faction_rows(read_factions(state))},
        "regional_stock": state.projections.get(STOCKS, {}),
        "gods": state.projections.get(DEITIES, {}),
        "deity_definitions": state.projections.get(DEFINITION, {})
        .get("singleton", {})
        .get("deities", ()),
        "creatures": {
            key: {
                field: row[field]
                for field in (
                    "owner_id",
                    "offered_to",
                    "links",
                    "training",
                    "instinct",
                    "intelligence",
                    "temperament",
                )
            }
            for key, row in state.projections.get("tabletop.creatures", {}).items()
        },
        "parties": {
            key: {
                field: row[field] for field in ("name", "member_ids", "leader_id") if field in row
            }
            for key, row in sorted(state.projections.get(PARTIES, {}).items())
        },
        "party_invitations": {
            key: {field: row[field] for field in ("party_id", "invitee_id", "status")}
            for key, row in sorted(state.projections.get(INVITATIONS, {}).items())
        },
        "quests": {
            key: {
                field: row[field]
                for field in (
                    "title",
                    "status",
                    "owner_id",
                    "objectives",
                    "alternate_approaches",
                    "evidence",
                    "alternate_evidence",
                )
                if field in row
            }
            for key, row in sorted(state.projections.get(QUESTS, {}).items())
        },
        "story_progress": state.projections.get(DIRECTOR, {}).get("singleton", {}),
        "story_outline": [
            {key: scene[key] for key in ("scene_id", "title", "opens_seconds", "deadline_seconds")}
            for scene in state.projections.get(STORY, {}).get("singleton", {}).get("set_pieces", ())
        ],
        "protections": {
            key: {field: value for field, value in row.items() if field != "reason"}
            for key, row in sorted(state.projections.get(PROTECTIONS, {}).items())
        },
        "live_runs": [
            run.model_dump(mode="json", include={"run_id", "status"})
            for run in sorted(source.runs.values(), key=lambda run: run.run_id)
            if run.world_id == scope.world_id
            and run.branch_id == scope.branch_id
            and run.kind.value == "LIVE"
        ],
    }


class CampaignOperatorTools:
    def __init__(
        self,
        snapshot: Callable[[], SimulationApplication],
        holds: CheckpointHolds,
        durable: DurableTools | None = None,
    ) -> None:
        self.snapshot = snapshot
        self.holds = holds
        self.durable = durable

    def scoped_source(self, scope: ToolScope) -> tuple[SimulationApplication, BranchState]:
        source = self.snapshot()
        actor = source.authority(scope.world_id, scope.actor_id)
        if actor.kind is ActorKind.AGENT:
            require_service_principal(scope.world_id, actor)
        if not actor.has_capabilities(INSPECT_AUTHORITY):
            raise AuthorizationDenied("operator tools require world management authority")
        branch = source.states.get(scope.branch_id)
        if branch.world_id != scope.world_id:
            raise AuthorizationDenied("operator tool branch does not belong to this world")
        return source, branch

    def inventory(self, scope: ToolScope) -> tuple[dict[str, Any], ...]:
        source, _ = self.scoped_source(scope)
        actor = source.authority(scope.world_id, scope.actor_id)
        tools = []
        for name in COMMAND_TOOLS:
            definition = source.bus.definition(name)
            required = definition.required_capabilities | {"action.commit"}
            if not can_use_tool(actor, name, required):
                continue
            assert definition.request_model is not None
            tools.append(
                {
                    "name": name,
                    "parameters": {
                        **definition.request_model.model_json_schema(),
                        "additionalProperties": False,
                    },
                    "requires_body": definition.requires_controlled_entity,
                    "requires_run": True,
                    "available": not definition.requires_durable_scope or self.durable is not None,
                }
            )
        tools.extend(
            {
                "name": name,
                "parameters": tool.request_model.model_json_schema(),
                "requires_body": False,
                "requires_run": False,
                "available": not tool.durable or self.durable is not None,
            }
            for name, tool in SERVICE_TOOLS.items()
            if can_use_tool(actor, name, tool.capabilities)
        )
        return tuple(tools)

    def execute(
        self,
        scope: ToolScope,
        name: str,
        call: ToolInvocation,
        *,
        commit_guard: Callable[[Any], None] | None = None,
    ) -> ToolReceipt:
        source, branch = self.scoped_source(scope)
        actor = source.authority(scope.world_id, scope.actor_id)
        if name in COMMAND_TOOLS:
            definition = source.bus.definition(name)
            if not can_use_tool(actor, name, definition.required_capabilities | {"action.commit"}):
                raise AuthorizationDenied("operator has insufficient authority for this tool")
            if call.run_id is None:
                raise ValueError("command tools require a run ID")
            if branch.kind is not BranchKind.CANONICAL:
                raise AuthorizationDenied("operator commands require a canonical branch")
            if definition.requires_controlled_entity != (call.body_id is not None):
                raise ValueError("body presence does not match the operator tool contract")
            assert definition.request_model is not None
            if call.parameters.keys() - definition.request_model.model_fields.keys():
                raise ValueError("unknown operator tool parameters")
            receipt = source.submit(
                CommandProposal(
                    world_id=scope.world_id,
                    branch_id=scope.branch_id,
                    run_id=call.run_id,
                    actor_id=scope.actor_id,
                    embodied_entity_id=call.body_id,
                    command_type=name,
                    parameters=call.parameters,
                    input_origin="OPERATOR",
                    idempotency_key=call.idempotency_key,
                ),
                durable_commit_guard=commit_guard,
            )
            return ToolReceipt(
                tool=name,
                world_id=scope.world_id,
                branch_id=scope.branch_id,
                run_id=call.run_id,
                status="DONE" if receipt.result.accepted else "REJECTED",
                event_id=receipt.event.event_id,
                state_hash=receipt.state_hash,
                output=deepcopy(receipt.result.result),
            )
        tool = SERVICE_TOOLS.get(name)
        if tool is None:
            raise KeyError(name)
        if not can_use_tool(actor, name, tool.capabilities):
            raise AuthorizationDenied("operator has insufficient authority for this tool")
        if call.body_id is not None or call.run_id is not None:
            raise ValueError("branch service tools use only the authenticated branch scope")
        body = tool.request_model.model_validate(call.parameters)
        if name == "world.inspect":
            return source.read_reference(lambda: self.inspect_world(source, scope))
        if isinstance(body, WorldVerificationRequest):
            return source.read_reference(lambda: self.verify_world(source, scope, body))
        result = self.execute_service(source, scope, name, body)
        return ToolReceipt(
            tool=name,
            world_id=scope.world_id,
            branch_id=scope.branch_id,
            status="PENDING"
            if "DRAINING" in (result.get("phase"), result.get("status"))
            else "DONE",
            output=result,
        )

    @staticmethod
    def inspect_world(source: SimulationApplication, scope: ToolScope) -> ToolReceipt:
        state = source.states.get(scope.branch_id)
        return ToolReceipt(
            tool="world.inspect",
            world_id=scope.world_id,
            branch_id=scope.branch_id,
            state_hash=state.state_hash,
            output=deepcopy(world_facts(source, scope, state)),
        )

    @staticmethod
    def verify_world(
        source: SimulationApplication, scope: ToolScope, request: WorldVerificationRequest
    ) -> ToolReceipt:
        if source.worlds[scope.world_id].canonical_branch_id != scope.branch_id:
            raise AuthorizationDenied("world goals require the active campaign branch")
        state = source.states.get(scope.branch_id)
        restoration = None
        if any(isinstance(condition, RestoredCheckpoint) for condition in request.conditions):
            actor = source.authority(scope.world_id, scope.actor_id)
            if not can_use_tool(actor, "checkpoint.inspect", CHECKPOINT_AUTHORITY):
                raise AuthorizationDenied("checkpoint verification requires timeline authority")
            restoration = next(
                (
                    {
                        "checkpoint_id": event.payload["source_checkpoint_id"],
                        "source_branch_id": event.payload["source_branch_id"],
                    }
                    for event in source.events.values()
                    if (event.world_id, event.branch_id) == (scope.world_id, scope.branch_id)
                    and event.event_type == ACTIVATE_CAMPAIGN_REVISION
                ),
                None,
            )
        status, facts = verify_conditions(state, request, restoration)
        return ToolReceipt(
            tool="world.verify",
            world_id=scope.world_id,
            branch_id=scope.branch_id,
            state_hash=state.state_hash,
            status=status,
            output=facts,
        )

    def execute_service(
        self,
        source: SimulationApplication,
        scope: ToolScope,
        name: str,
        body: BaseModel,
    ) -> dict[str, Any]:
        world, branch, actor = scope.world_id, scope.branch_id, scope.actor_id
        if isinstance(body, EventRequest):
            event = source.events.get(body.event_id)
            if event is None or (event.world_id, event.branch_id) != (world, branch):
                raise KeyError(body.event_id)
            return event.model_dump(mode="json", exclude={"visible_to", "observed_by"})
        match name:
            case "checkpoint.begin" | "checkpoint.status" | "checkpoint.release":
                assert isinstance(body, HoldRequest)
                method = {
                    "checkpoint.begin": self.holds.begin,
                    "checkpoint.status": self.holds.read,
                    "checkpoint.release": self.holds.release,
                }[name]
                return method(world, branch, body.request_id, actor).model_dump(mode="json")
        durable = self.durable
        if durable is None:
            raise ValueError("operator tool requires a durable campaign")
        match name:
            case "checkpoint.capture":
                assert isinstance(body, CaptureRequest)
                return durable.archives.capture(
                    world, branch, body.request_id, actor, body.label
                ).model_dump(mode="json")
            case "checkpoint.inspect":
                assert isinstance(body, CheckpointRequest)
                receipt, _ = durable.archives.load(world, branch, body.checkpoint_id, actor)
                return receipt.model_dump(mode="json")
            case "checkpoint.list":
                assert isinstance(body, CheckpointIndexRequest)
                items = durable.archives.list_receipts(
                    world, branch, actor, label=body.label, limit=body.limit
                )
                return {"checkpoints": [item.model_dump(mode="json") for item in items]}
            case "revision.prepare":
                assert isinstance(body, PrepareCampaignRevision)
                return durable.revisions.prepare(world, branch, actor, body).model_dump(mode="json")
            case "revision.inspect" | "revision.cancel":
                assert isinstance(body, HoldRequest)
                plan_method = (
                    durable.revisions.read
                    if name == "revision.inspect"
                    else durable.revisions.cancel
                )
                return plan_method(world, branch, actor, body.request_id).model_dump(mode="json")
            case "revision.activate":
                assert isinstance(body, HoldRequest)
                activation = durable.activation.activate(world, branch, actor, body.request_id)
                if activation.phase == "COMMITTED":
                    durable.refresh()
                return activation.model_dump(mode="json")
            case "revision.resume":
                assert isinstance(body, RevisionResumeRequest)
                request = ResumeCampaignRevision.model_validate(
                    body.model_dump(exclude={"revision_request_id"})
                )
                resumed = durable.resume.resume(
                    world, branch, actor, body.revision_request_id, request
                )
                durable.refresh()
                return resumed.model_dump(mode="json")
        raise KeyError(name)
