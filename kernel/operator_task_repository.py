"""PostgreSQL queue and lease fences for private campaign operator tasks."""

from __future__ import annotations

import uuid
from typing import Any

from psycopg2.extras import RealDictCursor

from domains.tabletop.campaign.operator.principal import principal_id
from domains.tabletop.campaign.operator.tasks import (
    DELEGATE_TOOL,
    Clarification,
    ClarificationRequest,
    DelegationRequest,
    OperatorTask,
    PlanningReservation,
    TaskLease,
    TaskLeaseLost,
    TaskProgress,
    TaskRequest,
    TaskStatus,
)
from kernel.database import transaction
from kernel.state import stable_hash

TASK_COLUMNS = (
    "task_id, world_id, branch_id, run_id, requester_actor_id, operator_actor_id, "
    "parent_task_id, delegated_step, request, progress, status, revision, cancel_requested, "
    "created_at, updated_at"
)


class OperatorTaskConflict(ValueError):
    """A task could not transition under its recorded scope or current lease."""


class PostgresOperatorTasks:
    def __init__(self, dsn: str) -> None:
        self.dsn = dsn

    def existing(
        self, world: uuid.UUID, requester: uuid.UUID, request: TaskRequest
    ) -> OperatorTask | None:
        with transaction(actor_id=requester, dsn=self.dsn) as connection:
            with connection.cursor(cursor_factory=RealDictCursor) as cursor:
                cursor.execute(
                    f"SELECT {TASK_COLUMNS},request_hash FROM sim.campaign_operator_tasks "
                    "WHERE (world_id,requester_actor_id,idempotency_key)=(%s,%s,%s)",
                    (str(world), str(requester), request.idempotency_key),
                )
                row = cursor.fetchone()
                if row is None:
                    return None
                if row.pop("request_hash") != stable_hash(request.model_dump(mode="json")):
                    raise OperatorTaskConflict("task key already has a different instruction")
                return OperatorTask.model_validate(row)

    def create(self, world: uuid.UUID, requester: uuid.UUID, request: TaskRequest) -> OperatorTask:
        task_id = uuid.uuid5(world, f"operator-task:{requester}:{request.idempotency_key}")
        progress = TaskProgress(active_branch_id=request.branch_id, active_run_id=request.run_id)
        digest = stable_hash(request.model_dump(mode="json"))
        scope = (str(world), str(task_id))
        with transaction(actor_id=requester, dsn=self.dsn) as connection:
            with connection.cursor(cursor_factory=RealDictCursor) as cursor:
                cursor.execute(
                    f"""
                    INSERT INTO sim.campaign_operator_tasks
                      (world_id,task_id,branch_id,run_id,requester_actor_id,operator_actor_id,
                       idempotency_key,request_hash,request,progress,status)
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb,%s::jsonb,'QUEUED')
                    ON CONFLICT (world_id,requester_actor_id,idempotency_key) DO NOTHING
                    RETURNING {TASK_COLUMNS}
                    """,
                    (
                        *scope,
                        str(request.branch_id),
                        str(request.run_id),
                        str(requester),
                        str(principal_id(world)),
                        request.idempotency_key,
                        digest,
                        request.model_dump_json(),
                        progress.model_dump_json(),
                    ),
                )
                created = cursor.fetchone()
                if created is None:
                    cursor.execute(
                        f"SELECT {TASK_COLUMNS},request_hash FROM sim.campaign_operator_tasks "
                        "WHERE (world_id,task_id)=(%s,%s)",
                        scope,
                    )
                    existing = cursor.fetchone()
                    if existing is None or existing.pop("request_hash") != digest:
                        raise OperatorTaskConflict("task key already has a different instruction")
                    return OperatorTask.model_validate(existing)
                if request.depends_on:
                    prerequisites = [str(value) for value in request.depends_on]
                    cursor.execute(
                        "SELECT count(*) AS found FROM sim.campaign_operator_tasks "
                        "WHERE world_id=%s AND task_id=ANY(%s::uuid[]) AND task_id<>%s",
                        (str(world), prerequisites, str(task_id)),
                    )
                    count = cursor.fetchone()
                    if count is None or count["found"] != len(prerequisites):
                        raise ValueError("task prerequisites must already exist in this world")
                    cursor.executemany(
                        """
                        INSERT INTO sim.campaign_operator_task_dependencies
                          (world_id,task_id,prerequisite_id) VALUES (%s,%s,%s)
                        """,
                        [(*scope, value) for value in prerequisites],
                    )
                return OperatorTask.model_validate(created)

    def read(self, world: uuid.UUID, actor: uuid.UUID, task_id: uuid.UUID) -> OperatorTask:
        with transaction(actor_id=actor, dsn=self.dsn) as connection:
            with connection.cursor(cursor_factory=RealDictCursor) as cursor:
                cursor.execute(
                    f"SELECT {TASK_COLUMNS} FROM sim.campaign_operator_tasks "
                    "WHERE (world_id,task_id)=(%s,%s)",
                    (str(world), str(task_id)),
                )
                row = cursor.fetchone()
                if row is None:
                    raise KeyError(task_id)
                return OperatorTask.model_validate(row)

    def delegate(self, lease: TaskLease, step: int, request: DelegationRequest) -> OperatorTask:
        parent = lease.task
        plan = parent.progress.plan
        steps = plan.steps if plan is not None else parent.request.steps
        if (
            step != len(parent.progress.receipts) + 1
            or not steps
            or step > len(steps)
            or steps[step - 1].tool != DELEGATE_TOOL
            or DelegationRequest.model_validate(steps[step - 1].parameters) != request
        ):
            raise OperatorTaskConflict("delegation must match the current recorded task step")
        scope = (str(parent.world_id), str(parent.task_id))
        child_id = uuid.uuid5(parent.task_id, f"delegate:{step}")
        body = TaskRequest(
            instruction=request.instruction,
            idempotency_key=f"operator-delegation:{child_id}",
            branch_id=parent.progress.active_branch_id,
            run_id=parent.progress.active_run_id,
            steps=request.steps,
        )
        progress = TaskProgress(active_branch_id=body.branch_id, active_run_id=body.run_id)
        digest = stable_hash(body.model_dump(mode="json"))
        with transaction(actor_id=parent.operator_actor_id, dsn=self.dsn) as connection:
            with connection.cursor(cursor_factory=RealDictCursor) as cursor:
                cursor.execute(
                    """
                    SELECT 1 FROM sim.campaign_operator_tasks
                    WHERE (world_id,task_id,lease_token)=(%s,%s,%s)
                      AND status='RUNNING' AND lease_until>clock_timestamp()
                      AND parent_task_id IS NULL AND NOT cancel_requested
                    FOR UPDATE
                    """,
                    (*scope, str(lease.token)),
                )
                if cursor.fetchone() is None:
                    raise TaskLeaseLost("the delegation has no current parent lease")
                cursor.execute(
                    f"""
                    INSERT INTO sim.campaign_operator_tasks
                      (task_id,world_id,branch_id,run_id,requester_actor_id,operator_actor_id,
                       idempotency_key,request_hash,request,progress,status,parent_task_id,
                       delegated_step)
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb,%s::jsonb,'QUEUED',%s,%s)
                    ON CONFLICT (world_id,parent_task_id,delegated_step) DO NOTHING
                    RETURNING {TASK_COLUMNS}
                    """,
                    (
                        str(child_id),
                        scope[0],
                        str(body.branch_id),
                        str(body.run_id),
                        str(parent.requester_actor_id),
                        str(parent.operator_actor_id),
                        body.idempotency_key,
                        digest,
                        body.model_dump_json(),
                        progress.model_dump_json(),
                        scope[1],
                        step,
                    ),
                )
                row = cursor.fetchone()
                if row is None:
                    cursor.execute(
                        f"SELECT {TASK_COLUMNS}, request_hash FROM sim.campaign_operator_tasks "
                        "WHERE (world_id,parent_task_id,delegated_step)=(%s,%s,%s)",
                        (*scope, step),
                    )
                    row = cursor.fetchone()
                    if row is None or row.pop("request_hash") != digest:
                        raise OperatorTaskConflict("delegated step already has a different task")
                return OperatorTask.model_validate(row)

    def list(
        self, world: uuid.UUID, actor: uuid.UUID, *, limit: int = 30
    ) -> tuple[OperatorTask, ...]:
        with transaction(actor_id=actor, dsn=self.dsn) as connection:
            with connection.cursor(cursor_factory=RealDictCursor) as cursor:
                cursor.execute(
                    f"SELECT {TASK_COLUMNS} FROM sim.campaign_operator_tasks WHERE world_id=%s "
                    "ORDER BY created_at DESC,task_id LIMIT %s",
                    (str(world), limit),
                )
                return tuple(OperatorTask.model_validate(row) for row in cursor)

    def claim(self, world: uuid.UUID, actor: uuid.UUID) -> TaskLease | None:
        token = uuid.uuid4()
        with transaction(actor_id=actor, dsn=self.dsn) as connection:
            with connection.cursor(cursor_factory=RealDictCursor) as cursor:
                cursor.execute(
                    """
                    SELECT work.task_id
                    FROM sim.campaign_operator_tasks work
                    WHERE (work.world_id,work.operator_actor_id)=(%s,%s)
                      AND work.available_at <= clock_timestamp()
                      AND (work.status='QUEUED'
                           OR (work.status='RUNNING' AND work.lease_until<=clock_timestamp()))
                      AND NOT EXISTS (
                        SELECT 1 FROM sim.campaign_operator_task_dependencies dependency
                        JOIN sim.campaign_operator_tasks prerequisite
                          ON (prerequisite.world_id,prerequisite.task_id)=
                             (dependency.world_id,dependency.prerequisite_id)
                        WHERE (dependency.world_id,dependency.task_id)=(work.world_id,work.task_id)
                          AND prerequisite.status<>'COMPLETED'
                      )
                      AND (work.parent_task_id IS NULL OR work.cancel_requested OR EXISTS (
                        SELECT 1 FROM sim.campaign_operator_tasks parent
                        WHERE (parent.world_id,parent.task_id)=(work.world_id,work.parent_task_id)
                          AND NOT parent.cancel_requested AND parent.status IN ('QUEUED','RUNNING')
                      ))
                    ORDER BY work.available_at,work.created_at,work.task_id
                    LIMIT 1
                    FOR UPDATE OF work SKIP LOCKED
                    """,
                    (str(world), str(actor)),
                )
                candidate = cursor.fetchone()
                if candidate is None:
                    return None
                cursor.execute(
                    f"""
                    UPDATE sim.campaign_operator_tasks
                    SET status='RUNNING',lease_token=%s,
                        lease_until=clock_timestamp()+interval '60 seconds',
                        revision=revision+1,updated_at=clock_timestamp()
                    WHERE (world_id,task_id)=(%s,%s)
                    RETURNING {TASK_COLUMNS}
                    """,
                    (str(token), str(world), candidate["task_id"]),
                )
                return TaskLease(task=OperatorTask.model_validate(cursor.fetchone()), token=token)

    def finish(
        self,
        lease: TaskLease,
        progress: TaskProgress,
        status: TaskStatus,
        *,
        delay_seconds: int = 0,
    ) -> OperatorTask:
        task = lease.task
        with transaction(actor_id=task.operator_actor_id, dsn=self.dsn) as connection:
            with connection.cursor(cursor_factory=RealDictCursor) as cursor:
                cursor.execute(
                    f"""
                    UPDATE sim.campaign_operator_tasks
                    SET status=CASE WHEN cancel_requested THEN 'CANCELLED' ELSE %s END,
                        progress=%s::jsonb,lease_token=NULL,lease_until=NULL,
                        available_at=clock_timestamp()+make_interval(secs=>%s),
                        revision=revision+1,updated_at=clock_timestamp()
                    WHERE (world_id,task_id,lease_token)=(%s,%s,%s)
                      AND status='RUNNING' AND lease_until>clock_timestamp()
                    RETURNING {TASK_COLUMNS}
                    """,
                    (
                        status,
                        progress.model_dump_json(),
                        delay_seconds,
                        str(task.world_id),
                        str(task.task_id),
                        str(lease.token),
                    ),
                )
                row = cursor.fetchone()
                if row is None:
                    raise TaskLeaseLost("operator task lease expired or grant changed")
                return OperatorTask.model_validate(row)

    def require_lease(self, lease: TaskLease) -> None:
        task = lease.task
        with transaction(actor_id=task.operator_actor_id, dsn=self.dsn) as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT 1 FROM sim.campaign_operator_tasks
                    WHERE (world_id,task_id,operator_actor_id,lease_token)=(%s,%s,%s,%s)
                      AND status='RUNNING' AND lease_until>clock_timestamp()
                      AND (parent_task_id IS NULL OR NOT cancel_requested)
                    """,
                    tuple(
                        map(str, (task.world_id, task.task_id, task.operator_actor_id, lease.token))
                    ),
                )
                if cursor.fetchone() is None:
                    raise TaskLeaseLost("operator task lease expired or grant changed")

    def guard_command(self, lease: TaskLease, cursor: Any) -> None:
        task = lease.task
        # Hold the task row until the kernel commits or rolls back this command.
        # Expired workers cannot be replaced while their mutations are in flight.
        cursor.execute(
            """
            SELECT 1 FROM sim.campaign_operator_tasks
            WHERE (world_id,task_id,operator_actor_id,revision,lease_token)=(%s,%s,%s,%s,%s)
              AND status='RUNNING' AND lease_until>clock_timestamp() AND NOT cancel_requested
            FOR UPDATE
            """,
            (
                str(task.world_id),
                str(task.task_id),
                str(task.operator_actor_id),
                task.revision,
                str(lease.token),
            ),
        )
        if cursor.fetchone() is None:
            raise TaskLeaseLost("operator task no longer authorizes a command commit")

    def reserve_planning_call(self, lease: TaskLease, limit: int) -> PlanningReservation:
        task = lease.task
        scope = tuple(
            map(str, (task.world_id, task.progress.active_branch_id, task.progress.active_run_id))
        )
        lease_key = (scope[0], str(task.task_id), task.revision)
        with transaction(actor_id=task.operator_actor_id, dsn=self.dsn) as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT 1 FROM sim.campaign_operator_tasks
                    WHERE (world_id,task_id,revision,lease_token)=(%s,%s,%s,%s)
                      AND operator_actor_id=%s AND status='RUNNING'
                      AND lease_until>clock_timestamp() AND NOT cancel_requested
                      AND progress->>'active_branch_id'=%s AND progress->>'active_run_id'=%s
                    FOR UPDATE
                    """,
                    (*lease_key, str(lease.token), str(task.operator_actor_id), *scope[1:]),
                )
                if cursor.fetchone() is None:
                    raise TaskLeaseLost("operator task lease expired or grant changed")
                cursor.execute(
                    "SELECT pg_advisory_xact_lock(hashtextextended(%s,0))",
                    ("ttdm:operator-planning:" + ":".join(scope),),
                )
                cursor.execute(
                    "SELECT 1 FROM sim.campaign_planning_reservations "
                    "WHERE (world_id,task_id,lease_revision)=(%s,%s,%s)",
                    lease_key,
                )
                if cursor.fetchone() is not None:
                    return "ALREADY_RESERVED"
                cursor.execute(
                    """
                    WITH active_run AS (
                        SELECT run.world_id,run.branch_id,run.id
                        FROM sim.campaign_continuations timeline
                        JOIN sim.runs run ON (run.world_id,run.branch_id)=
                                             (timeline.world_id,timeline.branch_id)
                        WHERE (run.world_id,run.branch_id,run.id)=(%s,%s,%s)
                          AND run.run_kind='LIVE'
                    ), candidate AS (
                        SELECT coalesce(max(slot),0)+1 AS slot
                        FROM sim.campaign_planning_reservations
                        WHERE (world_id,branch_id,run_id)=(%s,%s,%s)
                    ), reserved AS (
                        INSERT INTO sim.campaign_planning_reservations
                            (world_id,branch_id,run_id,operator_actor_id,task_id,lease_revision,slot)
                        SELECT active_run.world_id,active_run.branch_id,active_run.id,
                               %s,%s,%s,candidate.slot
                        FROM active_run CROSS JOIN candidate WHERE candidate.slot <= %s
                        RETURNING slot
                    )
                    SELECT EXISTS(SELECT 1 FROM active_run), EXISTS(SELECT 1 FROM reserved)
                    """,
                    (
                        *scope,
                        *scope,
                        str(task.operator_actor_id),
                        str(task.task_id),
                        task.revision,
                        limit,
                    ),
                )
                result = cursor.fetchone()
                assert result is not None
                active_run, reserved = result
                if not active_run:
                    return "STALE_TIMELINE"
                return "RESERVED" if reserved else "EXHAUSTED"

    def cancel(self, world: uuid.UUID, actor: uuid.UUID, task_id: uuid.UUID) -> OperatorTask:
        with transaction(actor_id=actor, dsn=self.dsn) as connection:
            with connection.cursor(cursor_factory=RealDictCursor) as cursor:
                cursor.execute(
                    f"""
                    UPDATE sim.campaign_operator_tasks
                    SET cancel_requested=true,
                        status=CASE WHEN status='RUNNING' THEN status ELSE 'CANCELLED' END,
                        revision=revision+1,updated_at=clock_timestamp()
                    WHERE (world_id,task_id)=(%s,%s)
                      AND status IN ('QUEUED','RUNNING','BLOCKED','FAILED') AND NOT cancel_requested
                    RETURNING {TASK_COLUMNS}
                    """,
                    (str(world), str(task_id)),
                )
                row = cursor.fetchone()
                if row is not None:
                    cursor.execute(
                        """
                        UPDATE sim.campaign_operator_tasks
                        SET cancel_requested=true,
                            status=CASE WHEN status='RUNNING' THEN status ELSE 'CANCELLED' END,
                            revision=revision+1,updated_at=clock_timestamp()
                        WHERE (world_id,parent_task_id)=(%s,%s)
                          AND status IN ('QUEUED','RUNNING','BLOCKED','FAILED')
                          AND NOT cancel_requested
                        """,
                        (str(world), str(task_id)),
                    )
        return (
            OperatorTask.model_validate(row)
            if row is not None
            else self.read(world, actor, task_id)
        )

    def retry(self, world: uuid.UUID, actor: uuid.UUID, task_id: uuid.UUID) -> OperatorTask:
        with transaction(actor_id=actor, dsn=self.dsn) as connection:
            with connection.cursor(cursor_factory=RealDictCursor) as cursor:
                cursor.execute(
                    f"""
                    UPDATE sim.campaign_operator_tasks
                    SET status='QUEUED',
                        progress=progress ||
                            '{{"attempts":0,"failure":null,"failed_step":null}}'::jsonb,
                        available_at=clock_timestamp(),revision=revision+1,
                        updated_at=clock_timestamp()
                    WHERE (world_id,task_id)=(%s,%s)
                      AND status IN ('FAILED','BLOCKED') AND NOT cancel_requested
                      AND progress->>'question' IS NULL
                    RETURNING {TASK_COLUMNS}
                    """,
                    (str(world), str(task_id)),
                )
                row = cursor.fetchone()
        if row is None:
            current = self.read(world, actor, task_id)
            if current.status != "QUEUED":
                raise OperatorTaskConflict("only a failed or blocked task can be retried")
            return current
        return OperatorTask.model_validate(row)

    def clarify(
        self, world: uuid.UUID, actor: uuid.UUID, task_id: uuid.UUID, request: ClarificationRequest
    ) -> OperatorTask:
        scope = (str(world), str(task_id))
        with transaction(actor_id=actor, dsn=self.dsn) as connection:
            with connection.cursor(cursor_factory=RealDictCursor) as cursor:
                cursor.execute(
                    f"SELECT {TASK_COLUMNS} FROM sim.campaign_operator_tasks "
                    "WHERE (world_id,task_id)=(%s,%s) FOR UPDATE",
                    scope,
                )
                row = cursor.fetchone()
                if row is None:
                    raise KeyError(task_id)
                task = OperatorTask.model_validate(row)
                progress = task.progress
                if any(
                    item.revision == request.expected_revision
                    and item.answer == request.answer
                    and item.outcome == request.outcome
                    for item in progress.clarifications
                ):
                    return task
                if (
                    task.status != "BLOCKED"
                    or task.revision != request.expected_revision
                    or progress.question is None
                    or task.cancel_requested
                ):
                    raise OperatorTaskConflict(
                        "operator task has no matching clarification request"
                    )
                if progress.failure == "outcome_required" and request.outcome is None:
                    raise OperatorTaskConflict("operator task requires typed outcome conditions")
                answer = Clarification(
                    question=progress.question,
                    answer=request.answer,
                    revision=task.revision,
                    outcome=request.outcome,
                )
                clarified = progress.model_copy(
                    update={
                        "clarifications": (*progress.clarifications, answer),
                        "failure": None,
                        "question": None,
                    }
                )
                cursor.execute(
                    f"""
                    UPDATE sim.campaign_operator_tasks
                    SET status='QUEUED',progress=%s::jsonb,available_at=clock_timestamp(),
                        revision=revision+1,updated_at=clock_timestamp()
                    WHERE (world_id,task_id)=(%s,%s) RETURNING {TASK_COLUMNS}
                    """,
                    (clarified.model_dump_json(), *scope),
                )
                return OperatorTask.model_validate(cursor.fetchone())
