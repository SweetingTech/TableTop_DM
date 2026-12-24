from __future__ import annotations

import copy
import hmac
import ipaddress
import json
import os
import uuid
from datetime import date, datetime
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlsplit
from urllib.request import urlopen

import psycopg2
from flask import Flask, g, jsonify, make_response, request, send_from_directory
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StrictBool, ValidationError

from cognition.behavior import DIRECTIONS, HumanMovementEvidence, behavior_profile, movement_frame
from cognition.behavior_store import PostgresBehaviorEvidence
from cognition.character_decisions import (
    CharacterContextPending,
    CharacterProposalRepository,
    CharacterProposalScope,
    InMemoryCharacterProposals,
)
from cognition.choice_state import choice_frame, speech_cadence
from cognition.choice_store import PostgresChoiceEvidence, persist_choice_bundle
from cognition.choices import (
    ROUTE_EVIDENCE_VERSION,
    SUPPORT_EVIDENCE_VERSION,
    HumanChoiceEvidence,
    choice_profile,
    describe_options,
    option_key,
)
from cognition.context import require_projected_experience
from cognition.control import ControlConflict, HandoffRequest, InMemoryControllers, PresenceRequest
from cognition.deliberation import DeliberationProvider
from cognition.engine import (
    DecisionAction,
    DecisionRequest,
    LayeredDecisionEngine,
    SubjectiveStatePipeline,
)
from cognition.knowledge import KNOWLEDGE_VERSION, search_known_lore
from cognition.models import Observation, RelationshipVector, RuntimeAssignment, RuntimeKind
from cognition.narration import (
    InMemoryNarrations,
    NarrationEntry,
    NarrationRepository,
    NarrationRequest,
    build_narration,
    require_narration_access,
)
from cognition.openai_compatible import (
    DELIBERATION_PROMPT,
    configured_deliberation,
    configured_dialogue,
    configured_operator,
)
from cognition.perception import PerceptionProfile
from cognition.planning import GoapAction
from cognition.postgres import PostgresMindRepository
from cognition.postgres_control import PostgresControllers
from cognition.postgres_decisions import PostgresCharacterProposals
from cognition.postgres_narration import PostgresNarrations
from cognition.projector import WorldEventProjector
from cognition.reflexes import ReflexRule
from cognition.relationships import (
    RelationshipChangeRecord,
    RelationshipEngine,
    RelationshipModifiers,
)
from cognition.runner import CharacterDecisionService, CharacterRunner
from cognition.store import MindStore
from domains.tabletop.campaign.operator.planning import OperatorPlanningProvider
from domains.tabletop.campaign.operator.principal import grant_status, principal_id
from domains.tabletop.campaign.story import CHOOSE
from domains.tabletop.campaign.story import visible_offers as visible_story_offers
from domains.tabletop.character_actions import ACTION_CATALOG_VERSION
from domains.tabletop.character_bindings import (
    InMemoryCharacterBindings,
    PostgresCharacterBindings,
    new_binding,
)
from domains.tabletop.character_context import resolve_character_context
from domains.tabletop.character_identity import CharacterIdentity
from domains.tabletop.character_state import CharacterBodyUnavailable, project_character_state
from domains.tabletop.checks import latest as latest_check
from domains.tabletop.magic.tactical import StartingResources
from domains.tabletop.portal import (
    InMemoryPortalRepository,
    PostgresPortalRepository,
    TabletopPortalService,
)
from domains.tabletop.receipts import present_command_result
from domains.tabletop.spatial.presentation import visible_maps
from domains.tabletop.spatial.refresh import command_scene_cursor, scene_refresh_status
from domains.tabletop.spatial.scene import PerceivedScene
from domains.tabletop.spatial.service import build_perceived_scene, require_scene_access
from domains.tabletop.timeline_corrections import CORRECT
from experiments.aggregation import compare_reports
from experiments.calibration import CalibrationEngine, CalibrationStore
from experiments.executor import ApplicationBranchExecutor
from experiments.history import ExperimentHistoryStore
from experiments.jobs import JobContext, JobManager
from experiments.models import (
    CohortReport,
    JobRecord,
    ScenarioDefinition,
    SnapshotReference,
    TrialOutput,
    scenario_version_key,
)
from experiments.onboarding import OnboardingExperiment
from experiments.reference_runner import ReferenceScenarioRunner
from experiments.repository import (
    InMemoryExperimentRepository,
    PostgresExperimentRepository,
)
from experiments.scenario_queue import QueuedTrials, ScenarioDispatch, is_dispatched
from experiments.telemetry import (
    PostgresTelemetryRepository,
    TelemetryRecorder,
    TelemetrySettingsStore,
)
from identity.models import AuthenticatedUser, UserAccount, UserProfile
from identity.repository import (
    InMemoryIdentityRepository,
    PostgresIdentityRepository,
    kernel_authority,
)
from identity.service import AuthenticationError, IdentityService
from infra.migrate import DEFAULT_MIGRATIONS_DIR, discover
from kernel.api.agent_play import control_view, register_agent_play
from kernel.api.agent_players import AgentPlayers
from kernel.api.campaign_checkpoints import (
    register_checkpoint_capture,
    register_checkpoint_holds,
    register_checkpoint_schedules,
)
from kernel.api.lantern import register_lantern
from kernel.api.provider_settings import Providers
from kernel.api.roster import finalize_member
from kernel.application import RunRecord, SimulationApplication
from kernel.branching import ConsequencePackage
from kernel.campaign_activation import ACTIVATE_CAMPAIGN_REVISION
from kernel.checkpoint_holds import PostgresCheckpointHolds
from kernel.checkpoint_schedules import PostgresCheckpointSchedules
from kernel.contracts import Actor, ActorKind, BranchKind, CommandProposal, RunKind
from kernel.control import ControllerState, ControlScope
from kernel.database import execute_one
from kernel.errors import BranchIsolationError, KernelError
from kernel.postgres_campaign_checkpoints import PostgresCampaignCheckpoints
from kernel.postgres_control_plane import PostgresControlPlane
from kernel.postgres_repository import PostgresCommandRepository
from kernel.revision_activation import PostgresRevisionActivation
from kernel.revision_resume import PostgresRevisionResume
from kernel.state import BranchState, InMemoryStateStore
from kernel.visibility import VisibilityPolicy
from persona.compilation import PersonaCompiler
from persona.generation import PersonaGenerator
from persona.models import CompiledPersona, PersonaPurpose
from persona.postgres import PostgresPersonaRepository
from persona.registry import PersonaSchemaRegistry
from persona.validation import PersonaValidator
from persona.versioning import PersonaVersioning
from population import CohortDefinition, PopulationLifecycle, PopulationStore
from population.postgres import PostgresPopulationRepository


class WorldCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    slug: str | None = Field(default=None, pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$")


class ActorCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    display_name: str = Field(min_length=1, max_length=160)
    kind: ActorKind = ActorKind.HUMAN
    world_id: uuid.UUID | None = None
    roles: set[str] = Field(default_factory=set)
    capabilities: set[str] = Field(default_factory=set)


class EntityCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    entity_type: str = Field(min_length=1, max_length=120)
    public_state: dict[str, Any] = Field(default_factory=dict)
    secret_state: dict[str, Any] = Field(default_factory=dict)
    controller_actor_id: uuid.UUID | None = None


class RunCreateRequest(BaseModel):
    world_id: uuid.UUID
    branch_id: uuid.UUID | None = None
    kind: RunKind = RunKind.LIVE
    seed: int | None = None


class CharacterProposalRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    run_id: uuid.UUID
    idempotency_key: str = Field(min_length=1, max_length=200)


class PersonaGenerateRequest(BaseModel):
    seed: int
    purpose: PersonaPurpose = PersonaPurpose.SIMULATED_PLAYTESTER
    fixed: dict[str, Any] = Field(default_factory=dict)


class PersonaCreateRequest(BaseModel):
    seed: int
    purpose: PersonaPurpose | None = None
    dimensions: dict[str, Any] = Field(default_factory=dict)
    persona_id: uuid.UUID | None = None
    parent_version_id: uuid.UUID | None = None


class PromptRequest(BaseModel):
    situation_summary: str = Field(default="", max_length=8_000)
    relevant_traits: tuple[str, ...] = ()
    max_tokens: int = Field(default=800, ge=1, le=8_000)
    max_characters: int = Field(default=3_200, ge=1, le=32_000)


class PopulationGenerateRequest(BaseModel):
    name: str = Field(default="Generated population", min_length=1, max_length=160)
    size: int = Field(default=500, ge=1, le=100_000)
    seed: int = 17
    world_id: uuid.UUID | None = None
    branch_id: uuid.UUID | None = None


class PopulationSampleRequest(BaseModel):
    strata: tuple[str, ...] = ("rules_familiarity",)
    per_cell: int = Field(default=5, ge=1, le=1_000)
    seed: int = 99
    filters: dict[str, Any] = Field(default_factory=dict)


class MaterializeRequest(BaseModel):
    persona_id: uuid.UUID
    profile: dict[str, Any]
    persistent_state: dict[str, Any] = Field(default_factory=dict)
    world_step: int = Field(default=0, ge=0)
    world_id: uuid.UUID | None = None
    branch_id: uuid.UUID | None = None


class ActivateRequest(BaseModel):
    active_state: dict[str, Any]
    world_step: int = Field(ge=0)
    world_id: uuid.UUID | None = None
    branch_id: uuid.UUID | None = None


class DeactivateRequest(BaseModel):
    compressed_state: dict[str, Any] = Field(default_factory=dict)
    world_step: int = Field(ge=0)
    world_id: uuid.UUID | None = None
    branch_id: uuid.UUID | None = None


class PopulationBulkRequest(BaseModel):
    count: int = Field(ge=1, le=10_000)
    world_id: uuid.UUID | None = None
    branch_id: uuid.UUID | None = None


class OnboardingJobRequest(BaseModel):
    cohort_size: int = Field(default=12, ge=1, le=1_000)
    seeds: tuple[int, ...] = Field(default=(101, 202, 303), min_length=1, max_length=20)
    include_trials: int = Field(default=12, ge=0, le=100)


class ScenarioRunRequest(BaseModel):
    queue: bool = False
    version: str | None = Field(default=None, min_length=1, max_length=80)
    cohort_size: int | None = Field(default=None, ge=1, le=1_000)
    seeds: tuple[int, ...] | None = Field(default=None, min_length=1, max_length=20)
    include_trials: int = Field(default=12, ge=0, le=100)


class CalibrationRequest(BaseModel):
    synthetic_metrics: dict[str, float]
    human_metrics: dict[str, float]
    policy_version: str = Field(min_length=1)
    evidence_version: str = Field(min_length=1)
    evidence_metadata: dict[str, Any] = Field(default_factory=dict)


class CalibrationReviewRequest(BaseModel):
    reviewer: str = Field(default="Local operator", min_length=1, max_length=160)
    decision: Literal["APPROVED", "REJECTED"]
    rationale: str = Field(default="", max_length=2_000)


class CalibrationPromotionRequest(BaseModel):
    promoted_by: str = Field(default="Local operator", min_length=1, max_length=160)


class TelemetryUpdateRequest(BaseModel):
    enabled: bool | None = None
    retention_days: int | None = Field(default=None, ge=1, le=3_650)


class TelemetryImportRequest(BaseModel):
    events: tuple[dict[str, Any], ...] = Field(max_length=10_000)


class CognitionDecisionApiRequest(BaseModel):
    mode: Literal["EVALUATION"] = "EVALUATION"
    persona_id: uuid.UUID
    seed: int
    actions: tuple[DecisionAction, ...] = Field(min_length=1)
    situation: dict[str, Any] = Field(default_factory=dict)
    actor_id: uuid.UUID | None = None
    embodied_entity_id: uuid.UUID
    world_id: uuid.UUID | None = None
    branch_id: uuid.UUID | None = None
    run_id: uuid.UUID | None = None
    idempotency_key: str | None = Field(default=None, max_length=200)
    utility_margin: float = Field(default=0.15, ge=0)
    novel_or_ambiguous: bool = False
    allow_llm: bool = False
    reflex_rules: tuple[ReflexRule, ...] = ()
    planning_goal: dict[str, Any] = Field(default_factory=dict)
    planning_actions: tuple[GoapAction, ...] = ()
    planner_max_depth: int = Field(default=6, ge=0, le=32)
    planner_max_nodes: int = Field(default=256, ge=1, le=10_000)


class CharacterCognitionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mode: Literal["CHARACTER"]
    world_id: uuid.UUID
    branch_id: uuid.UUID
    run_id: uuid.UUID
    embodied_entity_id: uuid.UUID
    idempotency_key: str = Field(min_length=1, max_length=200)


class RuntimeScopeRequest(BaseModel):
    world_id: uuid.UUID
    branch_id: uuid.UUID
    run_id: uuid.UUID


class RuntimeAssignmentRequest(RuntimeScopeRequest):
    runtime_kind: RuntimeKind
    runtime_config: dict[str, Any] = Field(default_factory=dict)


class ObservationRequest(BaseModel):
    # Honoured for the operator/automation boundary only; a session observes as its own actor.
    observer_actor_id: uuid.UUID | None = None
    observer_entity_id: uuid.UUID
    acuity: float = Field(default=1, ge=0, le=1)
    confidence_bias: float = Field(default=0, ge=-1, le=1)
    allowed_payload_fields: tuple[str, ...] | None = None
    hidden_payload_fields: frozenset[str] = frozenset()
    memory_summary: str | None = None
    emotional_weight: float = Field(default=0, ge=-1, le=1)
    importance: float = Field(default=0.5, ge=0, le=1)


class RelationshipRequest(BaseModel):
    target_entity_id: uuid.UUID
    source_event_id: uuid.UUID
    event_type: str | None = Field(default=None, min_length=1, max_length=120)
    deltas: dict[str, float] | None = None
    modifiers: RelationshipModifiers = Field(default_factory=RelationshipModifiers)


class SnapshotRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    branch_id: uuid.UUID | None = None


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=256)


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=256)
    new_password: str = Field(min_length=12, max_length=256)


class ProfileRequest(BaseModel):
    display_name: str = Field(min_length=1, max_length=160)
    legal_name: str | None = Field(default=None, max_length=200)
    email: str | None = Field(default=None, max_length=320)
    date_of_birth: date | None = None
    pronouns: str | None = Field(default=None, max_length=80)
    timezone: str = Field(default="UTC", min_length=1, max_length=100)
    locale: str = Field(default="en-US", min_length=2, max_length=40)
    bio: str | None = Field(default=None, max_length=4000)
    avatar_uri: str | None = Field(default=None, max_length=2000)

    def profile(self) -> UserProfile:
        def optional(value: str | None) -> str | None:
            return value.strip() or None if value is not None else None

        return UserProfile(
            display_name=self.display_name.strip(),
            legal_name=optional(self.legal_name),
            email=optional(self.email),
            date_of_birth=self.date_of_birth,
            pronouns=optional(self.pronouns),
            timezone=self.timezone,
            locale=self.locale,
            bio=optional(self.bio),
            avatar_uri=optional(self.avatar_uri),
        )


class AdminUserCreateRequest(BaseModel):
    username: str = Field(min_length=3, max_length=64)
    temporary_password: str = Field(min_length=12, max_length=256)
    profile: ProfileRequest


class CharacterBindingRequest(BaseModel):
    model_config = {"extra": "forbid"}
    character_id: uuid.UUID
    run_id: uuid.UUID
    card_revision_id: uuid.UUID
    persona_version_id: uuid.UUID | None = None
    replaces_binding_id: uuid.UUID | None = None


class AdminUserUpdateRequest(BaseModel):
    username: str | None = Field(default=None, min_length=3, max_length=64)
    is_active: bool | None = None
    profile: ProfileRequest | None = None


class PasswordResetRequest(BaseModel):
    temporary_password: str = Field(min_length=12, max_length=256)


class GlobalRolesRequest(BaseModel):
    roles: set[Literal["ADMIN"]] = Field(default_factory=set)


class WorldRolesRequest(BaseModel):
    roles: set[Literal["DM", "PLAYER"]] = Field(default_factory=set)


class CharacterCreateRequest(BaseModel):
    model_config = ConfigDict(extra="allow")

    creation_method: Literal["BUILT", "GENERATED", "IMPORTED"] = "BUILT"
    name: str | None = Field(default=None, max_length=160)
    source_filename: str | None = Field(default=None, max_length=255)
    seed: int | None = None
    authored_identity: CharacterIdentity = Field(default_factory=CharacterIdentity)


class CharacterUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="allow")

    authored_identity: CharacterIdentity | None = None


class GameCreateRequest(BaseModel):
    model_config = ConfigDict(extra="allow")

    world_id: uuid.UUID
    name: str = Field(min_length=1, max_length=160)
    max_players: int = Field(default=6, ge=1, le=20, strict=True)


class GameUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="allow")

    max_players: int | None = Field(default=None, ge=1, le=20, strict=True)


class GameMemberRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    user_id: uuid.UUID
    character_id: uuid.UUID | None = None
    membership_role: Literal["PLAYER", "CO_DM"] = "PLAYER"
    status: Literal["INVITED", "JOINED", "READY"] = "INVITED"


class InvitationResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    accept: StrictBool
    membership_role: Literal["PLAYER", "CO_DM"]
    character_id: uuid.UUID | None = None


class SessionFinishRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    public_notes: str = Field(default="", max_length=16000)
    dm_notes: str = Field(default="", max_length=16000)


class GameSessionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(default="Game Session", min_length=1, max_length=160, pattern=r"\S")
    scheduled_for: AwareDatetime | None = None
    status: Literal["SCHEDULED", "LIVE", "PAUSED", "COMPLETED", "CANCELLED"] = "SCHEDULED"
    public_notes: str = Field(default="", max_length=16000)
    dm_notes: str = Field(default="", max_length=16000)


def _json(model: Any, status: int = 200):
    if hasattr(model, "model_dump"):
        payload = model.model_dump(mode="json")
    else:
        payload = model
    return jsonify(payload), status


def create_app(
    simulation: SimulationApplication | None = None,
    *,
    artifact_root: Path | None = None,
    deliberation_provider: DeliberationProvider | None = None,
    operator_provider: OperatorPlanningProvider | None = None,
    restore_inline_jobs: bool = True,
) -> Flask:
    root = (artifact_root or Path(os.environ.get("TTDM_ARTIFACT_ROOT", "artifacts"))).resolve()
    static_root = Path(__file__).resolve().parents[2] / "static" / "v2"
    app = Flask(__name__, static_folder=None)
    simulation = simulation or SimulationApplication(root / "snapshots")
    demo = simulation.bootstrap_demo()
    database_dsn = os.environ.get("DATABASE_URL")
    expected_migration = discover(DEFAULT_MIGRATIONS_DIR)[-1].version if database_dsn else None
    identity_repository = (
        PostgresIdentityRepository(database_dsn, bootstrap_actor_id=demo["actor_id"])
        if database_dsn
        else InMemoryIdentityRepository(bootstrap_actor_id=demo["actor_id"])
    )
    identity = IdentityService(identity_repository)
    portal = TabletopPortalService(
        PostgresPortalRepository(database_dsn) if database_dsn else InMemoryPortalRepository(),
        identity_repository,
    )
    durable_control: PostgresControlPlane | None = None
    if database_dsn:
        durable_control = PostgresControlPlane(database_dsn)
        durable_control.sync(simulation)
        for world_id in simulation.worlds:
            identity.sync_admin_world(world_id)
        durable_control.hydrate(simulation)
        simulation.configure_durable(
            PostgresCommandRepository(database_dsn, simulation.bus.event_factory),
            durable_control.load_projection,
            durable_control.persist_snapshot,
        )
    registry = PersonaSchemaRegistry.load_default()
    generator = PersonaGenerator(registry)
    compiler = PersonaCompiler()
    persona_validator = PersonaValidator(registry)
    onboarding = OnboardingExperiment()
    jobs = JobManager()
    experiment_history = ExperimentHistoryStore(root / "experiments")
    calibrations = CalibrationStore(root / "calibration")
    telemetry_settings = TelemetrySettingsStore(database_dsn)
    telemetry = TelemetryRecorder(
        telemetry_settings,
        PostgresTelemetryRepository(database_dsn, demo["actor_id"]) if database_dsn else None,
    )
    minds = MindStore()
    character_bindings = (
        PostgresCharacterBindings(database_dsn) if database_dsn else InMemoryCharacterBindings()
    )
    app.extensions["character_bindings"] = character_bindings
    narrations: NarrationRepository = (
        PostgresNarrations(database_dsn) if database_dsn else InMemoryNarrations()
    )
    mind_repository = PostgresMindRepository(database_dsn) if database_dsn else None
    if mind_repository is not None:
        for entity in simulation.entities.values():
            state, observations, relationships = mind_repository.load_projection(
                world_id=entity.world_id,
                branch_id=entity.branch_id,
                entity_id=entity.entity_id,
                actor_id=demo["actor_id"],
            )
            minds.restore(
                state,
                branch_id=entity.branch_id,
                observations=observations,
                relationships=relationships,
            )
            for assignment in mind_repository.list_runtime_assignments(
                world_id=entity.world_id,
                branch_id=entity.branch_id,
                entity_id=entity.entity_id,
                actor_id=demo["actor_id"],
            ):
                minds.set_runtime_assignment(assignment)
    subjective_pipeline = SubjectiveStatePipeline()
    decision_engine = LayeredDecisionEngine()
    relationship_engine = RelationshipEngine()
    ordered_projector = WorldEventProjector(database_dsn) if database_dsn else None

    def project_pending(topic: str | None = None) -> None:
        if ordered_projector is not None:
            try:
                ordered_projector.run_once(topic=topic)
            except psycopg2.Error as exc:
                # Committed outbox work remains available to another projector poll.
                app.logger.warning("subjective outbox unavailable: %s", type(exc).__name__)

    def project_branch(event: Any) -> None:
        project_pending(topic=f"world.{event.world_id}.branch.{event.branch_id}")

    def project_subjective_event(event: Any, grants: Any) -> None:
        for grant in grants:
            profile_actor_id = grant.controller_actor_id or demo["actor_id"]
            existing = minds.get(grant.observer_entity_id, branch_id=event.branch_id)
            update = subjective_pipeline.process(
                event,
                PerceptionProfile(
                    observer_entity_id=grant.observer_entity_id,
                    observer_actor_id=profile_actor_id,
                ),
                grant=grant,
                existing_beliefs=existing.beliefs,
            )
            if update.observation is None or minds.has_observation(
                update.observation.observation_id, branch_id=event.branch_id
            ):
                continue
            minds.apply_subjective_update(
                grant.observer_entity_id, update, branch_id=event.branch_id
            )

    if ordered_projector is not None:
        simulation.configure_subjective_projector(lambda receipt: project_branch(receipt.event))
        project_pending()
    else:
        simulation.configure_subjective_projector(
            lambda receipt: project_subjective_event(receipt.event, receipt.perceptions)
        )
        for event in simulation.events.values():
            project_subjective_event(
                event,
                tuple(
                    grant
                    for grant in simulation.perceptions.values()
                    if grant.event_id == event.event_id
                ),
            )
    personas: dict[uuid.UUID, Any] = {}
    persona_versions: dict[uuid.UUID, Any] = {}
    bound_profiles: dict[tuple[uuid.UUID, uuid.UUID, str], CompiledPersona] = {}
    character_proposals: CharacterProposalRepository = (
        PostgresCharacterProposals(database_dsn) if database_dsn else InMemoryCharacterProposals()
    )
    persona_repository: PostgresPersonaRepository | None = None
    if database_dsn:
        persona_repository = PostgresPersonaRepository(database_dsn, registry)
        persona_repository.sync_schema()
        for stored_version in persona_repository.list_versions():
            persona_versions[stored_version.version_id] = stored_version
            personas[stored_version.blueprint.persona_id] = stored_version.blueprint

    def pinned_character_profile(
        persona: uuid.UUID, version: uuid.UUID, compiler_version: str
    ) -> CompiledPersona | None:
        from persona.compilation.compiler import character_trait_names

        profile = (
            persona_repository.get_compiled(persona, version, compiler_version)
            if persona_repository
            else bound_profiles.get((persona, version, compiler_version))
        )
        record = persona_versions.get(version)
        if record is None and profile is not None and persona_repository:
            record = next(
                (row for row in persona_repository.list_versions() if row.version_id == version),
                None,
            )
            if record is not None:
                persona_versions[version] = record
        if (
            profile is None
            or record is None
            or record.blueprint.persona_id != persona
            or record.blueprint.purpose is not PersonaPurpose.CHARACTER
        ):
            return None
        allowed = character_trait_names()
        return profile.model_copy(
            update={
                "deep_traits": {
                    name: value
                    for name, value in record.blueprint.dimensions.items()
                    if name in allowed
                }
            }
        )

    def controller_snapshot() -> SimulationApplication:
        if durable_control is None:
            return simulation
        fresh = SimulationApplication(simulation.snapshot_store.root)
        durable_control.hydrate(fresh)
        fresh.configure_durable(
            simulation.durable_repository,
            durable_control.load_projection,
            durable_control.persist_snapshot,
        )
        fresh.goal_input_reader = simulation.goal_input_reader
        return fresh

    def peer_snapshot(
        *, auth_only: bool = False, scope: ControlScope | None = None
    ) -> SimulationApplication:
        if durable_control is None:
            return simulation
        return durable_control.peer_snapshot(simulation, auth_only=auth_only, scope=scope)

    def controller_minds(scope: ControlScope, actor_id: uuid.UUID) -> MindStore:
        if mind_repository is None:
            return minds
        state, observations, relationships = mind_repository.load_projection(
            world_id=scope.world_id,
            branch_id=scope.branch_id,
            entity_id=scope.entity_id,
            actor_id=actor_id,
        )
        observed = MindStore()
        observed.restore(
            state, branch_id=scope.branch_id, observations=observations, relationships=relationships
        )
        return observed

    def inspect_observer(event: Any, entity_id: uuid.UUID, actor_id: uuid.UUID) -> dict:
        scope = ControlScope(
            world_id=event.world_id,
            branch_id=event.branch_id,
            run_id=event.run_id,
            entity_id=entity_id,
        )
        return controller_minds(scope, actor_id).inspect(entity_id, branch_id=event.branch_id)

    def store_controller_runtime(state: ControllerState) -> None:
        previous = minds.runtime_assignment(
            world_id=state.world_id,
            branch_id=state.branch_id,
            run_id=state.run_id,
            entity_id=state.entity_id,
        )
        minds.set_runtime_assignment(
            RuntimeAssignment(
                world_id=state.world_id,
                branch_id=state.branch_id,
                run_id=state.run_id,
                entity_id=state.entity_id,
                runtime_kind="HUMAN" if state.mode == "HUMAN" else "UTILITY",
                runtime_config=previous.runtime_config if previous else {},
            )
        )

    controllers = (
        PostgresControllers(database_dsn, demo["actor_id"])
        if database_dsn
        else InMemoryControllers(
            simulation,
            lambda scope, actor: character_bindings.latest(scope.key, actor_id=actor) is not None,
            store_controller_runtime,
            machine_actor_id=demo["actor_id"],
        )
    )
    evidence_reader = PostgresBehaviorEvidence(database_dsn) if database_dsn else None
    choice_evidence_reader = PostgresChoiceEvidence(database_dsn) if database_dsn else None

    def read_behavior(source, scope, actor_id, context, binding, profile):
        player = source.entities[(scope.branch_id, scope.entity_id)].controller_actor_id
        if player is None:
            player = binding.recorded_by
        evidence = (
            evidence_reader.read(scope, actor_id)
            if evidence_reader
            else tuple(
                (event, HumanMovementEvidence.model_validate(row.get("movement", row)))
                for event, row in tuple(simulation.human_decision_evidence.items())
                if event in simulation.events
                and row.get("movement", row) is not None
                and (
                    "movement" not in row
                    or all(
                        row.get(name) == row["movement"].get(name)
                        for name in (
                            "world_id",
                            "branch_id",
                            "run_id",
                            "entity_id",
                            "player_actor_id",
                            "character_id",
                            "binding_id",
                        )
                    )
                )
                and tuple(
                    row.get(name) for name in ("world_id", "branch_id", "run_id", "entity_id")
                )
                == tuple(map(str, scope.key))
            )[-256:]
        )
        return behavior_profile(
            context,
            profile,
            character_id=binding.character_id,
            binding_id=binding.binding_id,
            run_id=scope.run_id,
            player_actor_id=player,
            evidence=evidence,
        )

    def read_choices(source, scope, actor_id, context, binding, profile):
        player = (
            source.entities[(scope.branch_id, scope.entity_id)].controller_actor_id
            or binding.recorded_by
        )
        evidence = (
            choice_evidence_reader.read(scope, actor_id)
            if choice_evidence_reader
            else tuple(
                (event, HumanChoiceEvidence.model_validate(row["choices"]))
                for event, row in tuple(simulation.human_decision_evidence.items())
                if event in simulation.events
                and row.get("choices") is not None
                and all(
                    row.get(name) == row["choices"].get(name)
                    for name in (
                        "world_id",
                        "branch_id",
                        "run_id",
                        "entity_id",
                        "player_actor_id",
                        "character_id",
                        "binding_id",
                    )
                )
                and tuple(
                    row.get(name) for name in ("world_id", "branch_id", "run_id", "entity_id")
                )
                == tuple(map(str, scope.key))
            )[-256:]
        )
        return choice_profile(
            context,
            profile,
            run_id=scope.run_id,
            player_actor_id=player,
            character_id=binding.character_id,
            binding_id=binding.binding_id,
            evidence=evidence,
        )

    def capture_human_movement(proposal, before):
        if (
            proposal.command_type
            not in {
                "tabletop.spatial.move",
                "tabletop.dialogue.speak",
                "tabletop.combat.attack",
                "tabletop.combat.guard",
                "tabletop.magic.invoke",
                CHOOSE,
            }
            or proposal.input_origin != "HUMAN_INPUT"
            or proposal.decision_authorship != "HUMAN"
            or proposal.decision_trace_id is not None
            or proposal.embodied_entity_id is None
            or before.kind is not BranchKind.CANONICAL
        ):
            return None
        direction = DIRECTIONS.get((proposal.parameters.get("dx"), proposal.parameters.get("dy")))
        source = controller_snapshot()
        actor = source.actors[proposal.actor_id]
        entity = source.entities[(proposal.branch_id, proposal.embodied_entity_id)]
        if (
            actor.kind is not ActorKind.HUMAN
            or entity.controller_actor_id != proposal.actor_id
            or source.runs[proposal.run_id].kind is not RunKind.LIVE
        ):
            return None
        scope = (
            proposal.world_id,
            proposal.branch_id,
            proposal.run_id,
            proposal.embodied_entity_id,
        )
        binding = character_bindings.latest(scope, actor_id=proposal.actor_id)
        if binding is None:
            return None
        # Use the kernel's locked pre-command state, never a possibly stale API projection.
        snapshot = copy.copy(source)
        snapshot.states = InMemoryStateStore()
        snapshot.states.add(before.working_copy())
        control_scope = ControlScope(
            world_id=proposal.world_id,
            branch_id=proposal.branch_id,
            run_id=proposal.run_id,
            entity_id=proposal.embodied_entity_id,
        )
        observed = controller_minds(control_scope, proposal.actor_id)
        scene = build_perceived_scene(
            snapshot,
            observed,
            world_id=proposal.world_id,
            branch_id=proposal.branch_id,
            observer_entity_id=proposal.embodied_entity_id,
            actor_id=proposal.actor_id,
        )
        frame = movement_frame(scene)
        if frame is None:
            return None
        movement = (
            HumanMovementEvidence(
                world_id=proposal.world_id,
                branch_id=proposal.branch_id,
                run_id=proposal.run_id,
                entity_id=proposal.embodied_entity_id,
                player_actor_id=proposal.actor_id,
                character_id=binding.character_id,
                binding_id=binding.binding_id,
                projection_version=before.version,
                frame=frame,
                chosen=direction,
            ).model_dump(mode="json")
            if direction is not None and proposal.command_type == "tabletop.spatial.move"
            else None
        )
        choice = None
        try:
            resolved = resolve_character_context(
                simulation=snapshot,
                scene=scene,
                minds=observed,
                actor_id=proposal.actor_id,
                run_id=proposal.run_id,
                bindings=character_bindings,
                cards=portal.repository,
                profile_reader=pinned_character_profile,
                # Retain a physically perceived human route for audit during projection lag.
                # Incomplete evidence is ineligible for contextual learning.
                allow_pending_experience=proposal.command_type == CHOOSE,
            )
        except CharacterContextPending:
            # Movement uses the locked physical scene. Contextual training needs
            # the complete observations, which an in-flight projector may still own.
            pass
        else:
            state = choice_frame(scene, resolved.context.observations)
            selected = option_key(proposal.command_type, proposal.parameters)
            has_routes = bool(resolved.context.story_offers)
            if state and (
                state.threats or state.speech_ready or state.support_targets or has_routes
            ):
                options = describe_options(resolved.context, state)
                if selected in {option.key for option in options}:
                    cadence = (
                        speech_cadence(proposal.parameters["text"])
                        if proposal.command_type == "tabletop.dialogue.speak"
                        else None
                    )
                    choice = HumanChoiceEvidence(
                        version=(
                            ROUTE_EVIDENCE_VERSION
                            if has_routes
                            else SUPPORT_EVIDENCE_VERSION
                            if state.support_targets
                            else "speech-combat-behavior-1.2.0"
                            if cadence is not None
                            else "speech-combat-behavior-1.1.0"
                        ),
                        world_id=proposal.world_id,
                        branch_id=proposal.branch_id,
                        run_id=proposal.run_id,
                        entity_id=proposal.embodied_entity_id,
                        player_actor_id=proposal.actor_id,
                        character_id=binding.character_id,
                        binding_id=binding.binding_id,
                        projection_version=before.version,
                        frame=state,
                        options=options,
                        chosen_key=selected,
                        utterance_cadence=cadence,
                        experience_complete=resolved.experience_complete,
                    ).model_dump(mode="json")
        if movement is None and choice is None:
            return None
        return {
            "world_id": str(proposal.world_id),
            "branch_id": str(proposal.branch_id),
            "run_id": str(proposal.run_id),
            "entity_id": str(proposal.embodied_entity_id),
            "player_actor_id": str(proposal.actor_id),
            "character_id": str(binding.character_id),
            "binding_id": str(binding.binding_id),
            "movement": movement,
            "choices": choice,
        }

    simulation.bus.evidence_builder = capture_human_movement
    if simulation.durable_repository is not None:
        simulation.durable_repository.evidence_builder = capture_human_movement
        simulation.durable_repository.evidence_persister = persist_choice_bundle

    providers = Providers(root, static_root.parent)
    dialogue_provider = configured_dialogue()
    active_deliberation = deliberation_provider or configured_deliberation()
    deliberation_kind: Literal["LOCAL_LLM", "HOSTED_LLM"] = (
        "LOCAL_LLM"
        if getattr(active_deliberation, "runtime_kind", None) == "LOCAL_LLM"
        else "HOSTED_LLM"
    )
    live_decisions = CharacterDecisionService(
        snapshot=controller_snapshot,
        read_minds=controller_minds,
        bindings=character_bindings,
        cards=portal.repository,
        profiles=pinned_character_profile,
        proposals=character_proposals,
        reference=simulation if database_dsn is None else None,
        behavior_reader=read_behavior,
        choice_reader=read_choices,
        dialogue_provider=dialogue_provider,
        deliberation_provider=active_deliberation,
        deliberation_kind=deliberation_kind,
        provider_reader=providers.characters if providers.store.enabled else None,
        fixed_deliberation=deliberation_provider is not None,
    )
    app.extensions["controllers"] = controllers
    app.extensions["character_decisions"] = live_decisions
    populations: dict[uuid.UUID, dict[str, Any]] = {}
    population_lifecycles: dict[uuid.UUID, PopulationLifecycle] = {}
    population_repository = PostgresPopulationRepository(database_dsn) if database_dsn else None
    if population_repository is not None:
        for stored_population in population_repository.list_pools():
            population_id = uuid.UUID(stored_population["population_id"])
            populations[population_id] = stored_population
            population_lifecycles[population_id] = population_repository.load_lifecycle(
                population_id
            )
    reports: dict[uuid.UUID, Any] = dict(experiment_history.reports())
    trials: dict[uuid.UUID, TrialOutput] = {
        output.trial_id: output for output in experiment_history.trials()
    }
    scenarios: dict[tuple[str, str], ScenarioDefinition] = {
        ("player-onboarding", "1.0.0"): ScenarioDefinition(
            scenario_id="player-onboarding",
            version="1.0.0",
            name="First Light onboarding",
            description="Simulated player cohorts exercise the opening rules and quest flow.",
            cohort_size=12,
            seeds=(101, 202, 303),
            run_horizon_steps=24,
            stop_conditions=("onboarding.completed",),
            verifier_versions=("onboarding-verifier-1.0.0",),
            metric_contract={
                "completion_rate": "ratio",
                "mean_invalid_actions": "actions",
                "mean_help_requests": "requests",
            },
        )
    }
    for definition in experiment_history.scenarios():
        scenarios[(definition.scenario_id, definition.version)] = definition
    for definition in scenarios.values():
        experiment_history.save_scenario(definition)
    experiment_repository = (
        PostgresExperimentRepository(database_dsn, root / "experiments") if database_dsn else None
    )
    if experiment_repository is not None:
        for definition in tuple(scenarios.values()):
            experiment_repository.save_scenario(definition)
        for definition in experiment_repository.list_scenarios():
            scenarios[(definition.scenario_id, definition.version)] = definition
            experiment_history.save_scenario(definition)
        for report_id, report in experiment_repository.load_reports():
            reports.setdefault(report_id, report)
        for output in experiment_repository.load_trial_outputs():
            trials.setdefault(output.trial_id, output)

    dispatch = (
        ScenarioDispatch(experiment_repository, demo["actor_id"]) if experiment_repository else None
    )
    queue_enabled = dispatch is not None and bool(os.getenv("REDIS_URL"))
    if restore_inline_jobs:
        # An RQ delivery can start while the API is still running an inline cohort.
        # Only the API's own restart should recover its interrupted jobs.
        durable_jobs = {record.job_id: record for record in experiment_history.jobs()}
        if experiment_repository is not None:
            for record in experiment_repository.load_jobs():
                durable_jobs[record.job_id] = record
        for record in durable_jobs.values():
            if is_dispatched(record):
                continue  # Another process may be executing this attempt.
            restored = jobs.restore(record)
            if restored != record:
                experiment_history.save_job(restored)
                if experiment_repository is not None:
                    experiment_repository.save_job(restored)
    trial_repository: Any = experiment_repository or InMemoryExperimentRepository()
    if experiment_repository is None:
        for definition in scenarios.values():
            trial_repository.save_scenario(definition)

    app.extensions["simulation"] = simulation
    app.extensions["demo_ids"] = demo
    app.extensions["jobs"] = jobs
    app.extensions["experiment_history"] = experiment_history
    app.extensions["minds"] = minds

    def compiled_persona(persona_id: uuid.UUID):
        blueprint = personas[persona_id]
        versions = [
            record
            for record in persona_versions.values()
            if record.blueprint.persona_id == persona_id
        ]
        version = max(versions, key=lambda item: item.created_at) if versions else None
        compiled = compiler.compile(
            blueprint,
            persona_version=str(version.version_id) if version is not None else None,
        )
        if persona_repository is not None:
            persona_repository.save_compiled(compiled)
        return compiled

    def world_payload(world: Any) -> dict[str, Any]:
        live_run = next(
            (
                item
                for item in simulation.runs.values()
                if item.world_id == world.world_id
                and item.branch_id == world.canonical_branch_id
                and item.kind is RunKind.LIVE
            ),
            None,
        )
        return {
            **world.model_dump(mode="json"),
            "current_run_id": str(live_run.run_id) if live_run is not None else None,
            "updated_at": world.created_at.isoformat(),
        }

    def run_payload(run: Any) -> dict[str, Any]:
        return {
            **run.model_dump(mode="json"),
            "name": f"{run.kind.value.title()} run {str(run.run_id)[:8]}",
        }

    def branch_payload(state: Any) -> dict[str, Any]:
        base_snapshot_id = simulation.branch_snapshot_ids.get(state.branch_id)
        return {
            "branch_id": str(state.branch_id),
            "world_id": str(state.world_id),
            "name": (
                "Canonical"
                if state.kind.value == "CANONICAL"
                else f"Trial {str(state.branch_id)[:8]}"
            ),
            "kind": state.kind.value,
            "status": "ACTIVE",
            "base_snapshot_id": str(base_snapshot_id) if base_snapshot_id is not None else None,
            "state_hash": state.state_hash,
            "projection_version": state.version,
        }

    def snapshot_payload(manifest: Any) -> dict[str, Any]:
        return {
            **manifest.model_dump(mode="json"),
            "name": f"Snapshot {str(manifest.snapshot_id)[:8]}",
            "event_sequence": manifest.through_event_seq,
        }

    def population_payload(record: dict[str, Any]) -> dict[str, Any]:
        record = population_runtime.overlay(record)
        return {key: value for key, value in record.items() if not key.startswith("_")}

    def new_population_target(
        world_id: uuid.UUID | None,
        branch_id: uuid.UUID | None,
    ) -> tuple[uuid.UUID, uuid.UUID]:
        if branch_id is not None:
            state = simulation.states.get(branch_id)
            resolved_world = world_id or state.world_id
            if state.world_id != resolved_world:
                raise ValueError("population branch does not belong to target world")
            return resolved_world, branch_id
        resolved_world = world_id or demo["world_id"]
        return resolved_world, simulation.worlds[resolved_world].canonical_branch_id

    def population_target(
        record: dict[str, Any],
        world_id: uuid.UUID | None,
        branch_id: uuid.UUID | None,
    ) -> tuple[uuid.UUID, uuid.UUID]:
        stored_world = uuid.UUID(str(record["world_id"]))
        stored_branch = uuid.UUID(str(record["branch_id"]))
        resolved_world, resolved_branch = new_population_target(
            world_id or stored_world,
            branch_id or stored_branch,
        )
        if (resolved_world, resolved_branch) != (stored_world, stored_branch):
            raise ValueError("population target world and branch are immutable")
        return resolved_world, resolved_branch

    def ensure_population_version(
        record: dict[str, Any],
        persona_id: uuid.UUID,
        profile: dict[str, Any],
    ):
        versions = [
            item for item in persona_versions.values() if item.blueprint.persona_id == persona_id
        ]
        if versions:
            return max(versions, key=lambda item: item.created_at)
        row = PopulationStore(Path(record["artifact"])).get(persona_id)
        blueprint = generator.generate(int(row["seed"]))
        if blueprint.persona_id != persona_id:
            raise ValueError("population artifact persona identity is inconsistent")
        if profile and profile != blueprint.dimensions:
            raise ValueError("materialization profile differs from immutable population artifact")
        version = PersonaVersioning.record(blueprint)
        if persona_repository is not None:
            persona_repository.save_version(version)
        personas[persona_id] = blueprint
        persona_versions[version.version_id] = version
        return version

    def canonical_entity(entity_id: uuid.UUID, source: SimulationApplication | None = None):
        source = source or simulation
        for (branch_id, identity), entity in source.entities.items():
            world = source.worlds.get(entity.world_id)
            if (
                identity == entity_id
                and world is not None
                and branch_id == world.canonical_branch_id
            ):
                return entity
        raise KeyError(entity_id)

    def timeline_visible(
        source: SimulationApplication,
        world_id: uuid.UUID,
        branch_id: uuid.UUID,
        actor_id: uuid.UUID,
    ) -> bool:
        world = source.worlds[world_id]
        return (
            branch_id == world.canonical_branch_id
            or source.states.get(branch_id).kind is BranchKind.TRIAL
            or "world.read.all" in source.authority(world_id, actor_id).capabilities
        )

    def job_payload(job: Any) -> dict[str, Any]:
        payload = job.model_dump(mode="json")
        if payload.get("error"):
            payload["error"] = "job execution failed"
        result = job.result or {}
        report = result.get("report") if isinstance(result, dict) else None
        requested = int(job.request.get("cohort_size", 0)) * len(job.request.get("seeds", ()))
        payload.update(
            {
                "kind": "SCENARIO" if job.job_type.startswith("scenario.") else job.job_type,
                "total": requested,
                "completed": int(report.get("completed", 0))
                if isinstance(report, dict)
                else int(job.checkpoint.get("completed_trials", 0)),
                "report": report,
            }
        )
        return payload

    def user_payload(user: Any) -> dict[str, Any]:
        payload = user.model_dump(mode="json")
        payload.update(
            {
                "is_admin": user.is_admin,
                "has_dm_role": user.has_dm_role,
                "has_player_role": user.has_player_role,
            }
        )
        return payload

    def current_user() -> AuthenticatedUser:
        user = getattr(g, "current_user", None)
        if user is None:
            raise AuthenticationError("authentication required")
        return user

    def current_actor_id() -> uuid.UUID:
        if getattr(g, "operator_compatibility", False):
            requested = request.headers.get("X-TTDM-Actor-ID")
            if requested:
                return uuid.UUID(requested)
        return current_user().actor_id

    def automation_boundary() -> bool:
        """True when the caller is the operator/automation token, not a browser session.

        Only automation may name an actor other than its own. A human session is always bound
        to the actor its account owns.
        """
        return bool(getattr(g, "operator_compatibility", False))

    def requested_actor_id(supplied: uuid.UUID | None) -> uuid.UUID:
        """Resolve the actor a request will act or read as.

        Automation may name any actor; a browser session may not, because the kernel resolves
        capability and entity control from the actor, so an unbound actor is an unbound
        authority.
        """
        if supplied is not None and automation_boundary():
            return supplied
        return current_actor_id()

    def sync_world_authority(account: UserAccount) -> None:
        """Mirror an account's product roles onto in-process world authority.

        World grants are the only path from a product role to a simulation capability, so this
        runs whenever an account's roles or the world set changes. Explicit entity control is
        granted separately, so it survives a revocation — but the revoked roles and capabilities
        never do.
        """
        if account.actor_id not in simulation.actors:
            simulation.actors[account.actor_id] = Actor(
                actor_id=account.actor_id,
                display_name=account.profile.display_name,
                kind=ActorKind.AGENT if account.agent_game_id else ActorKind.HUMAN,
            )
        for world_id in tuple(simulation.worlds):
            roles, capabilities = kernel_authority(
                is_admin=account.is_admin,
                world_roles=account.roles_for(world_id),
            )
            key = (world_id, account.actor_id)
            existing = simulation.world_authorities.get(key)
            if not capabilities:
                if existing is None:
                    continue
                if not existing.controlled_entity_ids:
                    del simulation.world_authorities[key]
                    continue
                # Keeping the entity-control metadata must not keep the authority that came
                # with it, or revoking every role would leave the account fully capable.
                roles, capabilities = frozenset(), frozenset()
            simulation.grant_authority(
                world_id,
                account.actor_id,
                roles=roles,
                capabilities=capabilities,
                controlled_entity_ids=(
                    existing.controlled_entity_ids if existing is not None else frozenset()
                ),
            )

    def sync_every_world_authority() -> None:
        for account in identity_repository.list_accounts():
            sync_world_authority(account)

    def require_world_access(
        world_id: uuid.UUID, source: SimulationApplication | None = None
    ) -> None:
        """Authorize a world-scoped read.

        Authority is never unioned across worlds: holding a role in one world grants nothing
        in another. Automation keeps its global reach.
        """
        if world_id not in (source or simulation).worlds:
            raise KeyError(world_id)
        if automation_boundary():
            return
        user = current_user()
        if user.is_admin or user.roles_for(world_id):
            return
        raise PermissionError("a Dungeon Master or Player role in this world is required")

    def readable_world_ids() -> frozenset[uuid.UUID] | None:
        """World ids the caller may read, or None when every world is readable."""
        if automation_boundary():
            return None
        user = current_user()
        if user.is_admin:
            return None
        return frozenset(world_id for world_id in simulation.worlds if user.roles_for(world_id))

    def world_readable(world_id: uuid.UUID) -> bool:
        readable = readable_world_ids()
        return readable is None or world_id in readable

    def session_cookie(response, token: str, *, expires_at: datetime):
        response.set_cookie(
            "ttdm_session",
            token,
            expires=expires_at,
            httponly=True,
            secure=request.is_secure,
            samesite="Lax",
            path="/",
        )
        return response

    def clear_session_cookie(response):
        response.delete_cookie("ttdm_session", path="/", samesite="Lax")
        return response

    def browser_write_boundary():
        if request.method not in {"GET", "HEAD", "OPTIONS"}:
            fetch_site = request.headers.get("Sec-Fetch-Site", "").casefold()
            if fetch_site == "cross-site":
                return jsonify({"error": "cross_site_request_rejected"}), 403
            origin = request.headers.get("Origin")
            if origin:
                try:
                    origin_parts = urlsplit(origin)
                    request_parts = urlsplit(request.host_url)
                    same_origin = (
                        origin_parts.scheme.casefold() == request_parts.scheme.casefold()
                        and origin_parts.hostname is not None
                        and request_parts.hostname is not None
                        and origin_parts.hostname.rstrip(".").casefold()
                        == request_parts.hostname.rstrip(".").casefold()
                        and (origin_parts.port or (443 if origin_parts.scheme == "https" else 80))
                        == (request_parts.port or (443 if request_parts.scheme == "https" else 80))
                    )
                except ValueError:
                    same_origin = False
                if not same_origin:
                    return jsonify({"error": "cross_site_request_rejected"}), 403
        return None

    @app.before_request
    def authentication_boundary():
        if not request.path.startswith("/api/v2"):
            return None
        public_paths = {
            "/api/v2/health/live",
            "/api/v2/health/ready",
        }
        if request.path in public_paths:
            return None
        if request.path == "/api/v2/auth/login":
            return browser_write_boundary()
        configured = os.environ.get("TTDM_OPERATOR_TOKEN", "")
        supplied = request.headers.get("X-TTDM-Operator-Token", "")
        if (
            configured
            and supplied
            and hmac.compare_digest(configured.encode("utf-8"), supplied.encode("utf-8"))
        ):
            g.current_user = identity.bootstrap_admin.model_copy(
                update={"password_change_required": False}
            )
            g.operator_compatibility = True
            return None
        if not database_dsn and not configured and request.cookies.get("ttdm_session") is None:
            g.current_user = identity.bootstrap_admin.model_copy(
                update={"password_change_required": False}
            )
            g.operator_compatibility = True
            try:
                peer_is_local = ipaddress.ip_address(request.remote_addr or "").is_loopback
            except ValueError:
                peer_is_local = False
            host_name = urlsplit(f"//{request.host}").hostname or ""
            if host_name.casefold() == "localhost":
                host_is_local = True
            else:
                try:
                    host_is_local = ipaddress.ip_address(host_name).is_loopback
                except ValueError:
                    host_is_local = False
            fetch_site = request.headers.get("Sec-Fetch-Site", "").casefold()
            origin = request.headers.get("Origin")
            origin_is_local = True
            if origin:
                try:
                    origin_parts = urlsplit(origin)
                    request_parts = urlsplit(request.host_url)
                    origin_is_local = (
                        origin_parts.scheme.casefold() == request_parts.scheme.casefold()
                        and origin_parts.hostname is not None
                        and request_parts.hostname is not None
                        and origin_parts.hostname.rstrip(".").casefold()
                        == request_parts.hostname.rstrip(".").casefold()
                        and (origin_parts.port or (443 if origin_parts.scheme == "https" else 80))
                        == (request_parts.port or (443 if request_parts.scheme == "https" else 80))
                    )
                except ValueError:
                    origin_is_local = False
            if not host_is_local:
                return jsonify({"error": "untrusted_loopback_host"}), 403
            if not peer_is_local or fetch_site == "cross-site" or not origin_is_local:
                return jsonify({"error": "cross_site_request_rejected"}), 403
        else:
            user = identity.authenticate(request.cookies.get("ttdm_session"))
            if user is None:
                return jsonify({"error": "authentication_required"}), 401
            g.current_user = user
            if user.password_change_required and request.path not in {
                "/api/v2/auth/session",
                "/api/v2/auth/change-password",
                "/api/v2/auth/logout",
            }:
                return jsonify({"error": "password_change_required"}), 403
        admin_workspaces = (
            "/api/v2/personas",
            "/api/v2/populations",
            "/api/v2/scenarios",
            "/api/v2/trials",
            "/api/v2/jobs",
            "/api/v2/reports",
            "/api/v2/calibration",
            "/api/v2/telemetry",
        )
        if request.path.startswith(admin_workspaces) and not current_user().is_admin:
            return jsonify(
                {"error": "permission_denied", "details": "administrator role required"}
            ), 403
        return browser_write_boundary()

    @app.errorhandler(ValidationError)
    def validation_error(exc: ValidationError):
        return jsonify(
            {
                "error": "invalid_request",
                "details": exc.errors(include_input=False, include_context=False),
            }
        ), 400

    @app.errorhandler(ValueError)
    def value_error(exc: ValueError):
        return jsonify({"error": "invalid_operation", "details": str(exc)}), 400

    @app.errorhandler(CharacterContextPending)
    def character_context_pending(exc: CharacterContextPending):
        return jsonify({"error": "character_context_pending", "details": str(exc)}), 409

    @app.errorhandler(CharacterBodyUnavailable)
    def character_body_unavailable(exc: CharacterBodyUnavailable):
        return jsonify({"error": "character_body_unavailable", "details": str(exc)}), 409

    @app.errorhandler(ControlConflict)
    def control_conflict(exc: ControlConflict):
        return jsonify({"error": "controller_changed", "details": str(exc)}), 409

    @app.errorhandler(KeyError)
    def missing_error(exc: KeyError):
        return jsonify({"error": "not_found", "details": str(exc)}), 404

    @app.errorhandler(KernelError)
    def kernel_error(exc: KernelError):
        return jsonify({"error": type(exc).__name__, "details": str(exc)}), 403

    @app.errorhandler(PermissionError)
    def permission_error(exc: PermissionError):
        return jsonify({"error": "permission_denied", "details": str(exc)}), 403

    @app.errorhandler(AuthenticationError)
    def authentication_error(exc: AuthenticationError):
        return jsonify({"error": "authentication_failed", "details": str(exc)}), 401

    @app.post("/api/v2/auth/login")
    def login():
        body = LoginRequest.model_validate(request.get_json(force=True))
        user, token = identity.login(
            body.username,
            body.password,
            user_agent=request.user_agent.string,
            remote_address=request.remote_addr,
        )
        sync_world_authority(user)
        response = make_response(jsonify({"user": user_payload(user)}))
        return session_cookie(response, token, expires_at=user.session_expires_at)

    @app.get("/api/v2/auth/session")
    def auth_session():
        return jsonify({"user": user_payload(current_user())})

    @app.post("/api/v2/auth/logout")
    def logout():
        identity.logout(request.cookies.get("ttdm_session"))
        return clear_session_cookie(make_response("", 204))

    @app.post("/api/v2/auth/change-password")
    def change_password():
        body = ChangePasswordRequest.model_validate(request.get_json(force=True))
        user, token = identity.change_password(
            current_user(),
            body.current_password,
            body.new_password,
            user_agent=request.user_agent.string,
            remote_address=request.remote_addr,
        )
        response = make_response(jsonify({"user": user_payload(user)}))
        return session_cookie(response, token, expires_at=user.session_expires_at)

    @app.get("/api/v2/profile")
    def profile_detail():
        return jsonify({"user": user_payload(current_user())})

    @app.put("/api/v2/profile")
    def profile_update():
        body = ProfileRequest.model_validate(request.get_json(force=True))
        account = identity.update_profile(current_user(), body.profile())
        return jsonify({"user": user_payload(account)})

    @app.get("/api/v2/admin/users")
    def admin_users():
        return jsonify(
            {"items": [user_payload(user) for user in identity.list_users(current_user())]}
        )

    @app.post("/api/v2/admin/users")
    def admin_user_create():
        body = AdminUserCreateRequest.model_validate(request.get_json(force=True))
        account = identity.create_user(
            current_user(),
            username=body.username,
            temporary_password=body.temporary_password,
            profile=body.profile.profile(),
        )
        return jsonify({"user": user_payload(account)}), 201

    @app.patch("/api/v2/admin/users/<uuid:user_id>")
    def admin_user_update(user_id: uuid.UUID):
        body = AdminUserUpdateRequest.model_validate(request.get_json(force=True))
        account = identity.update_user(
            current_user(),
            user_id,
            username=body.username,
            is_active=body.is_active,
            profile=body.profile.profile() if body.profile else None,
        )
        return jsonify({"user": user_payload(account)})

    @app.delete("/api/v2/admin/users/<uuid:user_id>")
    def admin_user_delete(user_id: uuid.UUID):
        identity.delete_user(current_user(), user_id)
        return "", 204

    @app.put("/api/v2/admin/users/<uuid:user_id>/password")
    def admin_user_password(user_id: uuid.UUID):
        body = PasswordResetRequest.model_validate(request.get_json(force=True))
        identity.reset_password(current_user(), user_id, body.temporary_password)
        return "", 204

    @app.put("/api/v2/admin/users/<uuid:user_id>/roles")
    def admin_user_global_roles(user_id: uuid.UUID):
        body = GlobalRolesRequest.model_validate(request.get_json(force=True))
        account = identity.set_global_roles(current_user(), user_id, frozenset(body.roles))
        sync_world_authority(account)
        return jsonify({"user": user_payload(account)})

    @app.put("/api/v2/admin/users/<uuid:user_id>/worlds/<uuid:world_id>/roles")
    def admin_user_world_roles(user_id: uuid.UUID, world_id: uuid.UUID):
        body = WorldRolesRequest.model_validate(request.get_json(force=True))
        account = identity.set_world_roles(
            current_user(),
            user_id,
            world_id,
            frozenset(body.roles),
        )
        sync_world_authority(account)
        return jsonify({"user": user_payload(account)})

    @app.get("/api/v2/admin/audit")
    def admin_audit():
        IdentityService.require_admin(current_user())
        return jsonify({"items": identity_repository.audit_entries(200)})

    @app.get("/api/v2/player/characters")
    def player_characters():
        return jsonify(
            {
                "items": [
                    row.model_dump(mode="json") for row in portal.list_characters(current_user())
                ]
            }
        )

    @app.get("/api/v2/player/characters/<uuid:character_id>/live-state")
    def player_character_live_state(character_id: uuid.UUID):
        character = portal.repository.get_character(character_id)
        if character is None:
            raise KeyError(character_id)
        account = current_user()
        if not account.is_admin and character.owner_user_id != account.user_id:
            raise PermissionError("only the character owner can inspect its live state")
        if character.entity_id is None:
            view = project_character_state(character, None)
        else:
            source = controller_snapshot()
            entity_id = character.entity_id
            world_id = character.world_id
            if world_id is None:
                raise CharacterBodyUnavailable("the bound canonical body is unavailable")
            world = source.worlds.get(world_id)
            if world is None:
                raise CharacterBodyUnavailable("the bound canonical body is unavailable")
            require_world_access(world.world_id, source)
            actor_id = current_actor_id()

            def read():
                entity = source.entities.get((world.canonical_branch_id, entity_id))
                if entity is None or entity.world_id != world.world_id:
                    raise CharacterBodyUnavailable("the bound canonical body is unavailable")
                require_scene_access(
                    source,
                    world_id=world.world_id,
                    branch_id=world.canonical_branch_id,
                    observer_entity_id=entity_id,
                    actor_id=actor_id,
                )
                return project_character_state(
                    character, source.states.get(world.canonical_branch_id)
                )

            view = source.read_reference(read)
        response = jsonify(view.model_dump(mode="json"))
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.after_request
    def private_character_state_cache(response):
        if request.endpoint == "player_character_live_state":
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.get("/api/v2/player/characters/<uuid:character_id>/history")
    def player_character_history(character_id: uuid.UUID):
        character = portal.repository.get_character(character_id)
        if character is None:
            raise KeyError(character_id)
        actor = current_user()
        if not actor.is_admin and character.owner_user_id != actor.user_id:
            raise PermissionError("only the character owner can read authored card history")
        return jsonify(
            {
                "items": [
                    row.model_dump(mode="json")
                    for row in portal.repository.character_revisions(
                        character_id, actor_id=current_actor_id()
                    )
                ]
            }
        )

    def bind_character_persona(
        character_id: uuid.UUID,
        world_id: uuid.UUID,
        branch_id: uuid.UUID,
        run_id: uuid.UUID,
        entity_id: uuid.UUID,
        *,
        revision_id: uuid.UUID | None = None,
        persona_version_id: uuid.UUID | None = None,
        replaces_binding_id: uuid.UUID | None = None,
        initial_only: bool = False,
        assigning_host: UserAccount | None = None,
    ):
        if assigning_host is None:
            require_world_access(world_id)
        else:
            IdentityService.require_world_role(assigning_host, world_id, "DM")
        actor_id = assigning_host.actor_id if assigning_host else current_actor_id()
        require_scene_access(
            simulation,
            world_id=world_id,
            branch_id=branch_id,
            observer_entity_id=entity_id,
            actor_id=actor_id,
        )
        authority = simulation.authority(world_id, actor_id)
        branch = simulation.states.get(branch_id)
        if not authority.has_capabilities(
            frozenset(
                {"action.commit" if branch.kind is BranchKind.CANONICAL else "action.propose"}
            )
        ):
            raise PermissionError("actor cannot configure this branch")
        if "mind.write.all" not in authority.capabilities and (
            entity_id not in authority.controlled_entity_ids
            or "entity.act" not in authority.capabilities
        ):
            raise PermissionError("actor cannot configure this character")
        character = portal.repository.get_character(character_id)
        if character is None:
            raise KeyError(character_id)
        if (character.world_id, character.entity_id) != (world_id, entity_id):
            raise ValueError("character is not associated with this world and body")
        if (
            character.owner_user_id != (assigning_host or current_user()).user_id
            and "mind.write.all" not in authority.capabilities
        ):
            raise PermissionError("only the owner or world DM can bind this character")
        run = simulation.runs.get(run_id)
        if run is None or (run.world_id, run.branch_id) != (world_id, branch_id):
            raise ValueError("binding run does not belong to this world and branch")
        if run.status not in {"ACTIVE", "RUNNING", "PAUSED", "QUEUED"}:
            raise ValueError("binding requires an unfinished run")
        scope = (world_id, branch_id, run_id, entity_id)
        existing = character_bindings.latest(scope, actor_id=actor_id)
        if initial_only and existing:
            if existing.character_id != character_id:
                raise ValueError("body already represents another character")
            return existing
        revisions = portal.repository.character_revisions(character_id, actor_id=actor_id)
        revision = (
            next((row for row in revisions if row.revision_id == revision_id), None)
            if revision_id
            else (revisions[-1] if revisions else None)
        )
        if revision is None:
            raise ValueError("authored card revision is unavailable")
        if persona_version_id is not None:
            version = persona_versions.get(persona_version_id)
            if version is None and persona_repository is not None:
                version = next(
                    (
                        row
                        for row in persona_repository.list_versions()
                        if row.version_id == persona_version_id
                    ),
                    None,
                )
            if version is None:
                raise ValueError("persona version is unavailable")
        else:
            seed = int(revision.card_version[:15], 16) ^ (character_id.int & ((1 << 60) - 1))
            blueprint = generator.generate(seed, purpose=PersonaPurpose.CHARACTER)
            version = PersonaVersioning.record(blueprint)
        if version.blueprint.purpose is not PersonaPurpose.CHARACTER:
            raise ValueError("a character binding requires a CHARACTER persona")
        compiled = compiler.compile(version.blueprint, persona_version=str(version.version_id))
        if persona_repository is not None:
            persona_repository.save_version(version)
            persona_repository.save_compiled(compiled)
        personas[version.blueprint.persona_id] = version.blueprint
        persona_versions[version.version_id] = version
        binding = new_binding(
            character_id=character_id,
            card_revision_id=revision.revision_id,
            scope=scope,
            persona_id=compiled.persona_id,
            persona_version_id=version.version_id,
            compiler_version=compiled.compiler_version,
            actor_id=actor_id,
            replaces_binding_id=replaces_binding_id,
        )
        saved = character_bindings.save(binding, actor_id=actor_id)
        bound_profiles[(compiled.persona_id, version.version_id, compiled.compiler_version)] = (
            compiled
        )
        minds.get(entity_id, branch_id=branch_id)
        if isinstance(portal.repository, InMemoryPortalRepository):
            portal.repository.protected_characters.add(character_id)
        return saved

    @app.route(
        "/api/v2/worlds/<uuid:world_id>/branches/<uuid:branch_id>/entities/<uuid:entity_id>/character-binding",
        methods=["GET", "POST"],
    )
    def character_binding(world_id: uuid.UUID, branch_id: uuid.UUID, entity_id: uuid.UUID):
        require_world_access(world_id)
        require_scene_access(
            simulation,
            world_id=world_id,
            branch_id=branch_id,
            observer_entity_id=entity_id,
            actor_id=current_actor_id(),
        )
        if request.method == "POST":
            body = CharacterBindingRequest.model_validate(request.get_json(force=True))
            return _json(
                bind_character_persona(
                    body.character_id,
                    world_id,
                    branch_id,
                    body.run_id,
                    entity_id,
                    revision_id=body.card_revision_id,
                    persona_version_id=body.persona_version_id,
                    replaces_binding_id=body.replaces_binding_id,
                )
            )
        read_authority = simulation.authority(world_id, current_actor_id())
        if (
            entity_id not in read_authority.controlled_entity_ids
            and "mind.read.all" not in read_authority.capabilities
        ):
            raise PermissionError("actor cannot read this character binding")
        run_id = uuid.UUID(request.args["run_id"])
        run = simulation.runs.get(run_id)
        if run is None or (run.world_id, run.branch_id) != (world_id, branch_id):
            raise ValueError("binding run does not belong to this world and branch")
        binding = character_bindings.latest(
            (world_id, branch_id, run_id, entity_id), actor_id=current_actor_id()
        )
        return jsonify({"binding": binding.model_dump(mode="json") if binding else None})

    @app.post("/api/v2/player/characters")
    def player_character_create():
        body = CharacterCreateRequest.model_validate(request.get_json(force=True))
        row = portal.create_character(current_user(), body.model_dump(exclude_none=True))
        return _json(row, 201)

    @app.patch("/api/v2/player/characters/<uuid:character_id>")
    def player_character_update(character_id: uuid.UUID):
        body = CharacterUpdateRequest.model_validate(request.get_json(force=True))
        return _json(
            portal.update_character(
                current_user(), character_id, body.model_dump(exclude_none=True)
            )
        )

    @app.delete("/api/v2/player/characters/<uuid:character_id>")
    def player_character_delete(character_id: uuid.UUID):
        portal.delete_character(current_user(), character_id)
        return "", 204

    @app.get("/api/v2/games")
    def games_list():
        games = portal.list_games(current_user(), view=request.args.get("view", "all"))
        return jsonify({"items": [row.model_dump(mode="json") for row in games]})

    @app.get("/api/v2/games/invitations")
    def pending_invitations():
        return jsonify({"items": portal.invitations(current_user())})

    @app.post("/api/v2/games/<uuid:game_id>/invitation")
    def respond_to_invitation(game_id: uuid.UUID):
        body = InvitationResponse.model_validate(request.get_json(force=True))

        def already_controls(world_id, entity_id, actor_id):
            if database_dsn:
                return (
                    execute_one(
                        "SELECT 1 FROM sim.entities e JOIN sim.campaign_continuations head "
                        "ON (head.world_id,head.branch_id)=(e.world_id,e.branch_id) "
                        "WHERE e.world_id=%s AND e.id=%s AND e.controller_actor_id=%s",
                        (str(world_id), str(entity_id), str(actor_id)),
                        actor_id=actor_id,
                        dsn=database_dsn,
                    )
                    is not None
                )
            branch = simulation.worlds[world_id].canonical_branch_id
            entity = simulation.entities.get((branch, entity_id))
            return entity is not None and entity.controller_actor_id == actor_id

        return _json(
            portal.answer_invitation(
                current_user(), game_id, already_controls=already_controls, **body.model_dump()
            )
        )

    @app.get("/api/v2/dm/worlds/<uuid:world_id>/eligible-users")
    def dm_eligible_users(world_id: uuid.UUID):
        actor = current_user()
        IdentityService.require_world_role(actor, world_id, "DM")
        rows = [
            {
                "user_id": str(account.user_id),
                "profile": {"display_name": account.profile.display_name},
                "world_roles": [
                    {
                        "world_id": str(world_id),
                        "roles": sorted(account.roles_for(world_id) & {"DM", "PLAYER"}),
                    }
                ],
            }
            for account in identity_repository.list_accounts()
            if account.is_active and account.roles_for(world_id).intersection({"DM", "PLAYER"})
        ]
        return jsonify({"items": rows})

    @app.get("/api/v2/dm/games/<uuid:game_id>/users/<uuid:user_id>/characters")
    def dm_assignable_characters(game_id: uuid.UUID, user_id: uuid.UUID):
        rows = portal.assignable_characters(current_user(), game_id, user_id)
        return jsonify(
            {
                "items": [
                    {
                        "character_id": str(row.character_id),
                        "name": row.name,
                        "class_name": row.class_name,
                        "level": row.level,
                        "status": row.status,
                    }
                    for row in rows
                ]
            }
        )

    @app.post("/api/v2/dm/games")
    def dm_game_create():
        body = GameCreateRequest.model_validate(request.get_json(force=True))
        return _json(portal.create_game(current_user(), body.model_dump(exclude_none=True)), 201)

    @app.patch("/api/v2/dm/games/<uuid:game_id>")
    def dm_game_update(game_id: uuid.UUID):
        body = GameUpdateRequest.model_validate(request.get_json(force=True))
        return _json(
            portal.update_game(current_user(), game_id, body.model_dump(exclude_none=True))
        )

    @app.delete("/api/v2/dm/games/<uuid:game_id>")
    def dm_game_delete(game_id: uuid.UUID):
        portal.delete_game(current_user(), game_id)
        return "", 204

    @app.put("/api/v2/dm/games/<uuid:game_id>/members")
    def dm_game_member(game_id: uuid.UUID):
        body = GameMemberRequest.model_validate(request.get_json(force=True))
        return simulation.read_reference(lambda: update_game_member(game_id, current_user(), body))

    def update_game_member(
        game_id: uuid.UUID,
        account_actor: UserAccount,
        body: GameMemberRequest,
        *,
        agent_scope: ControlScope | None = None,
    ):
        if durable_control is not None:
            durable_control.hydrate(simulation)
        game, member, character = portal.prepare_member(
            account_actor,
            game_id,
            body.model_dump(mode="json"),
            agent_setup=agent_scope is not None,
        )
        entity_id = None
        starting_resources = (
            StartingResources.model_validate(character.sheet) if character else StartingResources()
        )
        if character is not None and member.accepted:
            world = simulation.worlds.get(game.world_id)
            if world is None:
                raise ValueError("world is unavailable; reload before assigning a character")
            binding_run = next(
                (
                    run
                    for run in simulation.runs.values()
                    if run.world_id == game.world_id
                    and run.branch_id == world.canonical_branch_id
                    and run.kind is RunKind.LIVE
                    and (agent_scope is None or run.run_id == agent_scope.run_id)
                    and run.status in {"ACTIVE", "RUNNING", "PAUSED", "QUEUED"}
                ),
                None,
            )
            if binding_run is None:
                raise ValueError("start an unfinished live run before assigning a character")
            if not portal.repository.character_revisions(
                character.character_id, actor_id=account_actor.actor_id
            ):
                raise ValueError("authored card revision is unavailable")
            member_account = identity_repository.get_account(body.user_id)
            if member_account is None:
                raise KeyError(body.user_id)
            sync_world_authority(member_account)
            entity_id = character.entity_id or uuid.uuid5(
                uuid.NAMESPACE_URL,
                f"tabletop-dm:character-entity:{game.world_id}:{character.character_id}",
            )
            if (world.canonical_branch_id, entity_id) not in simulation.entities:
                simulation.submit(
                    CommandProposal(
                        command_type="tabletop.entity.spawn",
                        world_id=game.world_id,
                        branch_id=world.canonical_branch_id,
                        run_id=binding_run.run_id,
                        actor_id=account_actor.actor_id,
                        parameters={
                            "entity_id": entity_id,
                            "name": character.name,
                            "entity_type": "PLAYER_CHARACTER",
                            "public_state": {
                                "x": 0,
                                "y": 0,
                                "zone_id": "world",
                                "hp": character.current_hit_points,
                                "max_hp": character.maximum_hit_points,
                                "armor": character.armor_class,
                                "mana": starting_resources.mana,
                                "max_mana": starting_resources.mana,
                                "known_spells": list(starting_resources.known_spells),
                                "speed": character.speed,
                                "ability_scores": character.ability_scores,
                                "proficiency_bonus": 2 + (character.level - 1) // 4,
                                "trained_weapons": ["UNARMED", "SHORTSWORD", "SPEAR"],
                            },
                            "controller_actor_id": None,
                        },
                        idempotency_key=f"character-bind:{character.character_id}",
                    )
                )
            portal.bind_character_entity(
                account_actor,
                character.character_id,
                world_id=game.world_id,
                entity_id=entity_id,
            )
            bind_character_persona(
                character.character_id,
                game.world_id,
                world.canonical_branch_id,
                binding_run.run_id,
                entity_id,
                initial_only=True,
                assigning_host=account_actor if agent_scope else None,
            )
        finalize_member(
            simulation,
            portal,
            account_actor,
            game_id,
            body.user_id,
            member,
            expected_member=game.member(body.user_id),
            target_entity_id=entity_id,
            dsn=database_dsn,
        )
        return _json(portal.repository.get_game(game_id) or game)

    def assign_agent(game_id, host, user_id, character_id, scope):
        update_game_member(
            game_id,
            host,
            GameMemberRequest(user_id=user_id, character_id=character_id),
            agent_scope=scope,
        )

    agents = AgentPlayers(
        portal,
        simulation,
        controllers,
        assign_agent,
        lambda: durable_control.hydrate(simulation) if durable_control else None,
        author_provider=providers.author,
    )
    providers.register(app, current_user, automation_boundary)
    agents.register(app, current_user, automation_boundary)
    app.extensions["character_runner"] = CharacterRunner(
        controllers, live_decisions, controller_snapshot, agents.may_play
    )
    agent_origin = register_agent_play(
        app,
        portal,
        controllers,
        live_decisions,
        current_user,
        automation_boundary,
        agents,
        peer_snapshot=peer_snapshot,
    )
    register_lantern(app, database_dsn, agent_origin, providers, current_user, automation_boundary)

    @app.delete("/api/v2/dm/games/<uuid:game_id>/members/<uuid:user_id>")
    def dm_game_member_delete(game_id: uuid.UUID, user_id: uuid.UUID):
        def remove():
            if durable_control is not None:
                durable_control.hydrate(simulation)
            finalize_member(
                simulation, portal, current_user(), game_id, user_id, None, dsn=database_dsn
            )

        simulation.read_reference(remove)
        return "", 204

    @app.get("/api/v2/games/<uuid:game_id>/sessions")
    def game_sessions(game_id: uuid.UUID):
        return jsonify(
            {
                "items": [
                    row.model_dump(mode="json")
                    for row in portal.list_sessions(
                        current_user(), game_id, player_view=request.args.get("view") == "player"
                    )
                ]
            }
        )

    @app.post("/api/v2/dm/games/<uuid:game_id>/sessions")
    def dm_game_session_create(game_id: uuid.UUID):
        body = GameSessionRequest.model_validate(request.get_json(force=True))
        return _json(
            portal.save_session(current_user(), game_id, body.model_dump(exclude_unset=True)), 201
        )

    @app.patch("/api/v2/dm/games/<uuid:game_id>/sessions/<uuid:session_id>")
    def dm_game_session_update(game_id: uuid.UUID, session_id: uuid.UUID):
        body = GameSessionRequest.model_validate(request.get_json(force=True))
        return _json(
            portal.save_session(
                current_user(), game_id, body.model_dump(exclude_unset=True), session_id
            )
        )

    @app.post("/api/v2/dm/games/<uuid:game_id>/sessions/<uuid:session_id>/finish")
    def finish_hosted_session(game_id: uuid.UUID, session_id: uuid.UUID):
        notes = SessionFinishRequest.model_validate(request.get_json(force=True))
        return _json(
            portal.finish_session(
                current_user(), game_id, session_id, notes.model_dump(exclude_unset=True)
            )
        )

    @app.post("/api/v2/dm/games/<uuid:game_id>/sessions/<uuid:session_id>/continue")
    def continue_hosted_session(game_id: uuid.UUID, session_id: uuid.UUID):
        return _json(portal.continue_session(current_user(), game_id, session_id))

    @app.get("/healthz")
    @app.get("/api/v2/health/live")
    def live():
        return jsonify({"status": "live", "live": True})

    @app.get("/readyz")
    @app.get("/api/v2/health/ready")
    def ready():
        checks: dict[str, Any] = {}
        if database_dsn:
            try:
                row = execute_one(
                    """
                    SELECT version FROM infra_meta.schema_migrations
                    ORDER BY version DESC LIMIT 1
                    """,
                    dsn=database_dsn,
                )
                version = row["version"] if row else None
                checks["postgres"] = {
                    "ok": version == expected_migration,
                    "migration": version,
                }
            except Exception as exc:
                checks["postgres"] = {"ok": False, "error": type(exc).__name__}
        else:
            checks["postgres"] = {"ok": True, "mode": "local_reference"}

        redis_url = os.environ.get("REDIS_URL")
        if redis_url:
            try:
                from redis import Redis

                checks["redis"] = {"ok": bool(Redis.from_url(redis_url).ping())}
            except Exception as exc:
                checks["redis"] = {"ok": False, "error": type(exc).__name__}
        else:
            checks["redis"] = {"ok": True, "mode": "not_configured"}

        qdrant_url = os.environ.get("QDRANT_URL")
        if qdrant_url:
            try:
                with urlopen(qdrant_url.rstrip("/") + "/readyz", timeout=2) as response:
                    checks["qdrant"] = {"ok": response.status == 200}
            except OSError as exc:
                checks["qdrant"] = {"ok": False, "error": type(exc).__name__}
        else:
            checks["qdrant"] = {"ok": True, "mode": "not_configured"}
        is_ready = all(bool(value.get("ok")) for value in checks.values())
        return jsonify(
            {
                "status": "ready" if is_ready else "not_ready",
                "ready": is_ready,
                "storage_mode": "postgres" if database_dsn else "local_reference",
                "checks": checks,
                "worlds": len(simulation.worlds),
                "command_contracts": len(simulation.bus.contracts()),
            }
        ), (200 if is_ready else 503)

    @app.get("/api/v2/meta")
    def meta():
        return jsonify(
            {
                "contract_version": "2.0.0",
                "kernel": "tabletop-simulation-kernel",
                "persona_schema_version": registry.VERSION,
                "persona_dimensions": len(registry.dimensions),
                "telemetry_enabled": telemetry_settings.get().human_telemetry_enabled,
                "migrations_from_v1_supported": False,
                "modes": ["LIVE", "POPULATION", "EVALUATION"],
                "invariants": [
                    "models_never_own_world_truth",
                    "persona_is_runtime_independent",
                    "trial_branches_cannot_mutate_canonical_state",
                    "synthetic_results_are_hypotheses",
                ],
            }
        )

    @app.get("/api/v2/bootstrap")
    def bootstrap():
        world = simulation.worlds[demo["world_id"]]
        run = simulation.runs[demo["run_id"]]
        return jsonify(
            {
                "ids": {key: str(value) for key, value in demo.items()},
                "world": world.model_dump(mode="json"),
                "run": run.model_dump(mode="json"),
                "command_contracts": simulation.bus.contracts(),
            }
        )

    @app.route("/api/v2/worlds", methods=["GET", "POST"])
    def worlds():
        if request.method == "GET":
            return jsonify(
                [
                    world_payload(world)
                    for world in sorted(simulation.worlds.values(), key=lambda item: item.name)
                    if world_readable(world.world_id)
                ]
            )
        IdentityService.require_admin(current_user())
        body = WorldCreateRequest.model_validate(request.get_json(silent=True) or {})
        creator_id = current_actor_id()
        creator = simulation.authority(demo["world_id"], creator_id)
        world = simulation.create_world(body.name, body.slug)
        simulation.grant_authority(
            world.world_id,
            creator_id,
            roles=creator.roles,
            capabilities=creator.capabilities,
            controlled_entity_ids=set(),
        )
        # Every administrator administers every world, so the new world needs their authority
        # before the next request, not after the next restart.
        sync_every_world_authority()
        if durable_control:
            durable_control.sync(simulation)
            identity.sync_admin_world(world.world_id)
        return jsonify(world_payload(world)), 201

    @app.get("/api/v2/worlds/<uuid:world_id>")
    def world_detail(world_id: uuid.UUID):
        require_world_access(world_id)
        world = simulation.worlds[world_id]
        state = simulation.states.get(world.canonical_branch_id)
        authority = simulation.authority(world_id, current_actor_id())
        payload = {
            **world.model_dump(mode="json"),
            "state_hash": state.state_hash,
            "projection_version": state.version,
        }
        if "world.read.all" in authority.capabilities:
            payload["projections"] = state.projections
        return jsonify(payload)

    @app.route("/api/v2/actors", methods=["GET", "POST"])
    def actors():
        # Actors carry world capabilities, so both listing them and minting them are
        # administrator operations: a mintable capability set is a mintable authority.
        IdentityService.require_admin(current_user())
        if request.method == "GET":
            return jsonify([item.model_dump(mode="json") for item in simulation.actors.values()])
        body = ActorCreateRequest.model_validate(request.get_json(silent=True) or {})
        actor = simulation.create_actor(
            body.display_name,
            body.kind,
            body.roles,
            body.capabilities,
            set(),
            world_id=body.world_id or demo["world_id"],
        )
        if durable_control:
            durable_control.sync(simulation)
        return _json(actor, 201)

    @app.get("/api/v2/worlds/<uuid:world_id>/actors")
    def world_actors(world_id: uuid.UUID):
        require_world_access(world_id)
        return jsonify(
            [item.model_dump(mode="json") for item in simulation.authorities_for_world(world_id)]
        )

    @app.route("/api/v2/worlds/<uuid:world_id>/entities", methods=["GET", "POST"])
    def entities(world_id: uuid.UUID):
        require_world_access(world_id)
        world = simulation.worlds[world_id]
        if request.method == "GET":
            reading_actor = simulation.authority(world_id, current_actor_id())
            projected = simulation.states.get(world.canonical_branch_id).projections.get(
                "tabletop.entities", {}
            )
            values = []
            for (branch_id, entity_id), entity in simulation.entities.items():
                if branch_id != world.canonical_branch_id:
                    continue
                if (
                    "world.read.all" not in reading_actor.capabilities
                    and entity_id not in reading_actor.controlled_entity_ids
                ):
                    continue
                payload = entity.model_dump(mode="json", exclude={"secret_state"})
                current = dict(projected.get(str(entity_id), {}))
                current.pop("name", None)
                current.pop("entity_type", None)
                payload["public_state"] = current
                if "x" in current and "y" in current:
                    payload["location"] = f"({current['x']}, {current['y']})"
                payload["health"] = current.get("hp")
                payload["max_health"] = current.get("max_hp")
                payload["status"] = "DEFEATED" if current.get("defeated") else "ACTIVE"
                values.append(payload)
            return jsonify(values)
        body = EntityCreateRequest.model_validate(request.get_json(silent=True) or {})
        if (
            body.controller_actor_id is not None
            and (world_id, body.controller_actor_id) not in simulation.world_authorities
        ):
            raise ValueError("controller actor has no authority in this world")
        entity_id = uuid.uuid4()
        actor_id = current_actor_id()
        live_run = next(
            item
            for item in simulation.runs.values()
            if item.world_id == world_id
            and item.branch_id == world.canonical_branch_id
            and item.kind is RunKind.LIVE
        )
        receipt = simulation.submit(
            CommandProposal(
                command_type="tabletop.entity.spawn",
                world_id=world_id,
                branch_id=world.canonical_branch_id,
                run_id=live_run.run_id,
                actor_id=actor_id,
                parameters={
                    "entity_id": entity_id,
                    "name": body.name,
                    "entity_type": body.entity_type,
                    "public_state": body.public_state,
                    "secret_state": body.secret_state,
                    "controller_actor_id": body.controller_actor_id,
                },
                idempotency_key=f"entity-spawn:{entity_id}",
                input_origin="OPERATOR",
            )
        )
        entity = simulation.entities[(world.canonical_branch_id, entity_id)]
        payload = entity.model_dump(mode="json", exclude={"secret_state"})
        payload["creation_event_id"] = str(receipt.event.event_id)
        payload["state_hash"] = receipt.state_hash
        return jsonify(payload), 201

    @app.get("/api/v2/worlds/<uuid:world_id>/viewpoints")
    def world_viewpoints(world_id: uuid.UUID):
        source = controller_snapshot()
        require_world_access(world_id, source)
        world = source.worlds[world_id]
        actor = source.authority(world_id, current_actor_id())
        live_run = max(
            (
                run
                for run in source.runs.values()
                if run.world_id == world_id
                and run.branch_id == world.canonical_branch_id
                and run.kind is RunKind.LIVE
                and run.status in {"ACTIVE", "RUNNING", "PAUSED", "QUEUED"}
            ),
            key=lambda run: (run.started_at, run.run_id),
            default=None,
        )
        candidates = tuple(
            entity
            for (branch_id, _), entity in source.entities.items()
            if branch_id == world.canonical_branch_id
            and (
                "world.read.all" in actor.capabilities
                or entity.entity_id in actor.controlled_entity_ids
            )
        )
        response = jsonify(
            {
                "timeline": {
                    "branch_id": str(world.canonical_branch_id),
                    "continuation_epoch": world.continuation_epoch,
                    "run": {"run_id": str(live_run.run_id), "status": live_run.status}
                    if live_run is not None
                    else None,
                },
                "items": [
                    {
                        "entity_id": str(entity.entity_id),
                        "name": entity.name,
                        "entity_type": entity.entity_type,
                        "controller_actor_id": (
                            str(entity.controller_actor_id)
                            if entity.controller_actor_id is not None
                            else None
                        ),
                        "can_act": entity.entity_id in actor.controlled_entity_ids,
                    }
                    for entity in sorted(
                        candidates,
                        key=lambda item: (
                            item.entity_id not in actor.controlled_entity_ids,
                            item.name,
                            str(item.entity_id),
                        ),
                    )
                ],
            }
        )
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.after_request
    def private_narration_cache(response):
        if request.endpoint in {"create_narration", "get_narration"}:
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.post("/api/v2/worlds/<uuid:world_id>/branches/<uuid:branch_id>/narration")
    def create_narration(world_id: uuid.UUID, branch_id: uuid.UUID):
        source = controller_snapshot()
        require_world_access(world_id, source)
        actor_id = current_actor_id()
        if not timeline_visible(source, world_id, branch_id, actor_id):
            raise PermissionError("this continuation is archived")
        options = NarrationRequest.model_validate(request.get_json())

        def read() -> tuple[NarrationEntry, ...]:
            observer_id = options.observer_entity_id
            observations: tuple[Observation, ...] = ()
            if observer_id is not None:
                require_narration_access(
                    source,
                    world_id=world_id,
                    branch_id=branch_id,
                    run_id=options.run_id,
                    actor_id=actor_id,
                    audience=options.audience,
                    observer_entity_id=observer_id,
                )
                scope = ControlScope(
                    world_id=world_id,
                    branch_id=branch_id,
                    run_id=options.run_id,
                    entity_id=observer_id,
                )
                observed = controller_minds(scope, actor_id).inspect(
                    observer_id, branch_id=branch_id
                )
                observations = tuple(
                    Observation.model_validate(row) for row in observed["observations"]
                )
            return build_narration(
                source,
                world_id=world_id,
                branch_id=branch_id,
                actor_id=actor_id,
                request=options,
                observations=observations,
            )

        entries = narrations.retain(source.read_reference(read), actor_id=actor_id)
        next_event = entries[-1].source_event_id if entries else options.after_event_id
        return jsonify(
            {
                "entries": [entry.model_dump(mode="json") for entry in entries],
                "next_after_event_id": str(next_event) if next_event else None,
            }
        )

    @app.get(
        "/api/v2/worlds/<uuid:world_id>/branches/<uuid:branch_id>/narration/<uuid:narration_id>"
    )
    def get_narration(world_id: uuid.UUID, branch_id: uuid.UUID, narration_id: uuid.UUID):
        source = controller_snapshot()
        require_world_access(world_id, source)
        actor_id = current_actor_id()
        if not timeline_visible(source, world_id, branch_id, actor_id):
            raise PermissionError("this continuation is archived")
        entry = narrations.get(world_id, branch_id, narration_id, actor_id=actor_id)
        if entry is None:
            raise KeyError(narration_id)
        require_narration_access(
            source,
            world_id=world_id,
            branch_id=branch_id,
            run_id=entry.run_id,
            actor_id=actor_id,
            audience=entry.audience,
            observer_entity_id=entry.observer_entity_id,
        )
        return jsonify(entry.model_dump(mode="json"))

    def read_scene(
        world_id: uuid.UUID,
        branch_id: uuid.UUID,
        observer_entity_id: uuid.UUID,
        source: SimulationApplication | None = None,
    ) -> tuple[PerceivedScene, MindStore]:
        source = source or simulation
        require_world_access(world_id, source)
        actor_id = current_actor_id()
        if source.states.get(branch_id).world_id == world_id and not timeline_visible(
            source, world_id, branch_id, actor_id
        ):
            raise PermissionError("this continuation is archived")
        require_scene_access(
            source,
            world_id=world_id,
            branch_id=branch_id,
            observer_entity_id=observer_entity_id,
            actor_id=actor_id,
        )
        observed_minds = minds
        if mind_repository is not None:
            state, observations, relationships = mind_repository.load_projection(
                world_id=world_id,
                branch_id=branch_id,
                entity_id=observer_entity_id,
                actor_id=actor_id,
            )
            # Read a request-local snapshot. Never replace the shared projector's cache
            # with a reader's RLS-scoped state while another request may be projecting.
            observed_minds = MindStore()
            observed_minds.restore(
                state, branch_id=branch_id, observations=observations, relationships=relationships
            )
        return (
            build_perceived_scene(
                source,
                observed_minds,
                world_id=world_id,
                branch_id=branch_id,
                observer_entity_id=observer_entity_id,
                actor_id=actor_id,
            ),
            observed_minds,
        )

    @app.get(
        "/api/v2/worlds/<uuid:world_id>/branches/<uuid:branch_id>"
        "/entities/<uuid:observer_entity_id>/scene"
    )
    def perceived_scene(world_id: uuid.UUID, branch_id: uuid.UUID, observer_entity_id: uuid.UUID):
        source = controller_snapshot()
        scene, observed_minds = read_scene(world_id, branch_id, observer_entity_id, source)
        payload = scene.model_dump(mode="json")
        requested_run = request.args.get("run_id")
        if (
            requested_run
            and observer_entity_id
            in source.authority(world_id, current_actor_id()).controlled_entity_ids
        ):
            run_id = uuid.UUID(requested_run)
            run = source.runs.get(run_id)
            if not run or (run.world_id, run.branch_id) != (world_id, branch_id):
                raise ValueError("Invalid scene run.")
            check = latest_check(source.states.get(branch_id), run_id, observer_entity_id)
            payload["dm_authorized"] = grant_status(
                world_id, source.world_authorities.get((world_id, principal_id(world_id)))
            ).enabled
            if check is not None:
                payload["last_check"] = check.personal()
        story_offers = visible_story_offers(source.states.get(branch_id), observer_entity_id)
        if story_offers:
            payload["story_opportunities"] = [
                offer.model_dump(mode="json") for offer in story_offers
            ]
        try:
            require_projected_experience(
                world_id=world_id,
                branch_id=branch_id,
                entity_id=observer_entity_id,
                actor_id=current_actor_id(),
                grants=source.perceptions.values(),
                event_reader=source.events.get,
                observation_exists=lambda observation: observed_minds.has_observation(
                    observation, branch_id=branch_id
                ),
                recorded_observations=(
                    Observation.model_validate(row)
                    for row in observed_minds.inspect(observer_entity_id, branch_id=branch_id)[
                        "observations"
                    ]
                ),
                stored_confidence_precision=source.durable_repository is not None,
            )
            payload["experience_ready"] = True
        except CharacterContextPending:
            payload["experience_ready"] = False
        payload["map_presentations"] = [
            row.model_dump(mode="json") for row in visible_maps(source.states.get(branch_id), scene)
        ]
        after_event = request.args.get("after_event_id")
        if after_event is not None:
            payload["refresh"] = scene_refresh_status(
                source,
                observed_minds,
                world_id=world_id,
                branch_id=branch_id,
                observer_entity_id=observer_entity_id,
                actor_id=current_actor_id(),
                after_event_id=uuid.UUID(after_event),
            ).model_dump(mode="json")
        response = jsonify(payload)
        response.headers["Cache-Control"] = "no-store"
        return response

    def resolve_frame(source, scene, observed_minds, run_id):
        return resolve_character_context(
            simulation=source,
            scene=scene,
            minds=observed_minds,
            actor_id=current_actor_id(),
            run_id=run_id,
            bindings=character_bindings,
            cards=portal.repository,
            profile_reader=pinned_character_profile,
        )

    @app.post(
        "/api/v2/worlds/<uuid:world_id>/branches/<uuid:branch_id>"
        "/entities/<uuid:observer_entity_id>/character-proposals"
    )
    def character_proposal(
        world_id: uuid.UUID, branch_id: uuid.UUID, observer_entity_id: uuid.UUID
    ):
        body = CharacterProposalRequest.model_validate(request.get_json(silent=True) or {})
        return character_proposal_response(world_id, branch_id, observer_entity_id, body)

    def character_proposal_response(
        world_id: uuid.UUID,
        branch_id: uuid.UUID,
        observer_entity_id: uuid.UUID,
        body: CharacterProposalRequest,
    ):
        actor_id = current_actor_id()
        scope = ControlScope(
            world_id=world_id, branch_id=branch_id, run_id=body.run_id, entity_id=observer_entity_id
        )
        require_world_access(world_id)
        receipt = live_decisions.decide(scope, actor_id, body.idempotency_key)
        minds.record_decision(receipt.outcome)
        response = jsonify(receipt.model_dump(mode="json"))
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.get(
        "/api/v2/worlds/<uuid:world_id>/branches/<uuid:branch_id>/entities/<uuid:entity_id>/behavior-profile"
    )
    def character_behavior(world_id: uuid.UUID, branch_id: uuid.UUID, entity_id: uuid.UUID):
        require_world_access(world_id)
        source = controller_snapshot()
        actor_id = current_actor_id()
        scope = ControlScope(
            world_id=world_id,
            branch_id=branch_id,
            entity_id=entity_id,
            run_id=uuid.UUID(request.args["run_id"]),
        )
        authority = source.authority(world_id, actor_id)
        if (
            entity_id not in authority.controlled_entity_ids
            and "mind.read.all" not in authority.capabilities
        ):
            raise PermissionError("actor cannot read this character behavior")
        scene, observed = read_scene(world_id, branch_id, entity_id, source)
        resolved = resolve_frame(source, scene, observed, scope.run_id)
        if resolved.binding is None or resolved.profile is None:
            raise ValueError("a pinned character binding is required")
        result = read_behavior(
            source, scope, actor_id, resolved.context, resolved.binding, resolved.profile
        )
        response = jsonify(result.model_dump(mode="json"))
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.get(
        "/api/v2/worlds/<uuid:world_id>/branches/<uuid:branch_id>/entities/<uuid:entity_id>/choice-profile"
    )
    def character_choice_profile(world_id: uuid.UUID, branch_id: uuid.UUID, entity_id: uuid.UUID):
        require_world_access(world_id)
        source = controller_snapshot()
        actor_id = current_actor_id()
        scope = ControlScope(
            world_id=world_id,
            branch_id=branch_id,
            entity_id=entity_id,
            run_id=uuid.UUID(request.args["run_id"]),
        )
        authority = source.authority(world_id, actor_id)
        if (
            entity_id not in authority.controlled_entity_ids
            and "mind.read.all" not in authority.capabilities
        ):
            raise PermissionError("actor cannot read this character choice profile")
        scene, observed = read_scene(world_id, branch_id, entity_id, source)
        resolved = resolve_frame(source, scene, observed, scope.run_id)
        if resolved.binding is None or resolved.profile is None:
            raise ValueError("a pinned character binding is required")
        result = read_choices(
            source, scope, actor_id, resolved.context, resolved.binding, resolved.profile
        )
        response = jsonify(result.model_dump(mode="json"))
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.route(
        "/api/v2/worlds/<uuid:world_id>/branches/<uuid:branch_id>"
        "/entities/<uuid:entity_id>/control",
        methods=["GET", "POST"],
    )
    def character_control(world_id: uuid.UUID, branch_id: uuid.UUID, entity_id: uuid.UUID):
        require_world_access(world_id)
        actor_id = current_actor_id()
        if request.method == "GET":
            scope = ControlScope(
                world_id=world_id,
                branch_id=branch_id,
                entity_id=entity_id,
                run_id=uuid.UUID(request.args["run_id"]),
            )
            state = controllers.get(scope, actor_id)
            response = jsonify(
                {
                    "control": control_view(state) if state else None,
                    **(
                        {"a2a_origin": agent_origin}
                        if agent_origin and not automation_boundary()
                        else {}
                    ),
                    "disconnect_policy": "AUTOPLAY_ON_DISCONNECT"
                    if state and state.disconnect_after_seconds is not None
                    else "EXPLICIT_HANDOFF",
                }
            )
        else:
            body = HandoffRequest.model_validate(request.get_json(silent=True) or {})
            if "a2a_key_hash" in body.model_fields_set:
                raise PermissionError("use the agent connection route")
            if automation_boundary() and "disconnect_after_seconds" in body.model_fields_set:
                raise PermissionError("disconnect policy requires the player's session")
            scope = ControlScope(
                world_id=world_id, branch_id=branch_id, entity_id=entity_id, run_id=body.run_id
            )
            receipt = controllers.handoff(scope, actor_id, body)
            response = jsonify(
                {
                    **receipt.model_dump(mode="json", exclude={"recap_revision", "state"}),
                    "state": control_view(receipt.state),
                }
            )
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.post(
        "/api/v2/worlds/<uuid:world_id>/branches/<uuid:branch_id>"
        "/entities/<uuid:entity_id>/control/presence"
    )
    def character_presence(world_id: uuid.UUID, branch_id: uuid.UUID, entity_id: uuid.UUID):
        require_world_access(world_id)
        if automation_boundary():
            raise PermissionError("controller presence requires the player's session")
        body = PresenceRequest.model_validate(request.get_json(silent=True) or {})
        scope = ControlScope(
            world_id=world_id, branch_id=branch_id, entity_id=entity_id, run_id=body.run_id
        )
        state = controllers.presence(scope, current_actor_id(), body.expected_epoch)
        response = jsonify({"state": state.model_dump(mode="json")})
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.get(
        "/api/v2/worlds/<uuid:world_id>/branches/<uuid:branch_id>"
        "/entities/<uuid:entity_id>/control/recap"
    )
    def character_recap(world_id: uuid.UUID, branch_id: uuid.UUID, entity_id: uuid.UUID):
        require_world_access(world_id)
        actor_id = current_actor_id()
        scope = ControlScope(
            world_id=world_id,
            branch_id=branch_id,
            entity_id=entity_id,
            run_id=uuid.UUID(request.args["run_id"]),
        )
        window = controllers.recap_window(scope, actor_id)
        entries: tuple[NarrationEntry, ...] = ()
        if window is not None:
            source = controller_snapshot()

            def read() -> tuple[NarrationEntry, ...]:
                commands = {
                    (record.proposal.actor_id, record.proposal.idempotency_key)
                    for record in source.command_history.get(branch_id, ())
                    if record.proposal.run_id == scope.run_id
                    and record.committed_revision is not None
                    and window.after_revision < record.committed_revision <= window.through_revision
                }
                event_ids = {
                    event.event_id
                    for event in source.events.values()
                    if (event.world_id, event.branch_id, event.run_id)
                    == (world_id, branch_id, scope.run_id)
                    and (event.actor_id, event.idempotency_key) in commands
                }
                mind = controller_minds(scope, actor_id)
                observations = tuple(
                    row
                    for item in mind.inspect(entity_id, branch_id=branch_id)["observations"]
                    if (row := Observation.model_validate(item)).source_event_id in event_ids
                )
                require_projected_experience(
                    world_id=world_id,
                    branch_id=branch_id,
                    entity_id=entity_id,
                    actor_id=actor_id,
                    grants=(
                        grant
                        for event_id in event_ids
                        if (grant := source.perceptions.get((event_id, entity_id))) is not None
                    ),
                    event_reader=source.events.get,
                    observation_exists=lambda observation: mind.has_observation(
                        observation, branch_id=branch_id
                    ),
                    recorded_observations=observations,
                    stored_confidence_precision=source.durable_repository is not None,
                )
                return build_narration(
                    source,
                    world_id=world_id,
                    branch_id=branch_id,
                    actor_id=actor_id,
                    request=NarrationRequest(
                        run_id=scope.run_id, audience="CHARACTER", observer_entity_id=entity_id
                    ),
                    observations=observations,
                )

            entries = source.read_reference(read)
        response = jsonify(
            {
                "available": window is not None,
                "entries": [entry.model_dump(mode="json") for entry in entries],
            }
        )
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.get(
        "/api/v2/worlds/<uuid:world_id>/branches/<uuid:branch_id>"
        "/entities/<uuid:observer_entity_id>/knowledge"
    )
    @app.get(
        "/api/v2/worlds/<uuid:world_id>/branches/<uuid:branch_id>"
        "/entities/<uuid:observer_entity_id>/context"
    )
    def character_context(world_id: uuid.UUID, branch_id: uuid.UUID, observer_entity_id: uuid.UUID):
        source = controller_snapshot()
        scene, observed_minds = read_scene(world_id, branch_id, observer_entity_id, source)
        requested_run = request.args.get("run_id")
        resolved = resolve_frame(
            source, scene, observed_minds, uuid.UUID(requested_run) if requested_run else None
        )
        context, binding = resolved.context, resolved.binding
        if request.path.endswith("/knowledge"):
            hits = search_known_lore(
                context.known_lore,
                request.args.get("query", ""),
                limit=int(request.args.get("limit", "5")),
            )
            response = jsonify(
                {
                    "knowledge_version": KNOWLEDGE_VERSION,
                    "evidence_hash": context.evidence_hash,
                    "items": [item.fiction() for item in hits],
                    "canonical_truth": False,
                }
            )
            response.headers["Cache-Control"] = "no-store"
            return response
        response = jsonify(
            {
                "context_version": context.context_version,
                "evidence_hash": context.evidence_hash,
                "projection_version": scene.projection_version,
                "situation": context.situation(),
                "action_candidates": [action.model_dump(mode="json") for action in context.actions],
                "action_catalog_version": ACTION_CATALOG_VERSION,
                "binding": binding.model_dump(mode="json") if binding else None,
            }
        )
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.route("/api/v2/runs", methods=["GET", "POST"])
    def runs():
        if request.method == "POST":
            body = RunCreateRequest.model_validate(request.get_json(silent=True) or {})
            actor_id = current_actor_id()
            actor = simulation.authority(body.world_id, actor_id)
            if "run.branch" not in actor.capabilities:
                raise PermissionError("actor cannot create runs in this world")
            branch_id = body.branch_id or simulation.worlds[body.world_id].canonical_branch_id
            run = simulation.create_run(body.world_id, branch_id, body.kind, seed=body.seed)
            if durable_control:
                durable_control.sync(simulation)
            return jsonify(run_payload(run)), 201
        world_id = request.args.get("world_id")
        return jsonify(
            [
                run_payload(item)
                for item in simulation.runs.values()
                if (world_id is None or str(item.world_id) == world_id)
                and world_readable(item.world_id)
            ]
        )

    @app.get("/api/v2/worlds/<uuid:world_id>/runs")
    def world_runs(world_id: uuid.UUID):
        require_world_access(world_id)
        return jsonify(
            [run_payload(item) for item in simulation.runs.values() if item.world_id == world_id]
        )

    @app.get("/api/v2/branches")
    def branches():
        world_id = request.args.get("world_id")
        return jsonify(
            [
                branch_payload(item)
                for item in simulation.states.all()
                if (world_id is None or str(item.world_id) == world_id)
                and world_readable(item.world_id)
            ]
        )

    @app.get("/api/v2/snapshots")
    def all_snapshots():
        world_id = request.args.get("world_id")
        return jsonify(
            [
                snapshot_payload(item)
                for item in simulation.snapshots.values()
                if (world_id is None or str(item.world_id) == world_id)
                and world_readable(item.world_id)
            ]
        )

    @app.get("/api/v2/commands/contracts")
    def command_contracts():
        return jsonify(simulation.bus.contracts())

    @app.post("/api/v2/commands")
    def submit_command():
        payload = request.get_json(silent=True) or {}
        payload.setdefault("world_id", str(demo["world_id"]))
        payload.setdefault("branch_id", str(demo["branch_id"]))
        payload.setdefault("run_id", str(demo["run_id"]))
        payload.setdefault("idempotency_key", str(uuid.uuid4()))
        # The actor is the authority the kernel checks capabilities and entity control
        # against, so a session may only ever propose as the actor its account owns. Letting
        # the body name one would make every capability check self-issued, and would attribute
        # the resulting ledger entry to the impersonated actor.
        raw_actor = payload.get("actor_id")
        supplied = uuid.UUID(str(raw_actor)) if raw_actor is not None else None
        if supplied is not None and not automation_boundary() and supplied != current_actor_id():
            raise PermissionError("a session may only submit commands as its own actor")
        payload["actor_id"] = str(requested_actor_id(supplied))
        # Execution authority and input authorship are independent. Never trust a client label.
        payload["input_origin"] = (
            "OPERATOR"
            if automation_boundary()
            else "POLICY_ADVICE"
            if payload.get("decision_trace_id")
            else "HUMAN_INPUT"
        )
        proposal = CommandProposal.model_validate(payload)
        require_world_access(proposal.world_id)
        # Another API process may have just activated a continuation with a new run.
        # Resolve that scope from durable storage without replacing the shared cache.
        source = (
            controller_snapshot()
            if durable_control is not None and proposal.run_id not in simulation.runs
            else simulation
        )
        if (
            proposal.input_origin == "HUMAN_INPUT"
            and not source.bus.definition(proposal.command_type).requires_controlled_entity
        ):
            proposal = proposal.model_copy(update={"input_origin": "OPERATOR"})
        receipt = source.submit(proposal)
        include_private = (
            durable_control.has_world_capability(
                proposal.world_id, proposal.actor_id, "world.read.all"
            )
            if durable_control is not None
            else "world.read.all"
            in source.authority(proposal.world_id, proposal.actor_id).capabilities
        )
        cursor = command_scene_cursor(receipt, source.states.get(proposal.branch_id).version)
        return jsonify(
            {
                "result": present_command_result(receipt.result, include_private=include_private),
                "event": receipt.event.model_dump(mode="json"),
                "state_hash": receipt.state_hash,
                "scene_refresh": cursor.model_dump(mode="json") if cursor is not None else None,
            }
        )

    @app.get("/api/v2/events")
    def events():
        # Visibility is resolved from the reading actor, so the reader may not choose one:
        # naming an actor with `world.read.all` would hand any account the whole ledger.
        requested = request.args.get("actor_id")
        actor_id = requested_actor_id(uuid.UUID(requested) if requested else None)
        world_id = request.args.get("world_id")
        branch_id = request.args.get("branch_id")
        source = controller_snapshot()
        return jsonify(
            [
                event.model_dump(mode="json")
                for event in source.visible_events(actor_id)
                if (world_id is None or str(event.world_id) == world_id)
                and (branch_id is None or str(event.branch_id) == branch_id)
                and world_readable(event.world_id)
                and timeline_visible(source, event.world_id, event.branch_id, actor_id)
            ]
        )

    @app.get("/api/v2/events/<uuid:event_id>/perceptions")
    def event_perceptions(event_id: uuid.UUID):
        event = simulation.events[event_id]
        require_world_access(event.world_id)
        actor = simulation.authority(event.world_id, current_actor_id())
        if "world.read.all" not in actor.capabilities and "mind.read.all" not in actor.capabilities:
            raise PermissionError("canonical perception inspection requires privileged world read")
        grants = tuple(
            grant for grant in simulation.perceptions.values() if grant.event_id == event_id
        )
        observations: list[dict[str, Any]] = []
        for grant in grants:
            inspection = inspect_observer(event, grant.observer_entity_id, actor.actor_id)
            observations.extend(
                item
                for item in inspection["observations"]
                if str(item["source_event_id"]) == str(event_id)
            )
        return jsonify(
            {
                "event": event.model_dump(mode="json"),
                "perceptions": [grant.model_dump(mode="json") for grant in grants],
                "observations": observations,
            }
        )

    @app.post("/api/v2/cognition/decide")
    def cognition_decide():
        payload = request.get_json(silent=True) or {}
        if isinstance(payload, dict) and payload.get("mode") == "CHARACTER":
            character = CharacterCognitionRequest.model_validate(payload)
            return character_proposal_response(
                character.world_id,
                character.branch_id,
                character.embodied_entity_id,
                CharacterProposalRequest(
                    run_id=character.run_id,
                    idempotency_key=character.idempotency_key,
                ),
            )
        if not automation_boundary() and not current_user().is_admin:
            raise PermissionError(
                "caller-authored cognition is restricted to privileged evaluation"
            )
        body = CognitionDecisionApiRequest.model_validate(payload)
        evaluation_persona = compiled_persona(body.persona_id)
        if evaluation_persona.purpose != PersonaPurpose.SIMULATED_PLAYTESTER:
            raise PermissionError(
                "character decisions require trusted live context and identity binding"
            )
        world_id = body.world_id or demo["world_id"]
        branch_id = body.branch_id or simulation.worlds[world_id].canonical_branch_id
        run_id = body.run_id or next(
            item.run_id for item in simulation.runs.values() if item.branch_id == branch_id
        )
        actor_id = requested_actor_id(body.actor_id)
        require_world_access(world_id)
        actor = simulation.authority(world_id, actor_id)
        run = simulation.runs.get(run_id)
        if run is None or (run.world_id, run.branch_id) != (world_id, branch_id):
            raise ValueError("cognition run does not belong to the world branch")
        embodied = simulation.entities.get((branch_id, body.embodied_entity_id))
        if embodied is None or embodied.world_id != world_id:
            raise ValueError("cognition entity is not embodied in the world branch")
        if (
            body.embodied_entity_id not in actor.controlled_entity_ids
            and "mind.write.all" not in actor.capabilities
        ):
            raise PermissionError("actor cannot make decisions for this embodied mind")
        runtime_assignment = minds.runtime_assignment(
            world_id=world_id,
            branch_id=branch_id,
            run_id=run_id,
            entity_id=body.embodied_entity_id,
        )
        allow_llm = body.allow_llm
        llm_runtime_kind = deliberation_kind
        planning_goal = body.planning_goal
        planning_actions = body.planning_actions
        if runtime_assignment is not None:
            runtime_kind = runtime_assignment.runtime_kind
            if runtime_kind in {"HUMAN", "REPLAY"}:
                raise PermissionError(
                    f"{runtime_kind} runtime assignments cannot make automatic decisions"
                )
            if runtime_kind in {"DETERMINISTIC", "UTILITY"}:
                planning_goal = {}
                planning_actions = ()
                allow_llm = False
            elif runtime_kind == "PLANNER":
                allow_llm = False
            elif runtime_kind == "LOCAL_LLM":
                allow_llm = True
                llm_runtime_kind = "LOCAL_LLM"
            elif runtime_kind == "HOSTED_LLM":
                allow_llm = True
                llm_runtime_kind = "HOSTED_LLM"
        key = body.idempotency_key or (
            "cognition:"
            + str(uuid.uuid5(uuid.NAMESPACE_URL, body.model_dump_json(exclude_none=True)))
        )
        evaluation_provider = active_deliberation if llm_runtime_kind == deliberation_kind else None
        outcome = decision_engine.decide(
            DecisionRequest(
                persona=evaluation_persona,
                world_id=world_id,
                branch_id=branch_id,
                run_id=run_id,
                actor_id=actor_id,
                embodied_entity_id=body.embodied_entity_id,
                seed=body.seed,
                idempotency_key=key,
                situation=body.situation,
                actions=body.actions,
                utility_margin=body.utility_margin,
                novel_or_ambiguous=body.novel_or_ambiguous,
                allow_llm=allow_llm,
                llm_runtime_kind=llm_runtime_kind,
                prompt_contract_version=(
                    DELIBERATION_PROMPT
                    if evaluation_provider is not None
                    else "deliberation-prompt-1.0.0"
                ),
                reflex_rules=body.reflex_rules,
                planning_goal=planning_goal,
                planning_actions=planning_actions,
                planner_max_depth=body.planner_max_depth,
                planner_max_nodes=body.planner_max_nodes,
            ),
            provider=evaluation_provider,
        )
        if mind_repository is not None:
            mind_repository.save_decision(outcome)
        minds.record_decision(outcome)
        return jsonify(
            {
                "tier": outcome.tier,
                "trace": outcome.trace.model_dump(mode="json"),
                "proposal": outcome.proposal.model_dump(mode="json"),
                "runtime_assignment": (
                    runtime_assignment.model_dump(mode="json")
                    if runtime_assignment is not None
                    else None
                ),
                "committed": False,
                "mode": "EVALUATION",
            }
        ), 201

    @app.route(
        "/api/v2/entities/<uuid:entity_id>/runtime",
        methods=["GET", "PUT"],
    )
    def cognition_runtime(entity_id: uuid.UUID):
        payload = (
            request.args.to_dict()
            if request.method == "GET"
            else request.get_json(silent=True) or {}
        )
        if request.method == "GET":
            scope = RuntimeScopeRequest.model_validate(payload)
            assignment_request = None
        else:
            assignment_request = RuntimeAssignmentRequest.model_validate(payload)
            scope = RuntimeScopeRequest.model_validate(assignment_request.model_dump())
        run = simulation.runs.get(scope.run_id)
        if run is None or (run.world_id, run.branch_id) != (
            scope.world_id,
            scope.branch_id,
        ):
            raise ValueError("runtime run does not belong to the world branch")
        entity = simulation.entities.get((scope.branch_id, entity_id))
        if entity is None or entity.world_id != scope.world_id:
            raise ValueError("runtime entity is not embodied in the world branch")
        require_world_access(scope.world_id)
        actor_id = current_actor_id()
        actor = simulation.authority(scope.world_id, actor_id)
        if (
            entity_id not in actor.controlled_entity_ids
            and "mind.write.all" not in actor.capabilities
        ):
            raise PermissionError("actor cannot manage this entity's runtime")
        existing = (
            mind_repository.load_runtime_assignment(
                world_id=scope.world_id,
                branch_id=scope.branch_id,
                run_id=scope.run_id,
                entity_id=entity_id,
                actor_id=actor_id,
            )
            if mind_repository
            else minds.runtime_assignment(
                world_id=scope.world_id,
                branch_id=scope.branch_id,
                run_id=scope.run_id,
                entity_id=entity_id,
            )
        )
        if request.method == "GET":
            if existing is None:
                raise KeyError((scope.world_id, scope.branch_id, scope.run_id, entity_id))
            runtime_payload = existing.model_dump(mode="json")
            controller = controllers.get(
                ControlScope(
                    world_id=scope.world_id,
                    branch_id=scope.branch_id,
                    run_id=scope.run_id,
                    entity_id=entity_id,
                ),
                actor_id,
            )
            if controller is not None:
                runtime_payload["controller"] = control_view(controller)
            return jsonify(runtime_payload)
        if assignment_request is None:  # pragma: no cover - narrowed by request method
            raise RuntimeError("runtime assignment request was not validated")
        if (
            controllers.get(
                ControlScope(
                    world_id=scope.world_id,
                    branch_id=scope.branch_id,
                    run_id=scope.run_id,
                    entity_id=entity_id,
                ),
                actor_id,
            )
            is not None
        ):
            raise ValueError("use the explicit controller handoff for a managed character")
        assignment = RuntimeAssignment(
            world_id=scope.world_id,
            branch_id=scope.branch_id,
            run_id=scope.run_id,
            entity_id=entity_id,
            runtime_kind=assignment_request.runtime_kind,
            runtime_config=assignment_request.runtime_config,
        )
        if mind_repository is not None:
            assignment = mind_repository.save_runtime_assignment(
                assignment,
                actor_id=actor_id,
            )
        minds.set_runtime_assignment(assignment)
        return _json(assignment, 200 if existing is not None else 201)

    @app.post("/api/v2/events/<uuid:event_id>/observe")
    def cognition_observe(event_id: uuid.UUID):
        body = ObservationRequest.model_validate(request.get_json(silent=True) or {})
        event = simulation.events[event_id]
        require_world_access(event.world_id)
        observer_actor_id = requested_actor_id(body.observer_actor_id)
        observer_actor = simulation.authority(event.world_id, observer_actor_id)
        observer_entity = simulation.entities.get((event.branch_id, body.observer_entity_id))
        if observer_entity is None or observer_entity.world_id != event.world_id:
            raise ValueError("observer entity is not embodied in the event branch")
        if (
            body.observer_entity_id not in observer_actor.controlled_entity_ids
            and "mind.write.all" not in observer_actor.capabilities
        ):
            raise PermissionError("observer actor cannot update this mind")
        grant = simulation.perception_grant(event_id, body.observer_entity_id)
        if grant is None:
            return jsonify({"perceived": False, "reason": "outside_observation_scope"})
        project_branch(event)
        inspection = inspect_observer(event, body.observer_entity_id, observer_actor_id)
        prior = next(
            (
                item
                for item in inspection["observations"]
                if str(item["source_event_id"]) == str(event_id)
            ),
            None,
        )
        if prior is not None:
            return jsonify(
                {
                    "perceived": True,
                    "already_projected": True,
                    "observation": prior,
                    "mind_state": inspection["mind_state"],
                    "belief_revision": None,
                    "memory": next(
                        (
                            item
                            for item in inspection["mind_state"]["memories"]
                            if str(item["source_event_id"]) == str(event_id)
                        ),
                        None,
                    ),
                    "belief_evidence": [
                        item
                        for item in inspection["belief_evidence"]
                        if str(item["source_observation_id"]) == str(prior["observation_id"])
                    ],
                }
            )
        if ordered_projector is not None:
            raise CharacterContextPending("the frozen observation has not been projected")
        existing = minds.get(body.observer_entity_id, branch_id=event.branch_id)
        update = subjective_pipeline.process(
            event,
            PerceptionProfile(
                observer_entity_id=body.observer_entity_id,
                observer_actor_id=observer_actor_id,
                acuity=body.acuity,
                confidence_bias=body.confidence_bias,
                allowed_payload_fields=body.allowed_payload_fields,
                hidden_payload_fields=body.hidden_payload_fields,
            ),
            grant=grant,
            existing_beliefs=existing.beliefs,
            memory_summary=body.memory_summary,
            emotional_weight=body.emotional_weight,
            importance=body.importance,
        )
        if update.observation is None:
            return jsonify({"perceived": False, "reason": "outside_observation_scope"})
        state = minds.apply_subjective_update(
            body.observer_entity_id, update, branch_id=event.branch_id
        )
        return jsonify(
            {
                "perceived": True,
                "observation": update.observation.model_dump(mode="json"),
                "belief_revision": (
                    update.belief_revision.model_dump(mode="json")
                    if update.belief_revision is not None
                    else None
                ),
                "memory": (
                    update.memory.model_dump(mode="json") if update.memory is not None else None
                ),
                "belief_evidence": [item.model_dump(mode="json") for item in update.evidence],
                "disposition": update.disposition.model_dump(mode="json"),
                "mind_state": state.model_dump(mode="json"),
            }
        ), 201

    @app.post("/api/v2/entities/<uuid:entity_id>/relationships")
    def cognition_relationship(entity_id: uuid.UUID):
        body = RelationshipRequest.model_validate(request.get_json(silent=True) or {})
        entity = canonical_entity(entity_id)
        target = canonical_entity(body.target_entity_id)
        if (entity.world_id, entity.branch_id) != (target.world_id, target.branch_id):
            raise ValueError("relationship entities must share a world branch")
        source = controller_snapshot()
        source_event = source.events[body.source_event_id]
        if (source_event.world_id, source_event.branch_id) != (
            entity.world_id,
            entity.branch_id,
        ):
            raise ValueError("relationship source event must share the entity world branch")
        require_world_access(entity.world_id)
        actor_id = current_actor_id()
        actor = source.authority(entity.world_id, actor_id)
        if (
            entity_id not in actor.controlled_entity_ids
            and "mind.write.all" not in actor.capabilities
        ):
            raise PermissionError("actor cannot update this entity's relationships")
        has_global_mind_write = "mind.write.all" in actor.capabilities
        if not has_global_mind_write and (
            body.deltas is not None or body.modifiers != RelationshipModifiers()
        ):
            raise PermissionError(
                "controlled actors must use deterministic relationship event mappings"
            )
        change_id = RelationshipChangeRecord.identity(
            world_id=entity.world_id,
            branch_id=entity.branch_id,
            source_entity_id=entity_id,
            target_entity_id=body.target_entity_id,
            source_event_id=source_event.event_id,
        )
        existing = minds.relationship_change(change_id, branch_id=entity.branch_id)
        if existing is None and mind_repository is not None:
            existing = mind_repository.get_relationship_change(change_id, actor_id=actor_id)
        from cognition.relationship_evidence import POLICY_VERSION, classify_relationship

        event_type = body.event_type
        if existing is not None:
            if VisibilityPolicy.event_for(
                source_event, actor
            ) is None and not source.perception_grant(source_event.event_id, entity_id):
                raise PermissionError("relationship source event is not available to actor")
            event_type = event_type or existing.event_type
        elif not has_global_mind_write or event_type is None:
            derived = classify_relationship(
                source_event,
                source.perception_grant(source_event.event_id, entity_id),
                entity_id,
                body.target_entity_id,
                actor_id,
            )
            if event_type is not None and event_type != derived:
                raise ValueError("requested relationship reaction differs from perceived evidence")
            event_type = derived
        elif VisibilityPolicy.event_for(source_event, actor) is None:
            raise PermissionError("relationship source event is not visible to actor")
        if existing is None and mind_repository is not None:
            _, _, relationships = mind_repository.load_projection(
                world_id=entity.world_id,
                branch_id=entity.branch_id,
                entity_id=entity_id,
                actor_id=actor_id,
            )
            before = dict(relationships).get(body.target_entity_id, RelationshipVector())
        else:
            before = (
                existing.before
                if existing is not None
                else minds.relationship(
                    entity_id,
                    body.target_entity_id,
                    branch_id=entity.branch_id,
                )
            )
        change = relationship_engine.apply(
            before,
            event_type,
            modifiers=body.modifiers,
            deltas=body.deltas,
        )
        record = RelationshipChangeRecord.from_change(
            change,
            world_id=entity.world_id,
            branch_id=entity.branch_id,
            source_entity_id=entity_id,
            target_entity_id=body.target_entity_id,
            source_event_id=source_event.event_id,
            actor_id=actor_id,
            policy_version=(
                existing.policy_version
                if existing is not None
                else relationship_engine.VERSION
                if has_global_mind_write and body.event_type is not None
                else POLICY_VERSION
            ),
        )
        if existing is not None:
            if existing.immutable_content() != record.immutable_content():
                raise ValueError("relationship change retry differs from immutable history")
            return _json(existing, 201)
        if mind_repository is not None:
            record = mind_repository.save_relationship_change(record)
            return _json(record, 201)
        committed = minds.apply_relationship_change(record)
        return _json(committed, 201)

    audit_path = "/api/v2/worlds/<uuid:world_id>/branches/<uuid:branch_id>/operator/audit"

    def audit_scope(world_id: uuid.UUID, branch_id: uuid.UUID):
        source = controller_snapshot()
        require_world_access(world_id, source)
        actor_id = current_actor_id()
        authority = source.authority(world_id, actor_id)
        if (
            not authority.has_capabilities(INSPECT_AUTHORITY)
            or "mind.read.all" not in authority.capabilities
        ):
            raise PermissionError("campaign audit requires world management and mind inspection")
        if source.states.get(branch_id).world_id != world_id:
            raise PermissionError("audit branch belongs to another world")
        return source, actor_id

    @app.get(audit_path)
    def campaign_audit(world_id: uuid.UUID, branch_id: uuid.UUID):
        from itertools import islice

        from domains.tabletop.campaign.protection import INTERVENTIONS

        source, _ = audit_scope(world_id, branch_id)

        def read():
            interventions = list(
                islice(
                    (
                        {
                            "entity_id": delta.entity_id,
                            **{
                                key: delta.values[key]
                                for key in (
                                    "event_id",
                                    "seconds",
                                    "source",
                                    "behavior",
                                    "proposed_damage",
                                    "applied_damage",
                                )
                            },
                        }
                        for record in reversed(source.command_history.get(branch_id, ()))
                        for delta in record.result.deltas
                        if delta.projection == INTERVENTIONS
                    ),
                    25,
                )
            )
            events = sorted(
                (
                    event
                    for event in source.events.values()
                    if (event.world_id, event.branch_id) == (world_id, branch_id)
                    and event.decision_trace_id
                    and event.embodied_entity_id
                ),
                key=lambda event: (event.created_at, event.event_id),
                reverse=True,
            )[:25]
            return {
                "interventions": interventions,
                "decisions": [
                    {
                        "event_id": event.event_id,
                        "event_type": event.event_type,
                        "entity_id": event.embodied_entity_id,
                        "created_at": event.created_at.isoformat(),
                    }
                    for event in events
                ],
            }

        response = jsonify(source.read_reference(read))
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.get(audit_path + "/events/<uuid:event_id>")
    def campaign_decision_explanation(
        world_id: uuid.UUID, branch_id: uuid.UUID, event_id: uuid.UUID
    ):
        source, actor_id = audit_scope(world_id, branch_id)
        event = source.read_reference(lambda: source.events.get(event_id))
        if event is None or (event.world_id, event.branch_id) != (world_id, branch_id):
            raise KeyError(event_id)
        entity_id, trace_id = event.embodied_entity_id, event.decision_trace_id
        if entity_id is None or trace_id is None:
            raise KeyError(event_id)
        if mind_repository is not None:
            decisions = mind_repository.inspect(
                world_id=world_id, branch_id=branch_id, entity_id=entity_id, actor_id=actor_id
            )["decisions"]
            trace = next(
                (
                    row
                    for row in decisions
                    if str(row["id"]) == str(trace_id) and str(row["run_id"]) == str(event.run_id)
                ),
                None,
            )
            details = trace["explanation"] if trace is not None else {}
        else:
            receipt = character_proposals.find_decision(
                CharacterProposalScope(
                    world_id=world_id, branch_id=branch_id, run_id=event.run_id, entity_id=entity_id
                ),
                event.actor_id,
                trace_id,
            )
            if receipt is not None:
                trace = receipt.outcome.trace.model_dump(mode="json")
            else:
                decisions = minds.inspect(entity_id, branch_id=branch_id)["decisions"]
                trace = next((row for row in decisions if row["trace_id"] == str(trace_id)), None)
            details = trace if trace is not None else {}
        response = jsonify(
            {
                "event_id": str(event_id),
                "available": trace is not None,
                "chosen_action": trace["chosen_action"] if trace is not None else None,
                **{
                    key: details.get(key)
                    for key in ("rationale", "decision_tier", "fallback_reason")
                },
            }
        )
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.get("/api/v2/entities/<uuid:entity_id>/mind")
    def cognition_inspect(entity_id: uuid.UUID):
        source = controller_snapshot()
        entity = canonical_entity(entity_id, source)
        require_world_access(entity.world_id, source)
        requested = request.args.get("actor_id")
        actor_id = requested_actor_id(uuid.UUID(requested) if requested else None)
        authority = source.authority(entity.world_id, actor_id)
        if entity.controller_actor_id != actor_id and not {
            "mind.read.all",
            "mind.write.all",
        }.intersection(authority.capabilities):
            raise PermissionError("actor cannot inspect this embodied mind")
        if mind_repository is not None:
            return jsonify(
                mind_repository.inspect(
                    world_id=entity.world_id,
                    branch_id=entity.branch_id,
                    entity_id=entity_id,
                    actor_id=actor_id,
                )
            )
        return jsonify(minds.inspect(entity_id, branch_id=entity.branch_id))

    @app.route("/api/v2/worlds/<uuid:world_id>/snapshots", methods=["GET", "POST"])
    def snapshots(world_id: uuid.UUID):
        require_world_access(world_id)
        if request.method == "GET":
            return jsonify(
                [
                    snapshot_payload(item)
                    for item in simulation.snapshots.values()
                    if item.world_id == world_id
                ]
            )
        actor_id = current_actor_id()
        actor = simulation.authority(world_id, actor_id)
        if "run.branch" not in actor.capabilities:
            raise PermissionError("actor cannot snapshot this world")
        body = SnapshotRequest.model_validate(request.get_json(silent=True) or {})
        branch_id = body.branch_id or simulation.worlds[world_id].canonical_branch_id
        if durable_control:
            manifest = durable_control.capture_snapshot(
                simulation, world_id, branch_id, actor_id=actor_id
            )
        else:
            if simulation.states.get(branch_id).world_id != world_id:
                raise ValueError("snapshot branch does not belong to world")
            manifest = simulation.create_branch_snapshot(branch_id)
        return _json(manifest, 201)

    @app.post("/api/v2/snapshots/<uuid:snapshot_id>/branches")
    def create_branch(snapshot_id: uuid.UUID):
        body = request.get_json(silent=True) or {}
        source = controller_snapshot()
        manifest = source.snapshots[snapshot_id]
        world_id = uuid.UUID(str(body.get("world_id", manifest.world_id)))
        actor_id = current_actor_id()
        actor = source.authority(world_id, actor_id)
        if "run.branch" not in actor.capabilities:
            raise PermissionError("actor cannot create trial branches in this world")
        seed = int(body.get("seed", 101))
        branch, run = source.create_trial(world_id, snapshot_id, seed)
        if durable_control:
            durable_control.persist_trial(source, branch, run, snapshot_id, actor_id=actor_id)

            def publish_trial():
                try:
                    simulation.states.get(branch.branch_id)
                except BranchIsolationError:
                    simulation.states.add(branch.working_copy())
                simulation.runs.setdefault(run.run_id, run)
                simulation.snapshots.setdefault(snapshot_id, manifest)
                simulation.branch_snapshot_ids.setdefault(branch.branch_id, snapshot_id)
                for key, entity in source.entities.items():
                    if key[0] == branch.branch_id:
                        simulation.entities.setdefault(key, entity.model_copy(deep=True))

            simulation.read_reference(publish_trial)
        return jsonify(
            {
                "branch_id": str(branch.branch_id),
                "branch_kind": branch.kind.value,
                "base_snapshot_hash": branch.base_snapshot_hash,
                "run": run.model_dump(mode="json"),
            }
        ), 201

    @app.get("/api/v2/branches/<uuid:branch_id>/replay")
    def replay(branch_id: uuid.UUID):
        source = controller_snapshot()
        world_id = source.states.get(branch_id).world_id
        require_world_access(world_id, source)
        if "world.read.all" not in source.authority(world_id, current_actor_id()).capabilities:
            raise PermissionError("whole-branch replay requires world inspection authority")
        state = source.replay(branch_id)
        response = jsonify(
            {
                "branch_id": str(branch_id),
                "state_hash": state.state_hash,
                "projection_version": state.version,
                "projections": state.projections,
                "verified": state.state_hash == source.states.get(branch_id).state_hash,
            }
        )
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.post("/api/v2/branches/<uuid:branch_id>/promotions")
    def promote(branch_id: uuid.UUID):
        package = ConsequencePackage.model_validate(request.get_json(silent=True) or {})
        state = simulation.states.get(branch_id)
        if state.kind is not BranchKind.CANONICAL:
            raise ValueError("promotion target must be a canonical branch")
        source = simulation.states.get(package.source_branch_id)
        if source.kind is not BranchKind.TRIAL or source.world_id != state.world_id:
            raise ValueError("promotion source must be a trial branch in the same world")
        if source.base_snapshot_hash != package.expected_canonical_hash:
            raise ValueError("promotion package does not match the trial's immutable base")
        run = next(
            item
            for item in simulation.runs.values()
            if item.branch_id == branch_id and item.kind.value == "LIVE"
        )
        actor_id = current_actor_id()
        key = uuid.uuid5(uuid.NAMESPACE_URL, package.model_dump_json())
        receipt = simulation.submit(
            CommandProposal(
                command_type="kernel.branch.promote",
                world_id=state.world_id,
                branch_id=branch_id,
                run_id=run.run_id,
                actor_id=actor_id,
                parameters=package.model_dump(mode="json"),
                idempotency_key=f"promotion:{key}",
                input_origin="OPERATOR",
            )
        )
        return jsonify(
            {
                "result": receipt.result.model_dump(mode="json"),
                "event": receipt.event.model_dump(mode="json"),
                "state_hash": receipt.state_hash,
            }
        ), 201

    @app.get("/api/v2/personas/schema")
    @app.get("/api/v2/contracts/persona-schema")
    def persona_schema():
        return jsonify(
            {
                "version": registry.VERSION,
                "dimensions": [
                    item.model_dump(mode="json") for item in registry.ordered_dimensions()
                ],
            }
        )

    @app.get("/api/v2/personas")
    def persona_list():
        return jsonify([item.model_dump(mode="json") for item in personas.values()])

    @app.post("/api/v2/personas")
    def persona_create():
        body = PersonaCreateRequest.model_validate(request.get_json(silent=True) or {})
        identity = body.persona_id
        prior = personas.get(identity) if identity is not None else None
        if body.parent_version_id is not None:
            parent = persona_versions[body.parent_version_id]
            if identity is not None and identity != parent.blueprint.persona_id:
                raise ValueError("parent version belongs to another persona")
            identity = parent.blueprint.persona_id
            prior = parent.blueprint
        purpose = body.purpose or (
            prior.purpose if prior is not None else PersonaPurpose.SIMULATED_PLAYTESTER
        )
        if prior is not None and purpose != prior.purpose:
            raise ValueError("persona purpose cannot change for an existing identity")
        updates: dict[str, Any] = {"source": "manual"}
        if identity is not None:
            updates["persona_id"] = identity
        blueprint = generator.generate(body.seed, body.dimensions, purpose=purpose).model_copy(
            update=updates
        )
        validation = persona_validator.validate_blueprint(blueprint)
        if validation.status != "valid":
            return jsonify(
                {"error": "invalid_persona", "validation": validation.model_dump(mode="json")}
            ), 400
        blueprint = blueprint.model_copy(update={"validation": validation})
        record = PersonaVersioning.record(blueprint, parent_version_id=body.parent_version_id)
        if persona_repository is not None:
            persona_repository.save_version(record)
        personas[blueprint.persona_id] = blueprint
        persona_versions[record.version_id] = record
        return jsonify(
            {
                "blueprint": blueprint.model_dump(mode="json"),
                "version": record.model_dump(mode="json"),
            }
        ), 201

    @app.post("/api/v2/personas/generate")
    def persona_generate():
        body = PersonaGenerateRequest.model_validate(request.get_json(silent=True) or {})
        persona = generator.generate(body.seed, body.fixed, purpose=body.purpose)
        if persona.validation.status != "valid":
            raise ValueError("generated persona failed validation")
        personas[persona.persona_id] = persona
        version = PersonaVersioning.record(persona)
        if persona_repository is not None:
            persona_repository.save_version(version)
        persona_versions[version.version_id] = version
        return _json(persona, 201)

    @app.get("/api/v2/personas/<uuid:persona_id>")
    def persona_detail(persona_id: uuid.UUID):
        return _json(personas[persona_id])

    @app.post("/api/v2/personas/<uuid:persona_id>/compile")
    def persona_compile(persona_id: uuid.UUID):
        return _json(compiled_persona(persona_id))

    @app.post("/api/v2/personas/<uuid:persona_id>/prompt")
    def persona_prompt(persona_id: uuid.UUID):
        body = PromptRequest.model_validate(request.get_json(silent=True) or {})
        compiled = compiled_persona(persona_id)
        return _json(
            compiler.assemble_prompt(
                compiled,
                situation_summary=body.situation_summary,
                relevant_traits=body.relevant_traits,
                max_tokens=body.max_tokens,
                max_characters=body.max_characters,
            )
        )

    @app.get("/api/v2/personas/<uuid:persona_id>/versions")
    def persona_version_list(persona_id: uuid.UUID):
        return jsonify(
            [
                item.model_dump(mode="json")
                for item in persona_versions.values()
                if item.blueprint.persona_id == persona_id
            ]
        )

    @app.route("/api/v2/populations", methods=["GET", "POST"])
    @app.get("/api/v2/populations/definitions")
    def population_definitions():
        if request.method == "GET":
            return jsonify([population_payload(item) for item in populations.values()])
        body = PopulationGenerateRequest.model_validate(request.get_json(silent=True) or {})
        world_id, branch_id = new_population_target(body.world_id, body.branch_id)
        population_id = uuid.uuid5(
            uuid.NAMESPACE_URL,
            f"tabletop-dm:population:{world_id}:{branch_id}:{body.name}:{body.seed}:{body.size}",
        )
        path = root / "populations" / f"{population_id}.parquet"
        store = PopulationStore(path)
        store.generate(body.size, body.seed)
        pool_size = store.count()
        record = {
            "population_id": str(population_id),
            "name": body.name,
            "size": pool_size,
            "seed": body.seed,
            "artifact": str(path),
            "status": "READY",
            "schema_version": registry.VERSION,
            "world_id": str(world_id),
            "branch_id": str(branch_id),
            "materialized": 0,
            "active": 0,
            "dimensions": {},
            "_materialized_ids": [],
            "_active_ids": [],
        }
        populations[population_id] = record
        population_lifecycles[population_id] = PopulationLifecycle(world_id, branch_id)
        if population_repository is not None:
            record = population_repository.save_pool(
                population_id=population_id,
                name=body.name,
                size=pool_size,
                seed=body.seed,
                schema_version=registry.VERSION,
                path=path,
                world_id=world_id,
                branch_id=branch_id,
            )
            populations[population_id] = record
        return jsonify(population_payload(record)), 201

    @app.post("/api/v2/populations/generate")
    def population_generate_alias():
        return population_definitions()

    @app.post("/api/v2/populations/<uuid:population_id>/sample")
    def population_sample(population_id: uuid.UUID):
        body = PopulationSampleRequest.model_validate(request.get_json(silent=True) or {})
        record = populations[population_id]
        store = PopulationStore(Path(record["artifact"]))
        rows = store.sample_stratified(body.strata, body.per_cell, body.seed, body.filters)
        items = [
            {
                "persona_id": row["persona_id"],
                "seed": row["seed"],
                "dimensions": json.loads(row["dimensions_json"]),
            }
            for row in rows
        ]
        return jsonify(
            {
                "population_id": str(population_id),
                "count": len(rows),
                "rows": rows,
                "items": items,
            }
        )

    @app.post("/api/v2/populations/<uuid:population_id>/cohorts/feasibility")
    def population_feasibility(population_id: uuid.UUID):
        definition = CohortDefinition.model_validate(request.get_json(silent=True) or {})
        record = populations[population_id]
        report = PopulationStore(Path(record["artifact"])).cohort_feasibility(definition)
        return _json(report)

    @app.post("/api/v2/populations/<uuid:population_id>/materialize")
    def population_materialize(population_id: uuid.UUID):
        payload = request.get_json(silent=True) or {}
        if "count" in payload:
            bulk = PopulationBulkRequest.model_validate(payload)
            record = populations[population_id]
            world_id, branch_id = population_target(record, bulk.world_id, bulk.branch_id)
            lifecycle = population_lifecycles[population_id]
            rows = PopulationStore(Path(record["artifact"])).sample_stratified(
                (), bulk.count, int(record["seed"])
            )
            materialized_ids: list[str] = record["_materialized_ids"]
            start_step = (
                max((transition.world_step for transition in lifecycle.history), default=-1) + 1
            )
            for index, row in enumerate(rows):
                persona_id = uuid.UUID(row["persona_id"])
                if str(persona_id) in materialized_ids:
                    continue
                blueprint = generator.generate(int(row["seed"]))
                version = PersonaVersioning.record(blueprint)
                if persona_repository is not None:
                    persona_repository.save_version(version)
                personas[persona_id] = blueprint
                persona_versions[version.version_id] = version
                member = lifecycle.materialize(
                    persona_id,
                    profile=blueprint.dimensions,
                    world_step=start_step + index,
                    world_id=world_id,
                    branch_id=branch_id,
                )
                if population_repository is not None:
                    population_repository.save_materialized(
                        population_id=population_id,
                        version=version,
                        member=member,
                        transition=lifecycle.history[-1],
                    )
                materialized_ids.append(str(persona_id))
            record["materialized"] = len(materialized_ids)
            return jsonify(
                {
                    "materialized": record["materialized"],
                    "world_id": str(world_id),
                    "branch_id": str(branch_id),
                }
            ), 201
        materialization = MaterializeRequest.model_validate(payload)
        record = populations[population_id]
        world_id, branch_id = population_target(
            record, materialization.world_id, materialization.branch_id
        )
        version = ensure_population_version(
            record, materialization.persona_id, materialization.profile
        )
        lifecycle = population_lifecycles[population_id]
        member = lifecycle.materialize(
            materialization.persona_id,
            profile=materialization.profile,
            persistent_state=materialization.persistent_state,
            world_step=materialization.world_step,
            world_id=world_id,
            branch_id=branch_id,
        )
        if str(materialization.persona_id) not in record["_materialized_ids"]:
            record["_materialized_ids"].append(str(materialization.persona_id))
        record["materialized"] = len(record["_materialized_ids"])
        if population_repository is not None:
            population_repository.save_materialized(
                population_id=population_id,
                version=version,
                member=member,
                transition=lifecycle.history[-1],
            )
        return _json(member, 201)

    @app.post("/api/v2/populations/<uuid:population_id>/activate")
    def population_activate_bulk(population_id: uuid.UUID):
        body = PopulationBulkRequest.model_validate(request.get_json(silent=True) or {})
        record = populations[population_id]
        world_id, branch_id = population_target(record, body.world_id, body.branch_id)
        lifecycle = population_lifecycles[population_id]
        active_ids: list[str] = population_runtime.overlay(record)["_active_ids"]
        candidates = [
            identity for identity in record["_materialized_ids"] if identity not in active_ids
        ][: body.count]
        start_step = (
            max((transition.world_step for transition in lifecycle.history), default=-1) + 1
        )
        for offset, identity in enumerate(candidates):
            bound = population_runtime.bound(record, uuid.UUID(identity))
            if bound is not None:
                population_runtime.change_level(record, bound, "ACTIVE")
                active_ids.append(identity)
                continue
            member = lifecycle.activate(
                uuid.UUID(identity),
                active_state={"attention_budget": 100, "activation_reason": "ui_request"},
                world_step=start_step + offset,
            )
            if population_repository is not None:
                population_repository.save_transition(
                    population_id=population_id,
                    member=member,
                    transition=lifecycle.history[-1],
                    activation_state="ACTIVE",
                )
            active_ids.append(identity)
        record["_active_ids"] = active_ids
        record["active"] = len(active_ids)
        return jsonify(
            {
                "active": record["active"],
                "world_id": str(world_id),
                "branch_id": str(branch_id),
            }
        ), 201

    @app.get("/api/v2/populations/<uuid:population_id>/members/<uuid:persona_id>")
    def population_member(population_id: uuid.UUID, persona_id: uuid.UUID):
        member = population_runtime.bound(
            populations[population_id], persona_id
        ) or population_lifecycles[population_id].get(persona_id)
        response = jsonify(member.model_dump(mode="json"))
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.post("/api/v2/populations/<uuid:population_id>/members/<uuid:persona_id>/activate")
    def population_activate(population_id: uuid.UUID, persona_id: uuid.UUID):
        body = ActivateRequest.model_validate(request.get_json(silent=True) or {})
        record = populations[population_id]
        population_target(record, body.world_id, body.branch_id)
        bound = population_runtime.bound(record, persona_id)
        if bound is not None:
            if body.active_state:
                raise ValueError(
                    "bound lifecycle metadata is canonical; use typed population commands"
                )
            return _json(population_runtime.change_level(record, bound, "ACTIVE"))
        lifecycle = population_lifecycles[population_id]
        member = lifecycle.activate(
            persona_id,
            active_state=body.active_state,
            world_step=body.world_step,
        )
        if str(persona_id) not in record["_active_ids"]:
            record["_active_ids"].append(str(persona_id))
        record["active"] = len(record["_active_ids"])
        if population_repository is not None:
            population_repository.save_transition(
                population_id=population_id,
                member=member,
                transition=lifecycle.history[-1],
                activation_state="ACTIVE",
            )
        return _json(member)

    @app.post("/api/v2/populations/<uuid:population_id>/members/<uuid:persona_id>/deactivate")
    def population_deactivate(population_id: uuid.UUID, persona_id: uuid.UUID):
        body = DeactivateRequest.model_validate(request.get_json(silent=True) or {})
        record = populations[population_id]
        population_target(record, body.world_id, body.branch_id)
        bound = population_runtime.bound(record, persona_id)
        if bound is not None:
            if body.compressed_state:
                raise ValueError(
                    "bound lifecycle metadata is canonical; use typed population commands"
                )
            return _json(population_runtime.change_level(record, bound, "MATERIALIZED"))
        lifecycle = population_lifecycles[population_id]
        member = lifecycle.deactivate(
            persona_id,
            world_step=body.world_step,
            compressed_state=body.compressed_state,
        )
        if str(persona_id) in record["_active_ids"]:
            record["_active_ids"].remove(str(persona_id))
        record["active"] = len(record["_active_ids"])
        if population_repository is not None:
            population_repository.save_transition(
                population_id=population_id,
                member=member,
                transition=lifecycle.history[-1],
                activation_state="COMPRESSED",
            )
        return _json(member)

    @app.get("/api/v2/populations/<uuid:population_id>/transitions")
    def population_transitions(population_id: uuid.UUID):
        from population.runtime import HISTORY, MEMBERS

        _, state = population_runtime.state(populations[population_id])
        bound_ids = {
            identity
            for identity, row in state.projections.get(MEMBERS, {}).items()
            if row["population_id"] == str(population_id)
        }
        items = [
            item.model_dump(mode="json") for item in population_lifecycles[population_id].history
        ]
        items += [
            {**row, "world_id": str(state.world_id), "branch_id": str(state.branch_id)}
            for _, row in sorted(state.projections.get(HISTORY, {}).items())
            if row["persona_id"] in bound_ids
        ]
        return jsonify(
            sorted(
                items,
                key=lambda row: (row["world_step"], row["persona_id"], row["lifecycle_version"]),
            )
        )

    @app.route("/api/v2/scenarios", methods=["GET", "POST"])
    def scenario_list():
        if request.method == "GET":
            if experiment_repository:
                for saved in experiment_repository.list_scenarios():
                    scenarios[saved.scenario_id, saved.version] = saved
            return jsonify(
                [
                    {
                        **item.model_dump(mode="json"),
                        "status": "ACTIVE",
                        "queue_available": queue_enabled,
                    }
                    for item in scenarios.values()
                ]
            )
        definition = ScenarioDefinition.model_validate(request.get_json(silent=True) or {})
        key = (definition.scenario_id, definition.version)
        if key in scenarios:
            raise ValueError("scenario version already exists")
        trial_repository.save_scenario(definition)
        experiment_history.save_scenario(definition)
        scenarios[key] = definition
        return _json(definition, 201)

    report_artifact_ids: dict[uuid.UUID, uuid.UUID] = {}

    def persist_job(record: Any) -> None:
        experiment_history.save_job(record)
        if experiment_repository is not None:
            result = record.result or {}
            report_id = result.get("report_id") if isinstance(result, dict) else None
            artifact_id = report_artifact_ids.get(uuid.UUID(str(report_id))) if report_id else None
            experiment_repository.save_job(record, result_artifact_id=artifact_id)

    def persist_trial(output: TrialOutput, *, catalog: bool) -> None:
        existing = trials.get(output.trial_id)
        if existing is not None and existing != output:
            raise ValueError("immutable trial output differs from durable history")
        experiment_history.save_trial(output)
        trials[output.trial_id] = output
        if catalog and experiment_repository is not None:
            experiment_repository.save_trial_artifact(output)

    def persist_report(report: Any) -> uuid.UUID:
        report_id = uuid.uuid5(
            uuid.NAMESPACE_URL,
            f"tabletop-dm:cohort-report:{report.model_dump_json()}",
        )
        existing = reports.get(report_id)
        if existing is not None and existing != report:
            raise ValueError("immutable cohort report differs from durable history")
        reports[report_id] = report
        experiment_history.save_report(report_id, report)
        if experiment_repository is not None:
            artifact_id = experiment_repository.save_report(report_id, report)
            if artifact_id is not None:
                report_artifact_ids[report_id] = artifact_id
        return report_id

    def checkpoint_trial(
        context: JobContext,
        completed: int,
        total: int,
        output: TrialOutput,
        *,
        catalog: bool,
    ) -> None:
        context.raise_if_cancelled()
        persist_trial(output, catalog=catalog)
        checkpoint = context.checkpoint(
            {
                **context.checkpoint_data,
                "completed_trials": completed,
                "last_trial_id": str(output.trial_id),
            },
            min(0.99, completed / max(1, total)),
        )
        if dispatch and is_dispatched(checkpoint):
            dispatch.publish(checkpoint)
        else:
            persist_job(checkpoint)

    def execute_onboarding(context: JobContext) -> dict[str, Any]:
        body = OnboardingJobRequest.model_validate(context.request)
        report = onboarding.run_cohort(
            body.cohort_size,
            body.seeds,
            body.include_trials,
            on_trial=lambda completed, total, output: checkpoint_trial(
                context, completed, total, output, catalog=True
            ),
        )
        context.raise_if_cancelled()
        if context.request.get("delivery") == "rq":
            return {"report": report.model_dump(mode="json")}
        report_id = persist_report(report)
        return {"report_id": str(report_id), "report": report.model_dump(mode="json")}

    def select_scenario(scenario_id: str, version: str | None) -> ScenarioDefinition:
        canonical_id = scenario_id
        if scenario_id == "tabletop.player-onboarding" and not any(
            name == scenario_id for name, _ in scenarios
        ):
            canonical_id = "player-onboarding"
        matches = [
            definition
            for (candidate_id, candidate_version), definition in scenarios.items()
            if candidate_id == canonical_id and (version is None or candidate_version == version)
        ]
        if not matches:
            suffix = f"@{version}" if version else ""
            raise KeyError(f"Unknown scenario {canonical_id}{suffix}")
        return max(matches, key=lambda item: scenario_version_key(item.version))

    def generic_persona(persona_seed: int, _index: int) -> tuple[uuid.UUID, str]:
        blueprint = generator.generate(persona_seed)
        version = PersonaVersioning.record(blueprint)
        personas[blueprint.persona_id] = blueprint
        persona_versions[version.version_id] = version
        if persona_repository is not None:
            persona_repository.save_version(version)
        return blueprint.persona_id, str(version.version_id)

    def snapshot_reference(definition: ScenarioDefinition) -> SnapshotReference:
        if definition.base_snapshot_id is None:
            manifest = simulation.create_snapshot(demo["world_id"])
            if durable_control is not None:
                state = simulation.states.get(manifest.branch_id)
                durable_control.persist_snapshot(manifest, state.version)
        else:
            manifest = simulation.snapshots[definition.base_snapshot_id]
        return SnapshotReference(
            snapshot_id=manifest.snapshot_id,
            world_id=manifest.world_id,
            canonical_branch_id=manifest.branch_id,
            state_hash=manifest.state_hash,
            contract_version=manifest.contract_version,
        )

    def execute_generic(context: JobContext) -> dict[str, Any]:
        body = ScenarioRunRequest.model_validate(context.request)
        scenario_id = str(context.request["scenario_id"])
        definition = select_scenario(scenario_id, body.version)
        repository = trial_repository
        if dispatch and context.request.get("delivery") == "rq":
            running = dispatch.read(context.job_id)
            if not running:
                raise ValueError("queued scenario is unavailable")
            repository = QueuedTrials(dispatch, running)
            definition = definition.model_copy(
                update={"base_snapshot_id": uuid.UUID(context.request["snapshot_id"])}
            )
        snapshot = snapshot_reference(definition)

        def persist_branch(branch: BranchState, run: RunRecord, snapshot_id: uuid.UUID) -> None:
            if durable_control is not None:
                # This worker's cached world grants may have been revoked mid-cohort.
                durable_control.persist_trial(
                    simulation, branch, run, snapshot_id, actor_id=demo["actor_id"]
                )

        executor = ApplicationBranchExecutor(
            simulation,
            demo["actor_id"],
            persist_branch=persist_branch,
        )
        runner = ReferenceScenarioRunner(
            executor,
            repository=repository,
            persona_factory=generic_persona,
        )
        report = runner.run(
            definition,
            snapshot,
            cohort_size=body.cohort_size,
            seeds=body.seeds,
            include_trials=body.include_trials,
            attempt=context.checkpoint_data.get("trial_attempt", context.attempt),
            cancelled=context.is_cancelled,
            on_trial=lambda completed, total, output: checkpoint_trial(
                context, completed, total, output, catalog=False
            ),
        )
        context.raise_if_cancelled()
        if not report.canonical_world_unchanged:
            raise ValueError("scenario trial changed canonical world state")
        for output in runner.last_outputs:
            persist_trial(output, catalog=False)
        if context.request.get("delivery") == "rq":
            return {"report": report.model_dump(mode="json")}
        report_id = persist_report(report)
        return {"report_id": str(report_id), "report": report.model_dump(mode="json")}

    def runner_for(definition: ScenarioDefinition):
        return (
            execute_onboarding
            if (definition.scenario_id, definition.version)
            == (onboarding.SCENARIO_ID, onboarding.VERSION)
            else execute_generic
        )

    def catalog_queued(record: JobRecord) -> tuple[JobRecord, uuid.UUID | None]:
        report = CohortReport.model_validate((record.result or {})["report"])
        report_id = persist_report(report)
        result = {**(record.result or {}), "report_id": str(report_id)}
        return record.model_copy(update={"result": result}), report_artifact_ids.get(report_id)

    def run_queued_scenario(job_id: uuid.UUID, attempt: int) -> None:
        if not dispatch:
            raise ValueError("scenario worker requires durable storage")
        record = dispatch.begin(job_id, attempt)
        if record is None:
            return
        try:
            selected = select_scenario(record.request["scenario_id"], record.request["version"])
            manager = JobManager(guard=dispatch.check)
            manager.restore(record, runner_for(selected))
            dispatch.publish(manager.run(job_id), catalog_queued)
        except Exception:  # noqa: BLE001 - preserve the attempt without publishing diagnostics
            dispatch.publish(
                record.model_copy(update={"status": "FAILED", "error": "worker failed"})
            )

    app.extensions["run_queued_scenario"] = run_queued_scenario

    def launch_scenario(
        definition: ScenarioDefinition,
        body: ScenarioRunRequest,
    ) -> Any:
        cohort_size = body.cohort_size or definition.cohort_size
        seeds = body.seeds or definition.seeds
        job_request = {
            "scenario_id": definition.scenario_id,
            "version": definition.version,
            "cohort_size": cohort_size,
            "seeds": list(seeds),
            "include_trials": body.include_trials,
        }
        if body.queue:
            if not queue_enabled or dispatch is None:
                raise ValueError("queued scenarios require PostgreSQL and Redis")
            job = JobManager().create_resumable(
                f"scenario.{definition.scenario_id}",
                {**job_request, "delivery": "rq"},
                runner_for(definition),
            )

            def pin() -> str | None:
                if runner_for(definition) is execute_onboarding:
                    return None
                return str(snapshot_reference(definition).snapshot_id)

            current = dispatch.submit(job, pin)
            return {"job": job_payload(current)}
        job = jobs.create_resumable(
            f"scenario.{definition.scenario_id}",
            job_request,
            runner_for(definition),
        )
        persist_job(job)
        finished = jobs.run(job.job_id)
        persist_job(finished)
        if finished.status == "FAILED":
            return {"error": "scenario_failed", "job": job_payload(finished)}
        response = dict(finished.result or {})
        response["job"] = job_payload(finished)
        return response

    for restored_job in jobs.list():
        scenario_id = str(restored_job.request.get("scenario_id", "player-onboarding"))
        version = restored_job.request.get("version")
        try:
            restored_definition = select_scenario(scenario_id, str(version) if version else None)
        except KeyError:
            continue
        jobs.attach_runner(restored_job.job_id, runner_for(restored_definition))

    @app.post("/api/v2/scenarios/<path:scenario_id>/run")
    def run_scenario(scenario_id: str):
        body = ScenarioRunRequest.model_validate(request.get_json(silent=True) or {})
        definition = select_scenario(scenario_id, body.version)
        result = launch_scenario(definition, body)
        return jsonify(result), 400 if "error" in result else 202 if body.queue else 201

    def durable_job(job_id: uuid.UUID):
        return dispatch.inspect(job_id) if dispatch else None

    @app.get("/api/v2/jobs")
    def job_list():
        rows = {row.job_id: row for row in jobs.list()}
        if experiment_repository:
            for saved in experiment_repository.load_jobs():
                rows[saved.job_id] = durable_job(saved.job_id) if is_dispatched(saved) else saved
        return jsonify([job_payload(item) for item in rows.values()])

    @app.get("/api/v2/jobs/<uuid:job_id>")
    def job_detail(job_id: uuid.UUID):
        return jsonify(job_payload(durable_job(job_id) or jobs.get(job_id)))

    @app.post("/api/v2/jobs/<uuid:job_id>/cancel")
    def job_cancel(job_id: uuid.UUID):
        current = durable_job(job_id)
        if current and is_dispatched(current) and dispatch:
            return jsonify(job_payload(dispatch.change(job_id, retry=False)))
        cancelled = jobs.cancel(job_id)
        persist_job(cancelled)
        return jsonify(job_payload(cancelled))

    @app.post("/api/v2/jobs/<uuid:job_id>/retry")
    def job_retry(job_id: uuid.UUID):
        current = durable_job(job_id)
        if current and is_dispatched(current) and dispatch:
            return jsonify(job_payload(dispatch.change(job_id, retry=True))), 202
        queued = jobs.retry(job_id)
        persist_job(queued)
        finished = jobs.run(job_id)
        persist_job(finished)
        return jsonify(job_payload(finished))

    def refresh_trials() -> None:
        if experiment_repository:
            for output in experiment_repository.load_trial_outputs():
                trials[output.trial_id] = output

    @app.get("/api/v2/trials/<uuid:trial_id>")
    def trial_detail(trial_id: uuid.UUID):
        if trial_id not in trials:
            refresh_trials()
        return _json(trials[trial_id])

    @app.get("/api/v2/reports")
    def report_list():
        if experiment_repository:
            reports.update(experiment_repository.load_reports())
        return jsonify(
            [
                {"report_id": str(report_id), **report.model_dump(mode="json")}
                for report_id, report in reports.items()
            ]
        )

    @app.get("/api/v2/reports/<uuid:report_id>")
    def report_detail(report_id: uuid.UUID):
        if report_id not in reports and experiment_repository:
            reports.update(experiment_repository.load_reports())
        return _json(reports[report_id])

    @app.post("/api/v2/trials/compare")
    def trial_compare():
        payload = request.get_json(silent=True) or {}
        refresh_trials()
        left = trials[uuid.UUID(str(payload["left_trial_id"]))]
        right = trials[uuid.UUID(str(payload["right_trial_id"]))]
        comparison = compare_reports(left.metrics, right.metrics)
        return jsonify(
            {
                **comparison,
                "left_trial_id": str(left.trial_id),
                "right_trial_id": str(right.trial_id),
                "metric_deltas": {
                    name: values["delta"] for name, values in comparison["metrics"].items()
                },
                "same_canonical_origin": (
                    left.canonical_hash_before == right.canonical_hash_before
                ),
            }
        )

    @app.post("/api/v2/calibration/compare")
    def calibration_compare():
        body = CalibrationRequest.model_validate(request.get_json(silent=True) or {})
        report = CalibrationEngine().compare(
            body.synthetic_metrics,
            body.human_metrics,
            body.policy_version,
            body.evidence_version,
            body.evidence_metadata,
        )
        return _json(calibrations.add(report), 201)

    @app.get("/api/v2/calibration/history")
    def calibration_history():
        return jsonify([item.model_dump(mode="json") for item in calibrations.list()])

    @app.get("/api/v2/calibration/<uuid:report_id>")
    def calibration_detail(report_id: uuid.UUID):
        return _json(calibrations.get(report_id))

    @app.post("/api/v2/calibration/<uuid:report_id>/review")
    def calibration_review(report_id: uuid.UUID):
        body = CalibrationReviewRequest.model_validate(request.get_json(silent=True) or {})
        review = calibrations.review(
            report_id,
            body.reviewer,
            body.decision,
            rationale=body.rationale,
        )
        return jsonify(
            {
                "review": review.model_dump(mode="json"),
                "report": calibrations.get(report_id).model_dump(mode="json"),
            }
        ), 201

    @app.post("/api/v2/calibration/<uuid:report_id>/promote")
    def calibration_promote(report_id: uuid.UUID):
        body = CalibrationPromotionRequest.model_validate(request.get_json(silent=True) or {})
        promotion = calibrations.promote(report_id, body.promoted_by)
        return jsonify(
            {
                "promotion": promotion.model_dump(mode="json"),
                "report": calibrations.get(report_id).model_dump(mode="json"),
            }
        ), 201

    @app.route("/api/v2/telemetry", methods=["GET", "PUT"])
    def telemetry_settings_endpoint():
        if request.method == "GET":
            return _json(telemetry_settings.get())
        body = TelemetryUpdateRequest.model_validate(request.get_json(silent=True) or {})
        return _json(
            telemetry_settings.configure(enabled=body.enabled, retention_days=body.retention_days)
        )

    @app.post("/api/v2/telemetry/events")
    def telemetry_capture():
        payload = request.get_json(silent=True) or {}
        return _json(
            telemetry.capture(
                str(payload.get("event_type", "unknown")),
                dict(payload.get("payload", {})),
                str(payload.get("consent_version", "local-consent-2026-01")),
                world_id=uuid.UUID(str(payload.get("world_id", demo["world_id"]))),
                actor_id=uuid.UUID(str(payload.get("actor_id", demo["actor_id"]))),
            ),
            201,
        )

    @app.get("/api/v2/telemetry/events")
    @app.get("/api/v2/telemetry/export")
    def telemetry_events():
        return jsonify([item.model_dump(mode="json") for item in telemetry.events()])

    @app.post("/api/v2/telemetry/import")
    def telemetry_import():
        body = TelemetryImportRequest.model_validate(request.get_json(silent=True) or {})
        imported = []
        for item in body.events:
            imported.append(
                telemetry.capture(
                    str(item.get("event_type", "imported")),
                    dict(item.get("payload", {})),
                    str(item.get("consent_version", "local-import-2026-01")),
                    world_id=uuid.UUID(str(item.get("world_id", demo["world_id"]))),
                    actor_id=uuid.UUID(str(item.get("actor_id", demo["actor_id"]))),
                )
            )
        return jsonify(
            {"imported": len(imported), "event_ids": [str(item.event_id) for item in imported]}
        ), 201

    @app.delete("/api/v2/telemetry/events")
    def telemetry_delete():
        world_id = request.args.get("world_id")
        actor_id = request.args.get("actor_id")
        before = request.args.get("before")
        return jsonify(
            {
                "deleted": telemetry.delete(
                    world_id=uuid.UUID(world_id) if world_id else None,
                    actor_id=uuid.UUID(actor_id) if actor_id else None,
                    before=datetime.fromisoformat(before) if before else None,
                )
            }
        )

    @app.post("/api/v2/telemetry/purge-expired")
    def telemetry_purge_expired():
        return jsonify({"deleted": telemetry.purge_expired()})

    @app.get("/static/v2/<path:asset>")
    def built_frontend_asset(asset: str):
        """Serve Vite's configured base path before the SPA history fallback."""
        return send_from_directory(static_root, asset)

    @app.get("/")
    @app.get("/<path:path>")
    def spa(path: str = ""):
        if path.startswith(("api/", ".well-known/")) or path == "a2a":
            return jsonify({"error": "not_found"}), 404
        index = static_root / "index.html"
        if index.exists():
            return send_from_directory(static_root, "index.html")
        return jsonify(
            {"status": "frontend_not_built", "hint": "run npm --prefix frontend run build"}
        ), 503

    from domains.tabletop.campaign.operator.principal import configure_reference
    from domains.tabletop.campaign.operator.runner import OperatorTaskRunner
    from domains.tabletop.campaign.operator.tools import (
        INSPECT_AUTHORITY,
        CampaignOperatorTools,
        DurableTools,
    )
    from kernel.api.campaign_operator import register_campaign_operator
    from kernel.api.campaign_status import register_campaign_status
    from kernel.api.npc_goals import make_goal_reader, register_npc_card_binding
    from kernel.api.operator_tasks import register_operator_tasks
    from kernel.api.world_time import register_world_time
    from kernel.campaign_revisions import PostgresCampaignRevisions
    from kernel.due_work import PostgresDueWork
    from kernel.operator_grants import PostgresOperatorGrants
    from kernel.operator_task_repository import PostgresOperatorTasks
    from kernel.world_runner import WorldRunner

    simulation.goal_input_reader = make_goal_reader(
        controller_snapshot,
        controller_minds,
        character_bindings,
        pinned_character_profile,
    )
    register_npc_card_binding(
        app, controller_snapshot, current_user, current_actor_id, require_world_access, portal
    )
    register_world_time(app, controller_snapshot, current_actor_id, require_world_access)
    durable_checkpoint_holds = PostgresCheckpointHolds(database_dsn) if database_dsn else None
    register_checkpoint_holds(
        app,
        durable_checkpoint_holds or simulation.checkpoint_holds,
        current_actor_id,
        require_world_access,
    )
    checkpoint_schedules = None
    durable_operator_tools = None
    if (
        database_dsn
        and durable_checkpoint_holds is not None
        and durable_control is not None
        and simulation.durable_repository is not None
    ):
        checkpoint_archives = PostgresCampaignCheckpoints(
            database_dsn, root / "campaign-checkpoints", durable_checkpoint_holds
        )
        revision_activation = PostgresRevisionActivation(
            checkpoint_archives,
            durable_control,
            simulation.snapshot_store,
            simulation.durable_repository,
            simulation.bus.definition(ACTIVATE_CAMPAIGN_REVISION),
            simulation.bus.definition(CORRECT),
        )
        revision_resume = PostgresRevisionResume(
            checkpoint_archives,
            simulation.durable_repository,
            simulation.bus.definition("tabletop.clock.configure"),
        )

        def refresh_revision_state() -> None:
            simulation.read_reference(lambda: durable_control.hydrate(simulation))

        register_checkpoint_capture(
            app,
            checkpoint_archives,
            current_actor_id,
            require_world_access,
            revision_activation,
            revision_resume,
            refresh_revision_state,
        )
        durable_operator_tools = DurableTools(
            archives=checkpoint_archives,
            revisions=PostgresCampaignRevisions(checkpoint_archives),
            activation=revision_activation,
            resume=revision_resume,
            refresh=refresh_revision_state,
        )
        checkpoint_schedules = PostgresCheckpointSchedules(
            database_dsn, checkpoint_archives, demo["actor_id"]
        )
        register_checkpoint_schedules(
            app, checkpoint_schedules, current_actor_id, require_world_access
        )
    operator_tools = CampaignOperatorTools(
        controller_snapshot,
        durable_checkpoint_holds or simulation.checkpoint_holds,
        durable_operator_tools,
    )
    app.extensions["campaign_operator_tools"] = operator_tools

    def configure_operator_reference(world_id, actor_id, grant):
        return configure_reference(simulation, world_id, actor_id, grant)

    register_campaign_operator(
        app,
        operator_tools,
        current_actor_id,
        PostgresOperatorGrants(database_dsn).configure
        if database_dsn
        else configure_operator_reference,
    )
    register_campaign_status(app, controller_snapshot, current_actor_id, database_dsn or None)
    from kernel.api.reference_library import register_reference_library
    from kernel.reference_library import LIBRARY_CAPABILITIES, ReferenceLibrary

    reference_library = ReferenceLibrary(database_dsn) if database_dsn else None

    def reference_manager(world_id: uuid.UUID) -> uuid.UUID:
        require_world_access(world_id)
        actor = current_actor_id()
        if not simulation.authority(world_id, actor).has_capabilities(LIBRARY_CAPABILITIES):
            raise PermissionError("campaign library requires world management")
        return actor

    register_reference_library(app, reference_library, reference_manager)
    if database_dsn:
        operator_tasks = PostgresOperatorTasks(database_dsn)
        default_operator = configured_operator() if operator_provider is None else None
        app.extensions["operator_task_runner"] = OperatorTaskRunner(
            operator_tools,
            operator_tasks,
            operator_provider if operator_provider is not None else default_operator,
            provider_reader=(lambda: providers.operator(default_operator))
            if operator_provider is None and providers.store.enabled
            else None,
            references=reference_library,
        )
        register_operator_tasks(app, operator_tools, operator_tasks, current_actor_id)
    app.extensions["world_runner"] = WorldRunner(
        controller_snapshot,
        PostgresDueWork(database_dsn) if database_dsn else None,
        finish_checkpoints=checkpoint_schedules.run_ready if checkpoint_schedules else None,
    )
    from kernel.api.population_runtime import PopulationRuntime, register_population_runtime

    def read_population_source(population_id: uuid.UUID, persona_id: uuid.UUID):
        lifecycle = (
            population_repository.load_lifecycle(population_id)
            if population_repository
            else population_lifecycles[population_id]
        )
        return lifecycle.get(persona_id)

    population_runtime = PopulationRuntime(
        simulation,
        controller_snapshot,
        current_actor_id,
        require_world_access,
        read_population_source,
    )
    app.extensions["population_runtime"] = population_runtime
    register_population_runtime(app, population_runtime, populations)

    @app.before_request
    def lock_reference_population():
        if database_dsn is None and request.path.startswith("/api/v2/populations"):
            simulation._reference_command_lock.acquire()
            g.population_reference_locked = True

    @app.teardown_request
    def unlock_reference_population(_error):
        if g.pop("population_reference_locked", False):
            simulation._reference_command_lock.release()

    return app


app = create_app()
