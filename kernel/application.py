from __future__ import annotations

import re
import threading
import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, TypeVar

from pydantic import BaseModel, ConfigDict, Field

from domains.tabletop import register_tabletop
from kernel.branching import BranchManager, promotion_definition
from kernel.campaign_activation import ACTIVATE_CAMPAIGN_REVISION, campaign_activation_definition
from kernel.checkpoint_holds import ReferenceCheckpointHolds
from kernel.command_bus import CommandBus, CommandReceipt
from kernel.contracts import Actor, ActorKind, BranchKind, CommandProposal, CommandResult, RunKind
from kernel.control import ControllerState, advanced, reassigned, validate_controller
from kernel.database import after_commit
from kernel.errors import (
    AuthorizationDenied,
    BranchCheckpointHeld,
    BranchIsolationError,
    WorldClockPaused,
)
from kernel.perception_contracts import PerceptionGrant
from kernel.replay import ReplayEngine, ReplayRecord
from kernel.snapshots import SnapshotEntity, SnapshotManifest, SnapshotStore
from kernel.state import BranchState, InMemoryStateStore
from kernel.visibility import VisibilityPolicy
from population.models import PopulationMember
from population.motivation import GoalInputReader

ReadResult = TypeVar("ReadResult")


def stable_id(label: str) -> uuid.UUID:
    return uuid.uuid5(uuid.NAMESPACE_URL, f"tabletop-dm:v2:{label}")


class WorldRecord(BaseModel):
    model_config = ConfigDict(frozen=True)

    world_id: uuid.UUID
    slug: str
    name: str
    status: str = "ACTIVE"
    domain_packs: tuple[str, ...] = ("tabletop",)
    canonical_branch_id: uuid.UUID
    continuation_epoch: int = Field(default=0, ge=0)
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class RunRecord(BaseModel):
    model_config = ConfigDict(frozen=True)

    run_id: uuid.UUID
    world_id: uuid.UUID
    branch_id: uuid.UUID
    kind: RunKind
    status: str = "ACTIVE"
    seed: int | None = 0
    started_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class EntityRecord(BaseModel):
    model_config = ConfigDict(frozen=True)

    entity_id: uuid.UUID
    world_id: uuid.UUID
    branch_id: uuid.UUID
    entity_type: str
    name: str
    controller_actor_id: uuid.UUID | None = None
    public_state: dict[str, Any] = Field(default_factory=dict)
    secret_state: dict[str, Any] = Field(default_factory=dict)


class SimulationApplication:
    """Local-first application service around the domain-neutral kernel.

    PostgreSQL repositories expose the same constitutional command boundary for
    durable deployments.  This adapter keeps development, tests, and replay
    fixtures deterministic and dependency-free.
    """

    def __init__(self, artifact_root: Path | None = None) -> None:
        self._reference_command_lock = threading.RLock()
        self.checkpoint_holds = ReferenceCheckpointHolds(self)
        self.controller_states: dict[tuple, ControllerState] = {}
        self.human_decision_evidence: dict[uuid.UUID, dict] = {}
        self.states = InMemoryStateStore()
        self.branches = BranchManager(self.states)
        self.goal_input_reader: GoalInputReader | None = None
        self.bus = register_tabletop(CommandBus(self.states), self.read_goal_inputs)
        self.bus.control_validator = self.validate_control
        self.bus.run_seed_reader = self.read_run_seed
        self.bus.control_committer = self.advance_control
        self.bus.result_validator = self.validate_population_bindings
        self.population_source_reader: Callable[[uuid.UUID, uuid.UUID], PopulationMember] | None = (
            None
        )
        self.bus.register(promotion_definition())
        self.bus.register(campaign_activation_definition())
        self.worlds: dict[uuid.UUID, WorldRecord] = {}
        self.runs: dict[uuid.UUID, RunRecord] = {}
        self.actors: dict[uuid.UUID, Actor] = {}
        self.world_authorities: dict[tuple[uuid.UUID, uuid.UUID], Actor] = {}
        self.entities: dict[tuple[uuid.UUID, uuid.UUID], EntityRecord] = {}
        self.events: dict[uuid.UUID, Any] = {}
        self.perceptions: dict[tuple[uuid.UUID, uuid.UUID], PerceptionGrant] = {}
        self.command_history: dict[uuid.UUID, list[ReplayRecord]] = {}
        self.replay_bases: dict[uuid.UUID, BranchState] = {}
        self.replay_offsets: dict[uuid.UUID, int] = {}
        self.snapshot_store = SnapshotStore(artifact_root or Path("artifacts") / "snapshots")
        self.snapshots: dict[uuid.UUID, SnapshotManifest] = {}
        self.branch_snapshot_ids: dict[uuid.UUID, uuid.UUID] = {}
        self.durable_repository: Any | None = None
        self.projection_loader: (
            Callable[[uuid.UUID, uuid.UUID], tuple[int, dict[str, Any]]] | None
        ) = None
        self.snapshot_persister: Callable[[SnapshotManifest, int], None] | None = None
        self.subjective_projector: Callable[[CommandReceipt], None] | None = None

    def configure_durable(
        self,
        repository: Any,
        projection_loader: Callable[[uuid.UUID, uuid.UUID], tuple[int, dict[str, Any]]],
        snapshot_persister: Callable[[SnapshotManifest, int], None] | None = None,
    ) -> None:
        self.durable_repository = repository
        self.projection_loader = projection_loader
        self.snapshot_persister = snapshot_persister

    def configure_subjective_projector(self, projector: Callable[[CommandReceipt], None]) -> None:
        self.subjective_projector = projector

    def read_goal_inputs(self, proposal, state):
        if self.goal_input_reader is None:
            raise ValueError("trusted NPC goal reader is unavailable")
        return self.goal_input_reader(proposal, state)

    def read_run_seed(self, proposal: CommandProposal) -> int | None:
        run = self.runs.get(proposal.run_id)
        if run is None or (run.world_id, run.branch_id) != (proposal.world_id, proposal.branch_id):
            raise BranchIsolationError("Proposal run does not belong to the world branch")
        return run.seed

    def create_world(
        self,
        name: str,
        slug: str | None = None,
        *,
        world_id: uuid.UUID | None = None,
        branch_id: uuid.UUID | None = None,
    ) -> WorldRecord:
        slug = slug or re.sub(r"[^a-z0-9]+", "-", name.casefold()).strip("-")
        if not slug:
            raise ValueError("world slug cannot be empty")
        if any(world.slug == slug for world in self.worlds.values()):
            raise ValueError(f"world slug already exists: {slug}")
        world_id = world_id or uuid.uuid4()
        branch_id = branch_id or uuid.uuid4()
        self.branches.create_world(
            world_id,
            branch_id,
            {
                "tabletop.entities": {},
                "tabletop.obstacles": {},
                "tabletop.spatial.positions": {},
                "tabletop.spatial.zones": {},
                "tabletop.spatial.portals": {},
                "tabletop.spatial.occluders": {},
                "tabletop.quests": {},
                "tabletop.reputation": {},
            },
        )
        world = WorldRecord(
            world_id=world_id,
            slug=slug,
            name=name,
            canonical_branch_id=branch_id,
        )
        self.worlds[world_id] = world
        run_id = stable_id(f"run:{world_id}:live")
        self.runs[run_id] = RunRecord(
            run_id=run_id,
            world_id=world_id,
            branch_id=branch_id,
            kind=RunKind.LIVE,
        )
        return world

    def create_actor(
        self,
        display_name: str,
        kind: ActorKind,
        roles: set[str],
        capabilities: set[str],
        controlled_entity_ids: set[uuid.UUID] | None = None,
        actor_id: uuid.UUID | None = None,
        world_id: uuid.UUID | None = None,
    ) -> Actor:
        identity = Actor(
            actor_id=actor_id or uuid.uuid4(),
            display_name=display_name,
            kind=kind,
        )
        self.actors[identity.actor_id] = identity
        if world_id is None:
            if roles or capabilities or controlled_entity_ids:
                if len(self.worlds) != 1:
                    raise ValueError("world_id is required for scoped actor authority")
                world_id = next(iter(self.worlds))
            else:
                return identity
        return self.grant_authority(
            world_id,
            identity.actor_id,
            roles=roles,
            capabilities=capabilities,
            controlled_entity_ids=controlled_entity_ids or set(),
        )

    def grant_authority(
        self,
        world_id: uuid.UUID,
        actor_id: uuid.UUID,
        *,
        roles: set[str] | frozenset[str],
        capabilities: set[str] | frozenset[str],
        controlled_entity_ids: set[uuid.UUID] | frozenset[uuid.UUID] = frozenset(),
    ) -> Actor:
        if world_id not in self.worlds:
            raise KeyError(world_id)
        identity = self.actors[actor_id]
        authority = identity.model_copy(
            update={
                "roles": frozenset(roles),
                "capabilities": frozenset(capabilities),
                "controlled_entity_ids": frozenset(controlled_entity_ids),
            }
        )
        self.world_authorities[(world_id, actor_id)] = authority
        return authority

    def authority(self, world_id: uuid.UUID, actor_id: uuid.UUID) -> Actor:
        try:
            actor = self.world_authorities[(world_id, actor_id)]
            delegated = {
                row.entity_id
                for row in tuple(self.controller_states.values())
                if row.world_id == world_id
                and (
                    (row.owner_actor_id == actor_id and row.last_error != "seat_removed")
                    or (row.executor_actor_id == actor_id and row.mode == "AUTONOMOUS")
                )
            }
            return actor.model_copy(
                update={"controlled_entity_ids": actor.controlled_entity_ids | delegated}
            )
        except KeyError as exc:
            raise AuthorizationDenied("Actor has no authority in this world") from exc

    def authorities_for_world(self, world_id: uuid.UUID) -> tuple[Actor, ...]:
        return tuple(
            authority
            for (authority_world_id, _), authority in self.world_authorities.items()
            if authority_world_id == world_id
        )

    def assign_control(
        self, world_id: uuid.UUID, actor_id: uuid.UUID, entity_id: uuid.UUID
    ) -> Actor:
        authority = self.authority(world_id, actor_id)
        updated = authority.model_copy(
            update={
                "controlled_entity_ids": authority.controlled_entity_ids | frozenset({entity_id})
            }
        )
        self.world_authorities[(world_id, actor_id)] = updated
        return updated

    def create_run(
        self,
        world_id: uuid.UUID,
        branch_id: uuid.UUID,
        kind: RunKind,
        *,
        seed: int | None = None,
        run_id: uuid.UUID | None = None,
    ) -> RunRecord:
        branch = self.states.get(branch_id)
        if branch.world_id != world_id:
            raise ValueError("branch does not belong to world")
        record = RunRecord(
            run_id=run_id or uuid.uuid4(),
            world_id=world_id,
            branch_id=branch_id,
            kind=kind,
            seed=0 if seed is None else seed,
        )
        if record.run_id in self.runs:
            raise ValueError("run already exists")
        self.runs[record.run_id] = record
        return record

    def create_entity(
        self,
        world_id: uuid.UUID,
        branch_id: uuid.UUID,
        name: str,
        entity_type: str,
        public_state: dict[str, Any],
        *,
        secret_state: dict[str, Any] | None = None,
        controller_actor_id: uuid.UUID | None = None,
        entity_id: uuid.UUID | None = None,
        project: bool = True,
    ) -> EntityRecord:
        branch = self.states.get(branch_id)
        if branch.world_id != world_id:
            raise ValueError("branch does not belong to world")
        entity = EntityRecord(
            entity_id=entity_id or uuid.uuid4(),
            world_id=world_id,
            branch_id=branch_id,
            entity_type=entity_type,
            name=name,
            controller_actor_id=controller_actor_id,
            public_state=public_state,
            secret_state=secret_state or {},
        )
        self.entities[(branch_id, entity.entity_id)] = entity
        if controller_actor_id is not None:
            self.assign_control(world_id, controller_actor_id, entity.entity_id)
        if project:
            branch.projections.setdefault("tabletop.entities", {})[str(entity.entity_id)] = {
                "name": name,
                "entity_type": entity_type,
                **public_state,
            }
            branch.projections.setdefault("tabletop.spatial.positions", {})[
                str(entity.entity_id)
            ] = {
                "entity_id": str(entity.entity_id),
                "zone_id": public_state.get("zone_id", "world"),
                "x": int(public_state.get("x", 0)),
                "y": int(public_state.get("y", 0)),
                "z": int(public_state.get("z", 0)),
                "facing": public_state.get("facing"),
            }
            branch.projections.setdefault("tabletop.sensory_profiles", {})[
                str(entity.entity_id)
            ] = {
                "controller_actor_id": (str(controller_actor_id) if controller_actor_id else None),
                "hearing_acuity": float(public_state.get("hearing_acuity", 1.0)),
                "sight_acuity": float(public_state.get("sight_acuity", 1.0)),
                "deafened": bool(public_state.get("deafened", False)),
                "blinded": bool(public_state.get("blinded", False)),
                "invisible": bool(public_state.get("invisible", False)),
            }
        return entity

    def submit(
        self,
        proposal: CommandProposal,
        *,
        before_reference_commit: Callable[[], None] | None = None,
        durable_commit_guard: Callable[[Any], None] | None = None,
    ) -> CommandReceipt:
        if proposal.command_type == ACTIVATE_CAMPAIGN_REVISION:
            raise AuthorizationDenied("campaign activation requires a verified revision plan")
        if self.durable_repository is None:
            if durable_commit_guard is not None:
                raise ValueError("a durable command guard requires durable storage")
            with self._reference_command_lock:
                return self._submit(proposal, before_reference_commit)
        if before_reference_commit is not None:
            raise ValueError("reference participant cannot be used with durable storage")
        return self._submit(proposal, durable_commit_guard=durable_commit_guard)

    def validate_population_bindings(
        self, proposal: CommandProposal, result: CommandResult
    ) -> None:
        from population.runtime import source_hash

        for mutation in result.controller_mutations:
            entity = self.entities.get((proposal.branch_id, mutation.entity_id))
            if entity is None or entity.world_id != proposal.world_id:
                raise ValueError("controlled body is unavailable in this world and branch")
            if mutation.controller_actor_id is not None:
                target = self.authority(proposal.world_id, mutation.controller_actor_id)
                if "entity.act" not in target.capabilities:
                    raise ValueError("controller lacks active authority in this world")
            for row in self.controller_states.values():
                if (row.world_id, row.branch_id, row.entity_id) == (
                    proposal.world_id,
                    proposal.branch_id,
                    mutation.entity_id,
                ):
                    reassigned(row, mutation.controller_actor_id)
        for binding in result.population_bindings:
            if self.population_source_reader is None:
                raise ValueError("population source reader is not configured")
            member = self.population_source_reader(binding.population_id, binding.persona_id)
            if (member.world_id, member.branch_id, member.version, source_hash(member)) != (
                proposal.world_id,
                proposal.branch_id,
                binding.source_version,
                binding.source_hash,
            ):
                raise ValueError("population source changed before binding")

    def validate_control(self, proposal: CommandProposal) -> None:
        state = self.states.get(proposal.branch_id)
        if (
            state.kind is BranchKind.CANONICAL
            and self.worlds[proposal.world_id].canonical_branch_id != proposal.branch_id
        ):
            raise BranchIsolationError("canonical continuation was superseded")
        if self.checkpoint_holds.held(proposal.world_id, proposal.branch_id):
            raise BranchCheckpointHeld("branch is paused for a checkpoint")
        if proposal.decision_authorship == "CHARACTER_POLICY":
            clock = state.projections.get("tabletop.clock", {}).get("singleton")
            if clock is not None and clock["paused"]:
                raise WorldClockPaused("world clock is paused")
        if proposal.command_type == "tabletop.clock.configure":
            executor = self.authority(
                proposal.world_id, uuid.UUID(str(proposal.parameters["executor_actor_id"]))
            )
            if executor.kind != ActorKind.AGENT or not executor.has_capabilities(
                frozenset({"world.read", "action.propose", "action.commit"})
            ):
                raise AuthorizationDenied(
                    "clock executor requires an explicitly granted world agent"
                )
        scope = (
            proposal.world_id,
            proposal.branch_id,
            proposal.run_id,
            proposal.embodied_entity_id,
        )
        if scope not in self.controller_states and any(
            row.executor_actor_id == proposal.actor_id
            for row in tuple(self.controller_states.values())
        ):
            raise AuthorizationDenied("executor is not assigned to this run and body")
        if (
            proposal.decision_authorship == "CHARACTER_POLICY"
            or proposal.command_type == "tabletop.clock.tick"
        ) and (self.runs[proposal.run_id].status not in {"ACTIVE", "RUNNING"}):
            raise AuthorizationDenied("autonomous run is not active")
        if (
            proposal.command_type == "tabletop.clock.tick"
            and self.runs[proposal.run_id].kind != RunKind.LIVE
        ):
            raise AuthorizationDenied("world runner requires a live run")
        if (
            proposal.command_type == "tabletop.clock.tick"
            and self.actors[proposal.actor_id].kind != ActorKind.AGENT
        ):
            raise AuthorizationDenied("world runner requires an agent executor")
        if proposal.embodied_entity_id is not None:
            validate_controller(
                proposal,
                self.controller_states.get(
                    (
                        proposal.world_id,
                        proposal.branch_id,
                        proposal.run_id,
                        proposal.embodied_entity_id,
                    )
                ),
            )

    def advance_control(self, proposal: CommandProposal) -> None:
        if proposal.decision_authorship == "CHARACTER_POLICY":
            key = (
                proposal.world_id,
                proposal.branch_id,
                proposal.run_id,
                proposal.embodied_entity_id,
            )
            self.controller_states[key] = advanced(self.controller_states[key])

    def read_reference(self, reader: Callable[[], ReadResult]) -> ReadResult:
        """Capture a reference read through command, event, and perception publication."""
        with self._reference_command_lock:
            return self.states.synchronized(reader)

    def _submit(
        self,
        proposal: CommandProposal,
        before_reference_commit: Callable[[], None] | None = None,
        *,
        durable_commit_guard: Callable[[Any], None] | None = None,
    ) -> CommandReceipt:
        branch = self.states.get(proposal.branch_id)
        if branch.world_id != proposal.world_id:
            raise ValueError("proposal branch does not belong to world")
        run = self.runs.get(proposal.run_id)
        if run is None or (run.world_id, run.branch_id) != (
            proposal.world_id,
            proposal.branch_id,
        ):
            raise ValueError("proposal run does not belong to world branch")
        actor = self.authority(proposal.world_id, proposal.actor_id)
        if proposal.command_type == "tabletop.entity.spawn":
            # The typed handler checks duplicates after the idempotency lookup.
            controller_id = proposal.parameters.get("controller_actor_id")
            if controller_id is not None:
                self.authority(proposal.world_id, uuid.UUID(str(controller_id)))
        if proposal.branch_id not in self.replay_bases:
            state = self.states.get(proposal.branch_id)
            history_length = len(self.command_history.get(proposal.branch_id, ()))
            self.replay_bases[proposal.branch_id] = state.working_copy()
            self.replay_offsets[proposal.branch_id] = history_length
            if self.snapshot_persister is not None:
                manifest = self.create_branch_snapshot(proposal.branch_id)
                self.snapshot_persister(manifest, state.version)
        if self.durable_repository is None:
            receipt = self.bus.execute(proposal, actor, before_reference_commit)
        else:
            receipt = self.durable_repository.execute(
                proposal,
                actor,
                self.bus.definition(proposal.command_type),
                commit_guard=durable_commit_guard,
            )
            if after_commit(lambda: self._publish_receipt(proposal, receipt)):
                return receipt
        return self._publish_receipt(proposal, receipt)

    def _publish_receipt(
        self, proposal: CommandProposal, receipt: CommandReceipt
    ) -> CommandReceipt:
        if self.durable_repository is not None:
            if self.projection_loader is None:
                raise RuntimeError("durable projection loader is not configured")
            version, projections = self.projection_loader(proposal.world_id, proposal.branch_id)
            committed = self.states.get(proposal.branch_id)
            committed.projections = projections
            committed.version = version
        if receipt.event.event_id not in self.events:
            if receipt.result.accepted:
                for control_mutation in receipt.result.controller_mutations:
                    key = (proposal.branch_id, control_mutation.entity_id)
                    entity = self.entities[key]
                    self.entities[key] = entity.model_copy(
                        update={"controller_actor_id": control_mutation.controller_actor_id}
                    )
                    for authority_key, authority in tuple(self.world_authorities.items()):
                        if authority_key[0] == proposal.world_id:
                            controlled = authority.controlled_entity_ids - {
                                control_mutation.entity_id
                            }
                            if authority_key[1] == control_mutation.controller_actor_id:
                                controlled = controlled | {control_mutation.entity_id}
                            self.world_authorities[authority_key] = authority.model_copy(
                                update={"controlled_entity_ids": frozenset(controlled)}
                            )
                    for scope, row in tuple(self.controller_states.items()):
                        if (row.world_id, row.branch_id, row.entity_id) == (
                            proposal.world_id,
                            proposal.branch_id,
                            control_mutation.entity_id,
                        ):
                            self.controller_states[scope] = reassigned(
                                row, control_mutation.controller_actor_id
                            )
                for mutation in receipt.result.entity_mutations:
                    key = (proposal.branch_id, mutation.entity_id)
                    expected = EntityRecord(
                        entity_id=mutation.entity_id,
                        world_id=proposal.world_id,
                        branch_id=proposal.branch_id,
                        entity_type=mutation.entity_type,
                        name=mutation.name,
                        controller_actor_id=mutation.controller_actor_id,
                        public_state=mutation.public_state,
                        secret_state=mutation.secret_state,
                    )
                    existing = self.entities.get(key)
                    if existing is None:
                        self.create_entity(
                            proposal.world_id,
                            proposal.branch_id,
                            mutation.name,
                            mutation.entity_type,
                            mutation.public_state,
                            secret_state=mutation.secret_state,
                            controller_actor_id=mutation.controller_actor_id,
                            entity_id=mutation.entity_id,
                            project=False,
                        )
                    elif existing != expected:
                        raise ValueError("idempotent entity mutation differs from entity")
            self.events[receipt.event.event_id] = receipt.event
            if receipt.decision_evidence is not None:
                self.human_decision_evidence[receipt.event.event_id] = receipt.decision_evidence
            self.command_history.setdefault(proposal.branch_id, []).append(
                ReplayRecord(
                    proposal=proposal,
                    result=receipt.result,
                    expected_state_hash=receipt.state_hash,
                    committed_revision=receipt.committed_revision,
                )
            )
        for grant in receipt.perceptions:
            self.perceptions[(grant.event_id, grant.observer_entity_id)] = grant
        if self.subjective_projector is not None:
            self.subjective_projector(receipt)
        return receipt

    def perception_grant(
        self, event_id: uuid.UUID, observer_entity_id: uuid.UUID
    ) -> PerceptionGrant | None:
        return self.perceptions.get((event_id, observer_entity_id))

    def perceptions_for_entity(
        self,
        world_id: uuid.UUID,
        branch_id: uuid.UUID,
        observer_entity_id: uuid.UUID,
    ) -> tuple[PerceptionGrant, ...]:
        return tuple(
            sorted(
                (
                    grant
                    for grant in self.perceptions.values()
                    if grant.world_id == world_id
                    and grant.branch_id == branch_id
                    and grant.observer_entity_id == observer_entity_id
                ),
                key=lambda item: str(item.event_id),
            )
        )

    def create_snapshot(self, world_id: uuid.UUID) -> SnapshotManifest:
        world = self.worlds[world_id]
        return self.create_branch_snapshot(world.canonical_branch_id)

    def create_branch_snapshot(self, branch_id: uuid.UUID) -> SnapshotManifest:
        def capture():
            state = self.states.get(branch_id)
            through = len(self.command_history.get(branch_id, []))
            metadata = {
                str(entity_id): SnapshotEntity.model_validate(
                    row.model_dump(exclude={"public_state"})
                ).model_dump(mode="json")
                for (scope, entity_id), row in self.entities.items()
                if scope == branch_id
            }
            manifest = self.snapshot_store.create(
                state.world_id, branch_id, through, state.projections, entities=metadata
            )
            self.snapshots[manifest.snapshot_id] = manifest
            return manifest

        return self.read_reference(capture)

    def create_trial(
        self,
        world_id: uuid.UUID,
        snapshot_id: uuid.UUID,
        seed: int,
        *,
        branch_id: uuid.UUID | None = None,
        run_id: uuid.UUID | None = None,
    ) -> tuple[BranchState, RunRecord]:
        return self.read_reference(
            lambda: self._create_trial(world_id, snapshot_id, seed, branch_id, run_id)
        )

    def _create_trial(self, world_id, snapshot_id, seed, branch_id=None, run_id=None):
        self.worlds[world_id]
        manifest = self.snapshots[snapshot_id]
        if manifest.world_id != world_id:
            raise ValueError("snapshot does not belong to world")
        branch_id = branch_id or stable_id(f"trial:{snapshot_id}:{seed}")
        existing_snapshot = self.branch_snapshot_ids.get(branch_id)
        if existing_snapshot is not None and existing_snapshot != snapshot_id:
            raise ValueError("existing trial differs from requested snapshot identity")
        try:
            branch = self.states.get(branch_id)
        except BranchIsolationError:
            payload = self.snapshot_store.load(manifest)
            if manifest.contract_version != "2.1.0":
                raise ValueError(
                    "snapshot lacks frozen entity metadata; create a new snapshot"
                ) from None
            branch = BranchState(
                world_id=world_id,
                branch_id=branch_id,
                kind=BranchKind.TRIAL,
                projections=payload["projections"],
                base_snapshot_hash=manifest.state_hash,
            )
            records = {}
            for key, raw in payload["entities"].items():
                metadata = SnapshotEntity.model_validate(raw)
                projected = branch.projections["tabletop.entities"][key]
                records[(branch_id, metadata.entity_id)] = EntityRecord(
                    **metadata.model_dump(exclude={"branch_id", "name", "entity_type"}),
                    branch_id=branch_id,
                    name=projected["name"],
                    entity_type=projected["entity_type"],
                    public_state={
                        k: v for k, v in projected.items() if k not in {"name", "entity_type"}
                    },
                )
            self.states.add(branch)
            self.entities.update(records)
        if (branch.world_id, branch.kind, branch.base_snapshot_hash) != (
            world_id,
            BranchKind.TRIAL,
            manifest.state_hash,
        ):
            raise ValueError("existing trial differs from requested snapshot lineage")
        self.branch_snapshot_ids[branch_id] = snapshot_id
        run_id = run_id or stable_id(f"run:{branch_id}:{seed}")
        run = self.runs.setdefault(
            run_id,
            RunRecord(
                run_id=run_id,
                world_id=world_id,
                branch_id=branch_id,
                kind=RunKind.EVALUATION,
                status="RUNNING",
                seed=seed,
            ),
        )
        if (run.world_id, run.branch_id, run.kind, run.seed) != (
            world_id,
            branch_id,
            RunKind.EVALUATION,
            seed,
        ):
            raise ValueError("existing trial run differs from requested identity")
        return branch, run

    def replay(self, branch_id: uuid.UUID) -> BranchState:
        base = self.replay_bases.get(branch_id)
        if base is None:
            return self.states.get(branch_id).working_copy()
        offset = self.replay_offsets.get(branch_id, 0)
        return ReplayEngine.replay(base, tuple(self.command_history.get(branch_id, ())[offset:]))

    def visible_events(self, actor_id: uuid.UUID) -> tuple[Any, ...]:
        visible = []
        for event in sorted(self.events.values(), key=lambda item: item.created_at):
            authority = self.world_authorities.get((event.world_id, actor_id))
            if authority is not None and VisibilityPolicy.event_for(event, authority) is not None:
                visible.append(event)
        return tuple(visible)

    def bootstrap_demo(self) -> dict[str, uuid.UUID]:
        if self.worlds:
            world = next(iter(self.worlds.values()))
            run = next(
                run
                for run in self.runs.values()
                if run.world_id == world.world_id and run.branch_id == world.canonical_branch_id
            )
            actor = next(iter(self.authorities_for_world(world.world_id)))
            return {
                "world_id": world.world_id,
                "branch_id": world.canonical_branch_id,
                "run_id": run.run_id,
                "actor_id": actor.actor_id,
            }
        world_id = stable_id("demo:world")
        branch_id = stable_id("demo:branch:canonical")
        world = self.create_world(
            "Eclipse Keep", "eclipse-keep", world_id=world_id, branch_id=branch_id
        )
        hero_id = stable_id("demo:entity:hero")
        actor = self.create_actor(
            "Local GM",
            ActorKind.HUMAN,
            {"GM", "PLAYER", "OBSERVER"},
            {
                "world.read",
                "world.read.all",
                "entity.control",
                "entity.act",
                "entity.create",
                "entity.read.secret",
                "action.propose",
                "action.commit",
                "run.branch",
                "metric.evaluate",
                "canonical.promote",
                "faction.manage",
                "divine.invoke",
                "mind.read.all",
                "mind.write.all",
            },
            {hero_id},
            stable_id("demo:actor:operator"),
            world.world_id,
        )
        self.create_entity(
            world_id,
            branch_id,
            "Aster Vale",
            "PLAYER_CHARACTER",
            {
                "x": 2,
                "y": 3,
                "hp": 24,
                "max_hp": 24,
                "armor": 14,
                "mana": 12,
                "gold": 40,
                "inventory": {"healing_herb": 2},
                "faction": "keepers",
                "conditions": [],
            },
            controller_actor_id=actor.actor_id,
            entity_id=hero_id,
        )
        self.create_entity(
            world_id,
            branch_id,
            "Ash Wolf",
            "NPC",
            {
                "x": 3,
                "y": 3,
                "hp": 11,
                "max_hp": 11,
                "armor": 11,
                "mana": 0,
                "gold": 0,
                "inventory": {},
                "faction": "wild",
                "conditions": [],
            },
            entity_id=stable_id("demo:entity:wolf"),
        )
        self.create_entity(
            world_id,
            branch_id,
            "Mara Venn",
            "NPC",
            {
                "x": 4,
                "y": 2,
                "hp": 18,
                "max_hp": 18,
                "armor": 10,
                "mana": 0,
                "gold": 120,
                "inventory": {"healing_herb": 20},
                "faction": "merchants",
                "conditions": [],
            },
            entity_id=stable_id("demo:entity:merchant"),
        )
        run = next(run for run in self.runs.values() if run.world_id == world.world_id)
        return {
            "world_id": world.world_id,
            "branch_id": branch_id,
            "run_id": run.run_id,
            "actor_id": actor.actor_id,
            "hero_id": hero_id,
        }
