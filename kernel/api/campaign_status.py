"""World-manager diagnostics for runtime progress, separate from HTTP readiness."""

from __future__ import annotations

import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Literal

from flask import Flask, jsonify
from psycopg2.extras import RealDictCursor
from pydantic import AwareDatetime, BaseModel

from domains.tabletop.campaign.operator.tools import INSPECT_AUTHORITY
from domains.tabletop.world_time import Clock, read_clock
from kernel.application import SimulationApplication
from kernel.contracts import ActorKind, RunKind
from kernel.database import transaction
from kernel.errors import AuthorizationDenied
from kernel.worker_status import WORKERS, WorkerStatus, WorkerStatusStore

ClockPhase = Literal[
    "UNCONFIGURED", "PAUSED", "CHECKPOINT_HOLD", "INACTIVE_RUN", "OVERDUE", "SCHEDULED"
]
ModelAvailability = Literal["UNCONFIGURED", "UNKNOWN", "AVAILABLE", "UNAVAILABLE"]


class DueStatus(BaseModel):
    due_at: AwareDatetime
    available_at: AwareDatetime
    lease_until: AwareDatetime | None
    attempts: int


class CampaignQueueStatus(BaseModel):
    checkpoint_hold: bool
    clock_work: DueStatus | None
    projector_pending: int
    oldest_projector_event_at: AwareDatetime | None
    queued_operator_tasks: int
    blocked_operator_tasks: int
    failed_operator_tasks: int
    expired_operator_leases: int


class CampaignStatus(BaseModel):
    world_id: uuid.UUID
    branch_id: uuid.UUID
    continuation_epoch: int
    run_id: uuid.UUID | None
    clock_executor_actor_id: uuid.UUID | None
    clock_seconds: int | None
    clock_step: int | None
    clock_next_due: AwareDatetime | None
    clock_phase: ClockPhase
    projector_lag_seconds: int | None
    queues: CampaignQueueStatus | None
    workers: WorkerStatus
    operator_model: ModelAvailability


def clock_phase(
    clock: Clock | None, run_status: str | None, held: bool, now: datetime
) -> ClockPhase:
    if clock is None:
        return "UNCONFIGURED"
    if held:
        return "CHECKPOINT_HOLD"
    if clock.paused:
        return "PAUSED"
    if run_status not in {"ACTIVE", "RUNNING"}:
        return "INACTIVE_RUN"
    if (now - clock.next_due).total_seconds() > 5:
        return "OVERDUE"
    return "SCHEDULED"


def model_availability(workers: WorkerStatus, now: datetime) -> ModelAvailability:
    operator = workers.pulses["operator-runner"]
    if operator is None:
        return "UNKNOWN"
    if operator.model_configured is False:
        return "UNCONFIGURED"
    observed = operator.model_observation
    if observed is None or (now - observed.observed_at).total_seconds() > 300:
        return "UNKNOWN"
    return "AVAILABLE" if observed.available else "UNAVAILABLE"


def read_queues(
    dsn: str,
    actor: uuid.UUID,
    world: uuid.UUID,
    branch: uuid.UUID,
    clock: Clock | None,
) -> CampaignQueueStatus:
    with transaction(dsn=dsn, actor_id=actor, isolation="REPEATABLE READ") as connection:
        with connection.cursor(cursor_factory=RealDictCursor) as cursor:
            # Recheck the current world-manager grant inside the actor-local transaction.
            cursor.execute("SELECT sim.can_manage_operator_tasks(%s) AS allowed", (str(world),))
            grant = cursor.fetchone()
            if grant is None or not grant["allowed"]:
                raise AuthorizationDenied("campaign status requires a human world manager")
            cursor.execute(
                "SELECT EXISTS(SELECT 1 FROM sim.campaign_checkpoint_holds "
                "WHERE (world_id,branch_id)=(%s,%s) AND released_at IS NULL) AS checkpoint_hold",
                (str(world), str(branch)),
            )
            hold = cursor.fetchone()
            assert hold is not None
            due = None
            if clock is not None and not clock.paused:
                cursor.execute(
                    "SELECT due_at, available_at, lease_until, attempts FROM sim.world_due_work "
                    "WHERE (world_id,branch_id,run_id,epoch,step)=(%s,%s,%s,%s,%s)",
                    (str(world), str(branch), str(clock.run_id), clock.epoch, clock.step),
                )
                row = cursor.fetchone()
                due = DueStatus.model_validate(row) if row is not None else None
            cursor.execute(
                """
                SELECT count(*) AS projector_pending,
                       min(event.created_at) AS oldest_projector_event_at
                FROM sim.outbox work JOIN sim.events event ON event.event_id=work.event_id
                WHERE work.topic=%s AND work.published_at IS NULL
                  AND (event.world_id,event.branch_id)=(%s,%s)
                """,
                (f"world.{world}.branch.{branch}", str(world), str(branch)),
            )
            projector = cursor.fetchone()
            assert projector is not None
            cursor.execute(
                """
                SELECT count(*) FILTER (WHERE status='QUEUED') AS queued_operator_tasks,
                       count(*) FILTER (WHERE status='BLOCKED') AS blocked_operator_tasks,
                       count(*) FILTER (WHERE status='FAILED') AS failed_operator_tasks,
                       count(*) FILTER (WHERE status='RUNNING' AND lease_until < now())
                           AS expired_operator_leases
                FROM sim.campaign_operator_tasks WHERE world_id=%s
                """,
                (str(world),),
            )
            tasks = cursor.fetchone()
            assert tasks is not None
            return CampaignQueueStatus(
                checkpoint_hold=hold["checkpoint_hold"], clock_work=due, **projector, **tasks
            )


def register_campaign_status(
    app: Flask,
    snapshot: Callable[[], SimulationApplication],
    current_actor: Callable[[], uuid.UUID],
    dsn: str | None,
) -> None:
    worker_store = WorkerStatusStore.from_environment(dsn) if dsn else None

    @app.get("/api/v2/worlds/<uuid:world_id>/operator/status")
    def campaign_status(world_id: uuid.UUID):
        actor_id = current_actor()
        source = snapshot()
        actor = source.authority(world_id, actor_id)
        if actor.kind is not ActorKind.HUMAN or not actor.has_capabilities(INSPECT_AUTHORITY):
            raise AuthorizationDenied("campaign status requires a human world manager")
        world = source.worlds[world_id]
        branch = world.canonical_branch_id
        clock = read_clock(source.states.get(branch))
        run = source.runs.get(clock.run_id) if clock is not None else None
        run_status = run.status if run is not None and run.kind == RunKind.LIVE else None
        queues = read_queues(dsn, actor_id, world_id, branch, clock) if dsn else None
        workers = (
            worker_store.read()
            if worker_store is not None
            else WorkerStatus(storage="UNCONFIGURED", pulses=dict.fromkeys(WORKERS))
        )
        now = datetime.now(UTC)
        oldest = queues.oldest_projector_event_at if queues is not None else None
        status = CampaignStatus(
            world_id=world_id,
            branch_id=branch,
            continuation_epoch=world.continuation_epoch,
            run_id=clock.run_id if clock is not None else None,
            clock_executor_actor_id=clock.executor_actor_id if clock is not None else None,
            clock_seconds=clock.seconds if clock is not None else None,
            clock_step=clock.step if clock is not None else None,
            clock_next_due=clock.next_due if clock is not None else None,
            clock_phase=clock_phase(
                clock, run_status, bool(queues and queues.checkpoint_hold), now
            ),
            projector_lag_seconds=max(0, int((now - oldest).total_seconds())) if oldest else None,
            queues=queues,
            workers=workers,
            operator_model=model_availability(workers, now),
        )
        response = jsonify(status.model_dump(mode="json"))
        response.headers["Cache-Control"] = "no-store"
        return response
