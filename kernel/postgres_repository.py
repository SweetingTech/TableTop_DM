from __future__ import annotations

import json
import uuid
from collections.abc import Callable
from typing import Any

import psycopg2.errors
import psycopg2.extras

from domains.tabletop.timeline_corrections import CORRECT
from kernel.checkpoint_holds import CheckpointHoldConflict, require_checkpoint_open
from kernel.command_bus import (
    CommandDefinition,
    CommandReceipt,
    normalized_proposal,
    resolve_command,
)
from kernel.contracts import (
    Actor,
    BranchKind,
    CommandProposal,
    CommandResult,
    EventEnvelopeV2,
)
from kernel.control import (
    ControllerState,
    advanced,
    load_controller,
    persist_controller,
    reassigned,
    validate_controller,
)
from kernel.database import transaction
from kernel.due_work import ClockLeaseLost, replace_clock_work, require_tick_work
from kernel.errors import (
    AuthorizationDenied,
    BranchIsolationError,
    RestoredCampaignPaused,
    WorldClockPaused,
)
from kernel.event_factory import EventFactory
from kernel.perception_contracts import PerceptionGrant
from kernel.state import BranchState


class PostgresCommandRepository:
    """Persist projection, command, event, and outbox as one transaction."""

    def __init__(self, dsn: str | None = None, event_factory: EventFactory | None = None) -> None:
        self.dsn = dsn
        self.event_factory = event_factory or EventFactory()
        self.evidence_builder: Callable[[CommandProposal, BranchState], dict | None] | None = None
        self.evidence_persister: Callable[[Any, uuid.UUID, dict], None] | None = None

    def execute(
        self,
        proposal: CommandProposal,
        actor: Actor,
        definition: CommandDefinition,
        *,
        commit_guard: Callable[[Any], None] | None = None,
    ) -> CommandReceipt:
        if proposal.actor_id != actor.actor_id:
            raise AuthorizationDenied("Proposal actor does not match authenticated actor")
        if definition.command_type != proposal.command_type:
            raise ValueError("Command definition does not match proposal")

        try:
            return self._execute_once(proposal, actor, definition, commit_guard)
        except psycopg2.errors.UniqueViolation:
            receipt = self._load_receipt(proposal)
            if receipt is None:
                raise
            return receipt
        except psycopg2.errors.CheckViolation as error:
            if error.diag.constraint_name == "campaign_revision_paused":
                raise RestoredCampaignPaused("the restored campaign is paused") from None
            if error.diag.constraint_name == "campaign_correction_requires_paused_revision":
                raise CheckpointHoldConflict(
                    "correction requires the paused active revision"
                ) from None
            raise

    def _execute_once(
        self,
        proposal: CommandProposal,
        actor: Actor,
        definition: CommandDefinition,
        commit_guard: Callable[[Any], None] | None,
    ) -> CommandReceipt:
        with transaction(actor_id=actor.actor_id, dsn=self.dsn) as connection:
            with connection.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cursor:
                if commit_guard is not None:
                    commit_guard(cursor)
                if proposal.command_type == CORRECT:
                    # A correction's ledger trigger checks this run under a row lock.
                    cursor.execute(
                        "SELECT id FROM sim.runs WHERE (world_id,branch_id,id)=(%s,%s,%s) "
                        "FOR NO KEY UPDATE",
                        tuple(map(str, (proposal.world_id, proposal.branch_id, proposal.run_id))),
                    )
                    if cursor.fetchone() is None:
                        raise BranchIsolationError(
                            "Proposal run does not belong to the world branch"
                        )
                cursor.execute(
                    """
                    SELECT world_id, branch_kind, status
                    FROM sim.branches
                    WHERE world_id = %s AND id = %s
                    FOR UPDATE
                    """,
                    (str(proposal.world_id), str(proposal.branch_id)),
                )
                branch = cursor.fetchone()
                if branch is None:
                    raise BranchIsolationError("Unknown branch or world mismatch")

                cursor.execute(
                    """
                    SELECT seed, run_kind
                    FROM sim.runs
                    WHERE world_id = %s AND branch_id = %s AND id = %s
                    """,
                    (
                        str(proposal.world_id),
                        str(proposal.branch_id),
                        str(proposal.run_id),
                    ),
                )
                run = cursor.fetchone()
                if run is None:
                    raise BranchIsolationError("Proposal run does not belong to the world branch")
                if proposal.interaction_id is not None:
                    cursor.execute(
                        """
                        SELECT 1
                        FROM sim.interactions
                        WHERE world_id = %s AND branch_id = %s
                          AND run_id = %s AND id = %s
                        """,
                        (
                            str(proposal.world_id),
                            str(proposal.branch_id),
                            str(proposal.run_id),
                            str(proposal.interaction_id),
                        ),
                    )
                    if cursor.fetchone() is None:
                        raise BranchIsolationError(
                            "Proposal interaction does not belong to the run"
                        )

                existing = self._load_receipt_with_cursor(cursor, proposal)
                if existing is not None:
                    return existing

                require_checkpoint_open(cursor, proposal.world_id, proposal.branch_id)
                proposal = normalized_proposal(proposal, definition)
                controller = load_controller(cursor, proposal)
                if controller is None:
                    cursor.execute(
                        "SELECT 1 FROM cognition.controller_assignments "
                        "WHERE executor_actor_id=%s LIMIT 1",
                        (str(proposal.actor_id),),
                    )
                    if cursor.fetchone() is not None:
                        raise AuthorizationDenied("executor is not assigned to this run and body")
                validate_controller(proposal, controller)
                if (
                    proposal.decision_authorship == "CHARACTER_POLICY"
                    or proposal.command_type == "tabletop.clock.tick"
                ):
                    cursor.execute(
                        "SELECT 1 FROM sim.runs WHERE "
                        "(world_id,branch_id,id)=(%s,%s,%s) AND status IN ('ACTIVE','RUNNING')"
                        + (
                            " AND run_kind='LIVE'"
                            if proposal.command_type == "tabletop.clock.tick"
                            else ""
                        ),
                        tuple(map(str, (proposal.world_id, proposal.branch_id, proposal.run_id))),
                    )
                    if cursor.fetchone() is None:
                        raise AuthorizationDenied("autonomous run is not active")

                kind = BranchKind(str(branch["branch_kind"]))
                if proposal.command_type == "tabletop.clock.configure":
                    cursor.execute(
                        "SELECT count(DISTINCT c.capability) AS n FROM sim.actor_capabilities c "
                        "JOIN sim.actors a ON a.id=c.actor_id "
                        "WHERE c.world_id=%s AND c.actor_id=%s "
                        "AND a.actor_kind='AGENT' AND a.is_active "
                        "AND c.capability IN ('world.read','action.propose','action.commit')",
                        (str(proposal.world_id), str(proposal.parameters["executor_actor_id"])),
                    )
                    executor = cursor.fetchone()
                    if executor is None or executor["n"] != 3:
                        raise AuthorizationDenied(
                            "clock executor requires an explicitly granted world agent"
                        )
                if proposal.command_type == "tabletop.clock.tick":
                    cursor.execute(
                        "SELECT 1 FROM sim.actors WHERE id=%s AND actor_kind='AGENT' AND is_active",
                        (str(proposal.actor_id),),
                    )
                    if cursor.fetchone() is None:
                        raise AuthorizationDenied("world runner requires an active agent executor")
                if kind not in definition.allowed_branch_kinds:
                    raise AuthorizationDenied(
                        f"{proposal.command_type} is not allowed on {kind.value} branches"
                    )
                required = set(definition.required_capabilities)
                required.add("action.commit" if kind is BranchKind.CANONICAL else "action.propose")
                cursor.execute(
                    """
                    SELECT capability
                    FROM sim.actor_capabilities
                    WHERE world_id = %s AND actor_id = %s
                      AND capability = ANY(%s::text[])
                    """,
                    (
                        str(proposal.world_id),
                        str(actor.actor_id),
                        sorted(required),
                    ),
                )
                durable = {str(row["capability"]) for row in cursor.fetchall()}
                missing = required - durable
                if missing:
                    raise AuthorizationDenied(
                        f"Durable actor lacks capabilities: {sorted(missing)}"
                    )

                if definition.requires_controlled_entity and proposal.embodied_entity_id is None:
                    raise AuthorizationDenied("Command requires an embodied entity")
                if definition.requires_controlled_entity:
                    cursor.execute(
                        """
                        SELECT 1
                        FROM sim.entities
                        WHERE world_id = %s AND branch_id = %s AND id = %s
                          AND (controller_actor_id = %s
                               OR sim.runtime_controls_entity(world_id,branch_id,id))
                        """,
                        (
                            str(proposal.world_id),
                            str(proposal.branch_id),
                            str(proposal.embodied_entity_id),
                            str(actor.actor_id),
                        ),
                    )
                    if cursor.fetchone() is None:
                        raise AuthorizationDenied("Actor does not control the embodied entity")

                cursor.execute(
                    """
                    SELECT version, state
                    FROM sim.branch_projections
                    WHERE world_id = %s AND branch_id = %s
                    FOR UPDATE
                    """,
                    (str(proposal.world_id), str(proposal.branch_id)),
                )
                projection = cursor.fetchone()
                if projection is None:
                    raise BranchIsolationError("Branch projection is missing")
                state = BranchState(
                    world_id=proposal.world_id,
                    branch_id=proposal.branch_id,
                    kind=kind,
                    projections=dict(projection["state"]),
                    version=int(projection["version"]),
                )
                before = state.working_copy()
                clock = state.projections.get("tabletop.clock", {}).get("singleton")
                if (
                    proposal.decision_authorship == "CHARACTER_POLICY"
                    and clock is not None
                    and clock["paused"]
                ):
                    raise WorldClockPaused("world clock is paused")
                if proposal.command_type == "tabletop.clock.tick" and kind is BranchKind.CANONICAL:
                    # A typed action can pause the clock even when its actor does not administer
                    # the queue. Check the locked canonical clock before consuming old work.
                    if clock is not None and clock["paused"]:
                        raise ClockLeaseLost("clock is paused")
                    require_tick_work(cursor, proposal)
                evidence = (
                    self.evidence_builder(proposal, before) if self.evidence_builder else None
                )
                result = resolve_command(definition, proposal, state, run_seed=run["seed"])
                if definition.result_model is not None:
                    definition.result_model.model_validate(result.result)
                for delta in result.deltas:
                    state.apply(delta)
                self._apply_entity_mutations(cursor, proposal, result)
                self._apply_controller_mutations(cursor, proposal, result)
                next_version = state.version + 1
                state_hash = state.state_hash
                materialized = self.event_factory.materialize(
                    proposal=proposal,
                    result=result,
                    before=before,
                    after=state,
                    emission_builder=definition.emission_builder,
                )
                event = materialized.event

                cursor.execute(
                    """
                    UPDATE sim.branch_projections
                    SET version = %s, state = %s::jsonb, state_hash = %s,
                        updated_at = now()
                    WHERE world_id = %s AND branch_id = %s AND version = %s
                    """,
                    (
                        next_version,
                        json.dumps(state.projections, default=str),
                        state_hash,
                        str(proposal.world_id),
                        str(proposal.branch_id),
                        state.version,
                    ),
                )
                if cursor.rowcount != 1:
                    raise BranchIsolationError("Branch projection version changed")

                ledger_parameters = dict(proposal.parameters)
                for name in definition.sensitive_parameters:
                    if name in ledger_parameters:
                        ledger_parameters[name] = "[REDACTED]"
                cursor.execute(
                    """
                    INSERT INTO sim.command_log (
                      command_id, command_type, command_version, world_id,
                      branch_id, run_id, interaction_id, actor_id,
                      embodied_entity_id, parameters, result, seed,
                      idempotency_key, correlation_id, causation_id,
                      resulting_state_hash,control_epoch,control_step,decision_authorship,input_origin
                    ) VALUES (
                      %s,%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb,%s::jsonb,%s,
                      %s,%s,%s,%s,%s,%s,%s,%s
                    )
                    """,
                    (
                        str(proposal.command_id),
                        proposal.command_type,
                        definition.version,
                        str(proposal.world_id),
                        str(proposal.branch_id),
                        str(proposal.run_id),
                        str(proposal.interaction_id) if proposal.interaction_id else None,
                        str(proposal.actor_id),
                        str(proposal.embodied_entity_id) if proposal.embodied_entity_id else None,
                        json.dumps(ledger_parameters, default=str),
                        result.model_dump_json(),
                        proposal.seed,
                        proposal.idempotency_key,
                        str(proposal.correlation_id),
                        str(proposal.causation_id) if proposal.causation_id else None,
                        state_hash,
                        proposal.control_epoch,
                        proposal.control_step,
                        proposal.decision_authorship,
                        proposal.input_origin,
                    ),
                )
                if controller is not None and proposal.decision_authorship == "CHARACTER_POLICY":
                    persist_controller(cursor, advanced(controller))
                self._insert_event(cursor, event)
                if result.population_bindings:
                    from population.postgres import PostgresPopulationRepository

                    PostgresPopulationRepository.apply_bindings(
                        cursor, proposal, result, event.event_id
                    )
                if evidence is not None and result.accepted and self.evidence_persister is not None:
                    self.evidence_persister(cursor, event.event_id, evidence)
                self._insert_perceptions(cursor, materialized.perceptions)
                cursor.execute(
                    """
                    INSERT INTO sim.outbox (event_id, topic, payload)
                    VALUES (%s, %s, %s::jsonb)
                    """,
                    (
                        str(event.event_id),
                        f"world.{event.world_id}.branch.{event.branch_id}",
                        json.dumps(
                            {
                                "event": event.model_dump(mode="json"),
                                "perceptions": [
                                    grant.model_dump(mode="json")
                                    for grant in materialized.perceptions
                                ],
                            },
                            default=str,
                        ),
                    ),
                )
                if kind is BranchKind.CANONICAL and proposal.command_type.startswith(
                    "tabletop.clock."
                ):
                    from domains.tabletop.world_time import read_clock

                    replace_clock_work(
                        cursor, proposal, read_clock(state) if run["run_kind"] == "LIVE" else None
                    )
                return CommandReceipt(
                    result=result,
                    event=event,
                    state_hash=state_hash,
                    perceptions=materialized.perceptions,
                    committed_revision=next_version,
                )

    @staticmethod
    def _apply_controller_mutations(
        cursor: Any, proposal: CommandProposal, result: CommandResult
    ) -> None:
        for mutation in result.controller_mutations:
            if mutation.controller_actor_id is not None:
                cursor.execute(
                    "SELECT 1 FROM sim.actors a WHERE a.id=%s AND a.is_active AND EXISTS "
                    "(SELECT 1 FROM sim.actor_capabilities c WHERE c.world_id=%s "
                    "AND c.actor_id=a.id AND c.capability='entity.act')",
                    (str(mutation.controller_actor_id), str(proposal.world_id)),
                )
                if cursor.fetchone() is None:
                    raise ValueError("controller lacks active authority in this world")
            cursor.execute(
                "UPDATE sim.entities SET controller_actor_id=%s "
                "WHERE (world_id,branch_id,id)=(%s,%s,%s)",
                (
                    str(mutation.controller_actor_id) if mutation.controller_actor_id else None,
                    str(proposal.world_id),
                    str(proposal.branch_id),
                    str(mutation.entity_id),
                ),
            )
            if cursor.rowcount != 1:
                raise ValueError("controlled body is unavailable in this world and branch")
            cursor.execute(
                "SELECT payload FROM cognition.controller_assignments "
                "WHERE (world_id,branch_id,entity_id)=(%s,%s,%s) FOR UPDATE",
                (str(proposal.world_id), str(proposal.branch_id), str(mutation.entity_id)),
            )
            for row in cursor.fetchall():
                state = reassigned(
                    ControllerState.model_validate(row["payload"]), mutation.controller_actor_id
                )
                persist_controller(cursor, state)

    @staticmethod
    def _apply_entity_mutations(
        cursor: Any, proposal: CommandProposal, result: CommandResult
    ) -> None:
        for mutation in result.entity_mutations:
            if mutation.operation != "CREATE":
                raise ValueError(f"Unsupported entity mutation: {mutation.operation}")
            cursor.execute(
                """
                INSERT INTO sim.entities (
                  id, world_id, branch_id, entity_type, name,
                  public_state, secret_state, controller_actor_id
                ) VALUES (%s,%s,%s,%s,%s,%s::jsonb,%s::jsonb,%s)
                """,
                (
                    str(mutation.entity_id),
                    str(proposal.world_id),
                    str(proposal.branch_id),
                    mutation.entity_type,
                    mutation.name,
                    json.dumps(mutation.public_state, default=str),
                    json.dumps(mutation.secret_state, default=str),
                    str(mutation.controller_actor_id) if mutation.controller_actor_id else None,
                ),
            )

    def _load_receipt(self, proposal: CommandProposal) -> CommandReceipt | None:
        with transaction(actor_id=proposal.actor_id, dsn=self.dsn) as connection:
            with connection.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cursor:
                return self._load_receipt_with_cursor(cursor, proposal)

    @staticmethod
    def _load_receipt_with_cursor(cursor: Any, proposal: CommandProposal) -> CommandReceipt | None:
        cursor.execute(
            """
            SELECT c.result, c.resulting_state_hash, e.*,
                   (to_jsonb(c)->>'committed_revision')::bigint AS committed_revision,
                   e.observed_by::text[] AS observed_by,
                   e.visible_to::text[] AS visible_to
            FROM sim.command_log c
            JOIN sim.events e
              ON e.run_id = c.run_id
             AND e.actor_id = c.actor_id
             AND e.idempotency_key = c.idempotency_key
            WHERE c.run_id = %s AND c.actor_id = %s
              AND c.idempotency_key = %s
            """,
            (
                str(proposal.run_id),
                str(proposal.actor_id),
                proposal.idempotency_key,
            ),
        )
        row = cursor.fetchone()
        if row is None:
            return None
        result = CommandResult.model_validate(row["result"])
        event_fields = set(EventEnvelopeV2.model_fields)
        event_payload = {key: row[key] for key in event_fields if key in row}
        event_payload["observed_by"] = tuple(row["observed_by"] or ())
        event_payload["visible_to"] = tuple(row["visible_to"] or ())
        event_payload["domain_tags"] = tuple(row["domain_tags"] or ())
        return CommandReceipt(
            result=result,
            event=EventEnvelopeV2.model_validate(event_payload),
            state_hash=str(row["resulting_state_hash"]),
            committed_revision=row["committed_revision"],
            perceptions=PostgresCommandRepository._load_perceptions_with_cursor(
                cursor, uuid.UUID(str(row["event_id"]))
            ),
        )

    @staticmethod
    def _load_perceptions_with_cursor(
        cursor: Any, event_id: uuid.UUID
    ) -> tuple[PerceptionGrant, ...]:
        cursor.execute(
            """
            SELECT event_id, world_id, branch_id, observer_entity_id,
                   controller_actor_id, modalities, outcome, confidence,
                   allowed_payload_fields, hidden_payload_fields,
                   payload_overrides, reason_codes, resolver_version,
                   spatial_context_hash
            FROM sim.event_perceptions
            WHERE event_id=%s
            ORDER BY observer_entity_id
            """,
            (str(event_id),),
        )
        return tuple(PerceptionGrant.model_validate(dict(row)) for row in cursor.fetchall())

    @staticmethod
    def _insert_event(cursor: Any, event: EventEnvelopeV2) -> None:
        cursor.execute(
            """
            INSERT INTO sim.events (
              event_id, event_version, contract_version, world_id, branch_id,
              run_id, interaction_id, actor_id, embodied_entity_id, event_type,
              payload, observed_by, visible_to, parent_event_id, correlation_id,
              causation_id, domain_tags, idempotency_key, persona_version,
              policy_version, prompt_contract_version, model_version, seed,
              decision_trace_id, created_at
            ) VALUES (
              %s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb,%s::uuid[],%s::uuid[],
              %s,%s,%s,%s::text[],%s,%s,%s,%s,%s,%s,%s,%s
            )
            """,
            (
                str(event.event_id),
                event.event_version,
                event.contract_version,
                str(event.world_id),
                str(event.branch_id),
                str(event.run_id),
                str(event.interaction_id) if event.interaction_id else None,
                str(event.actor_id),
                str(event.embodied_entity_id) if event.embodied_entity_id else None,
                event.event_type,
                json.dumps(event.payload, default=str),
                [str(value) for value in event.observed_by],
                [str(value) for value in event.visible_to],
                str(event.parent_event_id) if event.parent_event_id else None,
                str(event.correlation_id),
                str(event.causation_id) if event.causation_id else None,
                list(event.domain_tags),
                event.idempotency_key,
                event.persona_version,
                event.policy_version,
                event.prompt_contract_version,
                event.model_version,
                event.seed,
                str(event.decision_trace_id) if event.decision_trace_id else None,
                event.created_at,
            ),
        )

    @staticmethod
    def _insert_perceptions(cursor: Any, perceptions: tuple[PerceptionGrant, ...]) -> None:
        for grant in perceptions:
            cursor.execute(
                """
                INSERT INTO sim.event_perceptions (
                  event_id, world_id, branch_id, observer_entity_id,
                  controller_actor_id, modalities, outcome, confidence,
                  allowed_payload_fields, hidden_payload_fields,
                  payload_overrides, reason_codes, resolver_version,
                  spatial_context_hash
                ) VALUES (
                  %s,%s,%s,%s,%s,%s::text[],%s,%s,%s::text[],%s::text[],
                  %s::jsonb,%s::text[],%s,%s
                )
                """,
                (
                    str(grant.event_id),
                    str(grant.world_id),
                    str(grant.branch_id),
                    str(grant.observer_entity_id),
                    str(grant.controller_actor_id) if grant.controller_actor_id else None,
                    [item.value for item in grant.modalities],
                    grant.outcome.value,
                    grant.confidence,
                    list(grant.allowed_payload_fields)
                    if grant.allowed_payload_fields is not None
                    else None,
                    list(grant.hidden_payload_fields),
                    json.dumps(grant.payload_overrides, default=str),
                    list(grant.reason_codes),
                    grant.resolver_version,
                    grant.spatial_context_hash,
                ),
            )
