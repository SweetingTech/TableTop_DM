"""Private operator instructions, ordered steps and authoritative receipts."""

from __future__ import annotations

import uuid
from typing import Annotated, Any, Literal, Protocol, Self

from pydantic import AwareDatetime, Field, JsonValue, StringConstraints, model_validator

from domains.tabletop.campaign.operator.tools import EmptyRequest, ToolReceipt
from domains.tabletop.campaign.operator.verification import WorldVerificationRequest
from kernel.reference_library import Citation

TaskStatus = Literal["QUEUED", "RUNNING", "COMPLETED", "FAILED", "BLOCKED", "CANCELLED"]
PlanningReservation = Literal["RESERVED", "EXHAUSTED", "ALREADY_RESERVED", "STALE_TIMELINE"]
PlanningIssue = Literal[
    "provider_busy",
    "provider_context_limit",
    "provider_deadline",
    "provider_invalid_response",
    "provider_unavailable",
    "provider_worker_unavailable",
    "invalid_plan",
]
DELEGATE_TOOL = "task.delegate"


class TaskLeaseLost(ValueError):
    """The task lease no longer authorizes the worker to make progress."""


class TaskStep(EmptyRequest):
    tool: Annotated[str, StringConstraints(min_length=1, max_length=100)]
    parameters: dict[str, JsonValue] = Field(default_factory=dict)
    body_id: uuid.UUID | None = None
    branch: Literal["ACTIVE", "ORIGINAL"] = "ACTIVE"


class DelegationRequest(EmptyRequest):
    instruction: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)
    ]
    steps: tuple[TaskStep, ...] = Field(min_length=1, max_length=8)

    @model_validator(mode="after")
    def fixed_scope(self) -> Self:
        if any(
            step.branch != "ACTIVE"
            or step.tool == DELEGATE_TOOL
            or step.tool.startswith(("checkpoint.", "revision."))
            for step in self.steps
        ):
            raise ValueError("delegated steps must stay within their assigned branch")
        return self


class TaskRequest(EmptyRequest):
    instruction: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)
    ]
    idempotency_key: Annotated[str, StringConstraints(min_length=1, max_length=200)]
    branch_id: uuid.UUID
    run_id: uuid.UUID
    steps: Annotated[tuple[TaskStep, ...], Field(min_length=1, max_length=32)] | None = None
    outcome: WorldVerificationRequest | None = Field(default=None, exclude_if=lambda v: v is None)
    depends_on: tuple[uuid.UUID, ...] = Field(default=(), max_length=16)

    @model_validator(mode="after")
    def distinct_dependencies(self) -> Self:
        if len(set(self.depends_on)) != len(self.depends_on):
            raise ValueError("task dependencies must be distinct")
        return self


class VerifiedStep(EmptyRequest):
    number: int = Field(ge=1)
    receipt: ToolReceipt
    verification: Literal[
        "COMMITTED_EVENT", "AUTHORITATIVE_READ", "SERVICE_RECEIPT", "DELEGATED_TASK"
    ]


class PlannedTask(EmptyRequest):
    steps: tuple[TaskStep, ...] = Field(min_length=1, max_length=32)
    provider_version: str
    prompt_version: str
    source_state_hash: str
    seed: int
    outcome: WorldVerificationRequest | None = None
    reference_sources: tuple[Citation, ...] = Field(default=(), exclude_if=lambda value: not value)


ReplanReason = Literal["target_unavailable", "condition_unmet"]


class SupersededPlan(EmptyRequest):
    reason: ReplanReason
    failed_step: TaskStep
    number: int = Field(ge=1)
    plan: PlannedTask
    check: ToolReceipt | None = None


class Clarification(EmptyRequest):
    question: str
    answer: str
    revision: int
    outcome: WorldVerificationRequest | None = Field(default=None, exclude_if=lambda v: v is None)


class ClarificationRequest(EmptyRequest):
    expected_revision: int = Field(ge=0)
    answer: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]
    outcome: WorldVerificationRequest | None = None


class TaskProgress(EmptyRequest):
    active_branch_id: uuid.UUID
    active_run_id: uuid.UUID
    receipts: tuple[VerifiedStep, ...] = ()
    attempts: int = Field(default=0, ge=0)
    failure: str | None = None
    failed_step: int | None = Field(default=None, ge=1)
    last_receipt: ToolReceipt | None = None
    plan: PlannedTask | None = None
    superseded_plans: tuple[SupersededPlan, ...] = Field(
        default=(), exclude_if=lambda value: not value
    )
    replan_pending: bool = Field(default=False, exclude_if=lambda value: not value)
    planning_retries: int = Field(default=0, ge=0, exclude_if=lambda value: value == 0)
    planning_issue: PlanningIssue | None = Field(
        default=None, exclude_if=lambda value: value is None
    )
    question: str | None = None
    clarifications: tuple[Clarification, ...] = ()


class OperatorTask(EmptyRequest):
    task_id: uuid.UUID
    world_id: uuid.UUID
    branch_id: uuid.UUID
    run_id: uuid.UUID
    requester_actor_id: uuid.UUID
    operator_actor_id: uuid.UUID
    parent_task_id: uuid.UUID | None = None
    delegated_step: int | None = None
    request: TaskRequest
    progress: TaskProgress
    status: TaskStatus
    revision: int
    cancel_requested: bool
    created_at: AwareDatetime
    updated_at: AwareDatetime


class TaskLease(EmptyRequest):
    task: OperatorTask
    token: uuid.UUID = Field(repr=False)


class TaskQueue(Protocol):
    def claim(self, world: uuid.UUID, actor: uuid.UUID) -> TaskLease | None: ...

    def require_lease(self, lease: TaskLease) -> None: ...

    def guard_command(self, lease: TaskLease, cursor: Any) -> None: ...

    def reserve_planning_call(self, lease: TaskLease, limit: int) -> PlanningReservation: ...

    def delegate(self, lease: TaskLease, step: int, request: DelegationRequest) -> OperatorTask: ...

    def finish(
        self,
        lease: TaskLease,
        progress: TaskProgress,
        status: TaskStatus,
        *,
        delay_seconds: int = 0,
    ) -> OperatorTask: ...
