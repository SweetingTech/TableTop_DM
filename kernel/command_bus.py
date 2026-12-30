from __future__ import annotations

import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from pydantic import BaseModel, ValidationError

from kernel.contracts import (
    Actor,
    BranchKind,
    CommandProposal,
    CommandResult,
    EventEnvelopeV2,
    StateDelta,
)
from kernel.errors import (
    ActionRejectedAtRevision,
    AuthorizationDenied,
    BodyActionPending,
    BodyIncapacitated,
    BodyOutsideRelevance,
    UnknownCommand,
)
from kernel.event_factory import EmissionBuilder, EventFactory
from kernel.perception_contracts import PerceptionGrant
from kernel.randomness import allocate_randomness
from kernel.state import BranchState, InMemoryStateStore

CommandHandler = Callable[[CommandProposal, BranchState], CommandResult]


@dataclass(frozen=True)
class CommandDefinition:
    command_type: str
    required_capabilities: frozenset[str]
    allowed_branch_kinds: frozenset[BranchKind]
    handler: CommandHandler
    version: str = "1.0.0"
    request_model: type[BaseModel] | None = None
    result_model: type[BaseModel] | None = None
    sensitive_parameters: frozenset[str] = frozenset()
    requires_controlled_entity: bool = False
    emission_builder: EmissionBuilder | None = None
    uses_randomness: bool = False
    requires_durable_scope: bool = False
    timed_effect: (
        Callable[[CommandProposal, BranchState, CommandResult, datetime], StateDelta | None] | None
    ) = None


@dataclass(frozen=True)
class CommandReceipt:
    result: CommandResult
    event: EventEnvelopeV2
    state_hash: str
    perceptions: tuple[PerceptionGrant, ...] = ()
    decision_evidence: dict[str, Any] | None = None
    committed_revision: int | None = None


def normalized_proposal(
    proposal: CommandProposal, definition: CommandDefinition
) -> CommandProposal:
    if definition.request_model is None:
        return proposal
    try:
        parameters = definition.request_model.model_validate(proposal.parameters).model_dump(
            mode="python"
        )
    except ValidationError as exc:
        raise ValueError(f"Invalid {proposal.command_type} parameters") from exc
    return proposal.model_copy(update={"parameters": parameters})


def resolve_command(
    definition: CommandDefinition,
    proposal: CommandProposal,
    state: BranchState,
    *,
    run_seed: int | None,
    accepted_at: datetime | None = None,
) -> CommandResult:
    if proposal.decision_authorship == "CHARACTER_POLICY" and proposal.embodied_entity_id:
        from population.routines import uses_offscreen_routine

        if uses_offscreen_routine(state, proposal.embodied_entity_id):
            raise BodyOutsideRelevance("body is following its background routine")
    proof = (
        allocate_randomness(run_seed, state.version + 1, proposal.command_type)
        if definition.uses_randomness
        else None
    )
    # Keep the original policy/decision seed on its proposal and trace. Only the
    # mechanics handler receives the independently allocated physical-action seed.
    mechanics = proposal.model_copy(update={"seed": proof.action_seed}) if proof else proposal
    try:
        result = definition.handler(mechanics, state)
    except (BodyIncapacitated, BodyActionPending):
        raise
    except ValueError:
        if proposal.decision_authorship == "CHARACTER_POLICY":
            raise ActionRejectedAtRevision(state.version) from None
        raise
    if result.accepted and definition.timed_effect:
        # Capture trusted time inside the locked command. Replays apply the
        # recorded delta, never a client timestamp or a fresh clock reading.
        effect = definition.timed_effect(mechanics, state, result, accepted_at or datetime.now(UTC))
        if effect:
            result = result.model_copy(update={"deltas": (*result.deltas, effect)})
    if proof is None:
        return result
    return result.model_copy(
        update={"result": {**result.result, "randomness": proof.model_dump(mode="json")}}
    )


class CommandBus:
    """Deny-by-default command authority and deterministic mutation boundary."""

    def __init__(
        self,
        states: InMemoryStateStore,
        event_factory: EventFactory | None = None,
    ) -> None:
        self.states = states
        self.event_factory = event_factory or EventFactory()
        self._definitions: dict[str, CommandDefinition] = {}
        self._receipts: dict[tuple[uuid.UUID, uuid.UUID, str], CommandReceipt] = {}
        self.control_validator: Callable[[CommandProposal], None] | None = None
        self.control_committer: Callable[[CommandProposal], None] | None = None
        self.result_validator: Callable[[CommandProposal, CommandResult], None] | None = None
        self.evidence_builder: Callable[[CommandProposal, BranchState], dict | None] | None = None
        self.run_seed_reader: Callable[[CommandProposal], int | None] | None = None

    def register(self, definition: CommandDefinition) -> None:
        if definition.command_type in self._definitions:
            raise ValueError(f"Command already registered: {definition.command_type}")
        self._definitions[definition.command_type] = definition

    def definition(self, command_type: str) -> CommandDefinition:
        try:
            return self._definitions[command_type]
        except KeyError as exc:
            raise UnknownCommand(command_type) from exc

    def execute(
        self,
        proposal: CommandProposal,
        actor: Actor,
        before_commit: Callable[[], None] | None = None,
    ) -> CommandReceipt:
        if proposal.actor_id != actor.actor_id:
            raise AuthorizationDenied("Proposal actor does not match authenticated actor")
        definition = self._definitions.get(proposal.command_type)
        if definition is None:
            raise UnknownCommand(proposal.command_type)
        if definition.requires_durable_scope:
            raise AuthorizationDenied("Command requires a durable campaign scope")
        if not actor.has_capabilities(definition.required_capabilities):
            raise AuthorizationDenied(
                "Missing capabilities: "
                f"{sorted(definition.required_capabilities - actor.capabilities)}"
            )
        if definition.requires_controlled_entity and proposal.embodied_entity_id is None:
            raise AuthorizationDenied("Command requires an embodied entity")
        if (
            definition.requires_controlled_entity
            and proposal.embodied_entity_id not in actor.controlled_entity_ids
        ):
            raise AuthorizationDenied("Actor does not control the embodied entity")
        if self.states.get(proposal.branch_id).world_id != proposal.world_id:
            raise AuthorizationDenied("Branch does not belong to proposal world")
        key = (proposal.run_id, proposal.actor_id, proposal.idempotency_key)

        def run(state: BranchState) -> CommandReceipt:
            command = normalized_proposal(proposal, definition)
            if self.control_validator is not None:
                self.control_validator(command)
            if state.world_id != proposal.world_id:
                raise AuthorizationDenied("Branch does not belong to proposal world")
            if state.kind not in definition.allowed_branch_kinds:
                raise AuthorizationDenied(
                    f"{proposal.command_type} is not allowed on {state.kind.value} branches"
                )
            branch_capability = (
                "action.commit" if state.kind is BranchKind.CANONICAL else "action.propose"
            )
            if branch_capability not in actor.capabilities:
                raise AuthorizationDenied(f"Missing capabilities: ['{branch_capability}']")
            before = state.working_copy()
            evidence = self.evidence_builder(command, before) if self.evidence_builder else None
            if definition.uses_randomness and self.run_seed_reader is None:
                if state.kind is BranchKind.CANONICAL:
                    raise ValueError("canonical action randomness requires a trusted run reader")
                # Low-level isolated trial fixtures may explicitly inject a seed.
                result = definition.handler(command, state)
            else:
                result = resolve_command(
                    definition,
                    command,
                    state,
                    run_seed=(
                        self.run_seed_reader(command)
                        if definition.uses_randomness and self.run_seed_reader
                        else None
                    ),
                )
            if definition.result_model is not None:
                definition.result_model.model_validate(result.result)
            if self.result_validator is not None:
                self.result_validator(command, result)
            for delta in result.deltas:
                state.apply(delta)
            materialized = self.event_factory.materialize(
                proposal=command,
                result=result,
                before=before,
                after=state,
                emission_builder=definition.emission_builder,
            )
            if before_commit is not None:
                before_commit()
            if self.control_committer is not None:
                self.control_committer(command)
            return CommandReceipt(
                result=result,
                event=materialized.event,
                state_hash=state.state_hash,
                perceptions=materialized.perceptions,
                decision_evidence=evidence if result.accepted else None,
                committed_revision=state.version + 1,
            )

        receipt, _duplicate = self.states.execute_atomic(proposal.branch_id, key, run)
        return receipt

    def contracts(self) -> tuple[dict[str, Any], ...]:
        """Expose registered command contracts for UIs and agent runtimes."""
        contracts = []
        for command_type, definition in sorted(self._definitions.items()):
            contracts.append(
                {
                    "command_type": command_type,
                    "version": definition.version,
                    "uses_randomness": definition.uses_randomness,
                    "required_capabilities": sorted(definition.required_capabilities),
                    "allowed_branch_kinds": sorted(
                        item.value for item in definition.allowed_branch_kinds
                    ),
                    "sensitive_parameters": sorted(definition.sensitive_parameters),
                    "requires_controlled_entity": definition.requires_controlled_entity,
                    "request_schema": definition.request_model.model_json_schema()
                    if definition.request_model
                    else {"type": "object"},
                    "result_schema": definition.result_model.model_json_schema()
                    if definition.result_model
                    else {"type": "object"},
                }
            )
        return tuple(contracts)
