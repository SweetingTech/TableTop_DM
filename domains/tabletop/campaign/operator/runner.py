"""Advance one durable operator step under its world grant and fenced lease."""

from __future__ import annotations

import os
import time
import uuid
from collections.abc import Callable
from functools import partial

from pydantic import BaseModel, Field, ValidationError

from domains.tabletop.campaign.operator.adjudication import LiveAdjudicator
from domains.tabletop.campaign.operator.planning import (
    OPERATOR_PROMPT_VERSION,
    OPERATOR_QUEST_PROMPT_VERSION,
    OPERATOR_REFERENCE_PROMPT_VERSION,
    OPERATOR_REPAIR_PROMPT_VERSION,
    OPERATOR_SUFFIX_PROMPT_VERSION,
    READ_ONLY_TOOLS,
    OperatorPlanningProvider,
    RecoverablePlanningFailure,
    declared_outcome,
    plan_outcome,
    prepare_planning,
    read_only_instruction,
    required_rivals,
    task_inventory,
    validate_task_steps,
    validated_plan,
)
from domains.tabletop.campaign.operator.principal import OPERATE, principal_id
from domains.tabletop.campaign.operator.quest_routes import (
    QUEST_OUTCOME_QUESTION,
    QuestOutcomeRequired,
)
from domains.tabletop.campaign.operator.tasks import (
    DELEGATE_TOOL,
    DelegationRequest,
    OperatorTask,
    PlannedTask,
    PlanningIssue,
    ReplanReason,
    SupersededPlan,
    TaskLease,
    TaskLeaseLost,
    TaskProgress,
    TaskQueue,
    TaskStatus,
    TaskStep,
    VerifiedStep,
)
from domains.tabletop.campaign.operator.tools import (
    COMMAND_TOOLS,
    CampaignOperatorTools,
    ToolInvocation,
    ToolReceipt,
    ToolScope,
)
from domains.tabletop.campaign.operator.verification import WorldVerificationRequest
from kernel.errors import (
    ActionTargetUnavailable,
    AuthorizationDenied,
    BodyActionPending,
    KernelError,
)
from kernel.event_factory import stable_event_id
from kernel.reference_library import ReferenceLibrary
from kernel.scheduling import next_world_visits
from kernel.state import stable_hash
from kernel.worker_status import WorkerHeartbeat

MAX_PENDING_POLLS = 120
MAX_PLANNING_RETRIES = 2
MAX_PLAN_REPLACEMENTS = 2
OUTCOME_QUESTION = "Which authoritative world conditions should confirm this instruction is done?"


class OperatorRunLimits(BaseModel):
    planning_calls_per_run: int = Field(default=1000, ge=1, le=10000)
    verification_polls: int = Field(default=3600, ge=1, le=86400)

    @classmethod
    def from_environment(cls) -> OperatorRunLimits:
        return cls.model_validate(
            {
                "planning_calls_per_run": os.environ.get(
                    "TTDM_OPERATOR_MAX_PLANNING_CALLS_PER_RUN", "1000"
                ),
                "verification_polls": os.environ.get(
                    "TTDM_OPERATOR_MAX_VERIFICATION_POLLS", "3600"
                ),
            }
        )


def invocation(task: OperatorTask, step: TaskStep, number: int) -> tuple[ToolScope, ToolInvocation]:
    if step.branch == "ORIGINAL":
        branch_id, run_id = task.branch_id, task.run_id
    else:
        branch_id, run_id = task.progress.active_branch_id, task.progress.active_run_id
    replacement = max(
        (
            index
            for index, plan in enumerate(task.progress.superseded_plans, 1)
            if plan.number <= number
        ),
        default=0,
    )
    key = f"operator-task:{task.task_id}:{number}"
    if replacement:
        key += f":replacement:{replacement}"
    return ToolScope(task.world_id, branch_id, task.operator_actor_id), ToolInvocation(
        idempotency_key=key,
        run_id=run_id if step.tool in COMMAND_TOOLS else None,
        body_id=step.body_id,
        parameters=step.parameters,
    )


def completion_steps(
    steps: tuple[TaskStep, ...], outcome: WorldVerificationRequest | None
) -> tuple[TaskStep, ...]:
    if outcome is None:
        return steps
    terminal = steps[-1]
    if terminal.tool == "world.verify" and terminal.branch == "ACTIVE":
        try:
            if WorldVerificationRequest.model_validate(terminal.parameters) == outcome:
                return steps
        except ValidationError:
            # Let normal tool execution record the rejected arguments at their original ordinal.
            pass
    return (
        *steps,
        TaskStep(tool="world.verify", parameters=outcome.model_dump(mode="json")),
    )


class OperatorTaskRunner:
    def __init__(
        self,
        tools: CampaignOperatorTools,
        queue: TaskQueue,
        provider: OperatorPlanningProvider | None = None,
        *,
        limits: OperatorRunLimits | None = None,
        references: ReferenceLibrary | None = None,
        provider_reader: Callable[[], OperatorPlanningProvider | None] | None = None,
    ) -> None:
        self.tools = tools
        self.queue = queue
        self.provider = provider
        self.provider_reader = provider_reader
        self.limits = limits or OperatorRunLimits.from_environment()
        self.references = references
        self.adjudicator = LiveAdjudicator(tools, references)
        self.last_world: uuid.UUID | None = None
        self.heartbeat: WorkerHeartbeat | None = None

    def current_provider(self) -> OperatorPlanningProvider | None:
        if self.provider_reader is not None:
            current = self.provider_reader()
            if self.heartbeat is not None:
                self.heartbeat.model_configured = current is not None
                if self.provider != current:
                    self.heartbeat.model_observation = None
            self.provider = current
        return self.provider

    def run_once(self) -> int:
        source = self.tools.snapshot()
        processed = 0
        managed = (
            world
            for world in source.worlds
            if (authority := source.world_authorities.get((world, principal_id(world)))) is not None
            and OPERATE in authority.capabilities
        )
        for world in next_world_visits(managed, self.last_world):
            self.last_world = world
            actor = principal_id(world)
            branch = source.states.get(source.worlds[world].canonical_branch_id)
            checks = branch.projections.get("tabletop.checks", {})
            if any(
                row.get("ask_dm") and row.get("outcome") == "PENDING" for row in checks.values()
            ):
                provider = self.current_provider()
                if provider is not None:
                    processed += self.adjudicator.visit(source, world, provider)
            lease = self.queue.claim(world, actor)
            if lease is None:
                continue
            try:
                self.process(lease)
            except TaskLeaseLost:
                continue
            processed += 1
        return processed

    def process(self, lease: TaskLease) -> OperatorTask:
        task = lease.task
        progress = task.progress
        if task.cancel_requested:
            return self.queue.finish(lease, progress, "CANCELLED")
        self.queue.require_lease(lease)
        plan = progress.plan
        if plan is not None and plan.outcome is None:
            outcome = declared_outcome(task)
            if outcome is None:
                return self.ask_for_outcome(lease)
            # A persisted plan may already contain steps from before the completion gate.
            # Preserve their ordinals and receipts and perform a fresh final read.
            plan = plan.model_copy(update={"outcome": outcome})
            return self.queue.finish(lease, progress.model_copy(update={"plan": plan}), "QUEUED")
        steps = plan.steps if plan is not None else task.request.steps
        if steps is None or progress.replan_pending:
            return self.plan(lease)
        steps = completion_steps(
            steps, plan.outcome if plan is not None else declared_outcome(task)
        )
        completed = len(progress.receipts)
        if completed >= len(steps):
            return self.queue.finish(lease, progress, "COMPLETED")
        step = steps[completed]
        number = completed + 1
        if (
            plan is not None
            and read_only_instruction(task.request.instruction)
            and step.tool not in READ_ONLY_TOOLS
        ):
            blocked = progress.model_copy(
                update={"failure": "read_only_tool_forbidden", "failed_step": number}
            )
            return self.queue.finish(lease, blocked, "BLOCKED")
        scope, call = invocation(task, step, number)
        receipt = None
        try:
            if step.tool == DELEGATE_TOOL:
                receipt = self.delegate(lease, scope, step, number)
            else:
                guard = (
                    partial(self.queue.guard_command, lease) if step.tool in COMMAND_TOOLS else None
                )
                receipt = self.tools.execute(scope, step.tool, call, commit_guard=guard)
            if receipt.status == "DONE":
                verified = self.verify(scope, receipt, number)
                progress = self.advance(progress, receipt, verified)
        except TaskLeaseLost:
            raise
        except (AuthorizationDenied, PermissionError):
            return self.queue.finish(
                lease,
                progress.model_copy(
                    update={"failure": "authority_unavailable", "failed_step": number}
                ),
                "BLOCKED",
            )
        except (KeyError, ValueError, KernelError) as exc:
            if receipt is None and type(exc) is BodyActionPending:
                return self.wait_for_step(lease, progress, "action_wait_limit", MAX_PENDING_POLLS)
            if receipt is None and isinstance(exc, ActionTargetUnavailable) and plan is not None:
                return self.replace_plan(lease, plan, step, number, "target_unavailable")
            return self.queue.finish(
                lease,
                progress.model_copy(
                    update={
                        "failure": "verification_failed" if receipt else "tool_failed",
                        "failed_step": number,
                        "last_receipt": receipt,
                    }
                ),
                "FAILED",
            )
        if receipt.status == "PENDING":
            return self.wait_for_result(lease, progress, receipt)
        if receipt.status == "REJECTED":
            if (
                plan is not None
                and step.tool == "world.verify"
                and receipt.event_id is None
                and receipt.state_hash is not None
                and any(
                    not check["matched"] and check["expected"]["kind"] == "QUEST_STATUS"
                    for check in receipt.output.get("checks", ())
                )
            ):
                return self.replace_plan(lease, plan, step, number, "condition_unmet", receipt)
            blocked = progress.model_copy(
                update={
                    "failure": "postcondition_unmet"
                    if step.tool == "world.verify"
                    else "tool_rejected",
                    "failed_step": number,
                    "last_receipt": receipt,
                }
            )
            return self.queue.finish(lease, blocked, "BLOCKED")
        status: TaskStatus = "COMPLETED" if len(progress.receipts) == len(steps) else "QUEUED"
        return self.queue.finish(lease, progress, status)

    def replace_plan(
        self,
        lease: TaskLease,
        plan: PlannedTask,
        step: TaskStep,
        number: int,
        reason: ReplanReason,
        receipt: ToolReceipt | None = None,
    ) -> OperatorTask:
        progress = lease.task.progress
        updates = {"failed_step": number, "last_receipt": receipt, "attempts": 0}
        if len(progress.superseded_plans) >= MAX_PLAN_REPLACEMENTS:
            blocked = progress.model_copy(update={**updates, "failure": "plan_replacement_limit"})
            return self.queue.finish(lease, blocked, "BLOCKED")
        invalidation = SupersededPlan(
            reason=reason, failed_step=step, number=number, plan=plan, check=receipt
        )
        waiting = progress.model_copy(
            update={
                **updates,
                "superseded_plans": (*progress.superseded_plans, invalidation),
                "replan_pending": True,
                "failure": None,
            }
        )
        return self.queue.finish(lease, waiting, "QUEUED")

    def delegate(
        self, lease: TaskLease, scope: ToolScope, step: TaskStep, number: int
    ) -> ToolReceipt:
        source, _ = self.tools.scoped_source(scope)
        if (
            lease.task.parent_task_id is not None
            or step.body_id is not None
            or step.branch != "ACTIVE"
            or source.worlds[scope.world_id].canonical_branch_id != scope.branch_id
        ):
            raise AuthorizationDenied("task delegation must stay in the active world and branch")
        request = DelegationRequest.model_validate(step.parameters)
        validate_task_steps(self.tools, request.steps, task_inventory(self.tools, scope))
        child = self.queue.delegate(lease, number, request)
        status = (
            "DONE"
            if child.status == "COMPLETED"
            else "PENDING"
            if child.status in {"QUEUED", "RUNNING"}
            else "REJECTED"
        )
        return ToolReceipt(
            tool=DELEGATE_TOOL,
            world_id=scope.world_id,
            branch_id=scope.branch_id,
            run_id=child.run_id,
            status=status,
            output={
                "task_id": str(child.task_id),
                "status": child.status,
                "verified_steps": len(child.progress.receipts),
                "failure": child.progress.failure,
            },
        )

    def plan(self, lease: TaskLease) -> OperatorTask:
        task = lease.task
        progress = task.progress
        provider = self.current_provider()
        if provider is None:
            return self.queue.finish(
                lease,
                progress.model_copy(update={"failure": "operator_provider_unconfigured"}),
                "BLOCKED",
            )
        try:
            request, source_state_hash = prepare_planning(self.tools, task, self.references)
        except QuestOutcomeRequired:
            return self.ask_for_outcome(lease, QUEST_OUTCOME_QUESTION)
        except (KeyError, ValueError, KernelError):
            return self.queue.finish(
                lease,
                progress.model_copy(update={"failure": "operator_facts_unavailable"}),
                "BLOCKED",
            )
        reservation = self.queue.reserve_planning_call(lease, self.limits.planning_calls_per_run)
        if reservation != "RESERVED":
            failure = {
                "EXHAUSTED": "operator_model_budget_exhausted",
                "ALREADY_RESERVED": "operator_model_call_already_reserved",
                "STALE_TIMELINE": "operator_timeline_changed",
            }[reservation]
            return self.queue.finish(
                lease, progress.model_copy(update={"failure": failure}), "BLOCKED"
            )
        try:
            raw = provider.complete(request)
        except RecoverablePlanningFailure as exc:
            if self.heartbeat is not None:
                self.heartbeat.model_observed(False)
            return self.defer_plan(lease, exc.reason, "operator_provider_unavailable")
        except Exception:  # noqa: BLE001 - keep provider text and configuration private
            if self.heartbeat is not None:
                self.heartbeat.model_observed(False)
            return self.queue.finish(
                lease,
                progress.model_copy(update={"failure": "operator_provider_unavailable"}),
                "BLOCKED",
            )
        if self.heartbeat is not None:
            self.heartbeat.model_observed(True)
        try:
            planned = validated_plan(raw, request, self.tools)
            if request.replacement is not None:
                if any(step.branch != "ACTIVE" for step in planned.steps or ()):
                    raise ValueError("replacement steps must stay on the active branch")
                outcome = request.outcome
            else:
                outcome = (
                    plan_outcome(request, planned.steps) if planned.steps is not None else None
                )
        except (KernelError, PermissionError):
            return self.queue.finish(
                lease,
                progress.model_copy(update={"failure": "invalid_operator_plan"}),
                "BLOCKED",
            )
        except (KeyError, ValueError):
            return self.defer_plan(lease, "invalid_plan", "invalid_operator_plan")
        if planned.question is not None:
            waiting = progress.model_copy(
                update={"question": planned.question, "failure": "clarification_required"}
            )
            return self.queue.finish(lease, waiting, "BLOCKED")
        assert planned.steps is not None
        if outcome is None:
            return self.ask_for_outcome(lease)
        steps = planned.steps
        if request.replacement is not None:
            original = progress.superseded_plans[-1].plan
            steps = (*original.steps[: len(progress.receipts)], *steps)
            if len(steps) > 32:
                return self.queue.finish(
                    lease, progress.model_copy(update={"failure": "plan_step_limit"}), "BLOCKED"
                )
        if request.outcome is None and required_rivals(request.instruction) is not None:
            # Replace the model's proposed final check with the grounded version.
            steps = (
                *steps[:-1],
                TaskStep(tool="world.verify", parameters=outcome.model_dump(mode="json")),
            )
        prompt_version = OPERATOR_PROMPT_VERSION
        if request.quest_routes is not None:
            prompt_version = OPERATOR_QUEST_PROMPT_VERSION
        elif request.replacement is not None:
            prompt_version = OPERATOR_SUFFIX_PROMPT_VERSION
        elif request.repair is not None:
            prompt_version = OPERATOR_REPAIR_PROMPT_VERSION
        elif request.references:
            prompt_version = OPERATOR_REFERENCE_PROMPT_VERSION
        recorded = PlannedTask(
            steps=steps,
            provider_version=provider.model_version,
            prompt_version=prompt_version,
            source_state_hash=source_state_hash,
            seed=request.seed,
            outcome=outcome,
            reference_sources=tuple(hit.citation for hit in request.references),
        )
        ready = progress.model_copy(
            update={
                "plan": recorded,
                "failure": None,
                "question": None,
                "replan_pending": False,
                "failed_step": None,
                "last_receipt": None,
            }
        )
        return self.queue.finish(lease, ready, "QUEUED")

    def defer_plan(
        self, lease: TaskLease, reason: PlanningIssue, terminal_failure: str
    ) -> OperatorTask:
        progress = lease.task.progress
        if progress.planning_retries >= MAX_PLANNING_RETRIES:
            blocked = progress.model_copy(
                update={"planning_issue": reason, "failure": terminal_failure}
            )
            return self.queue.finish(lease, blocked, "BLOCKED")
        retry = progress.planning_retries + 1
        waiting = progress.model_copy(
            update={"planning_retries": retry, "planning_issue": reason, "failure": None}
        )
        return self.queue.finish(lease, waiting, "QUEUED", delay_seconds=retry)

    def ask_for_outcome(self, lease: TaskLease, question: str = OUTCOME_QUESTION) -> OperatorTask:
        waiting = lease.task.progress.model_copy(
            update={"question": question, "failure": "outcome_required"}
        )
        return self.queue.finish(lease, waiting, "BLOCKED")

    def wait_for_result(
        self, lease: TaskLease, progress: TaskProgress, receipt: ToolReceipt
    ) -> OperatorTask:
        is_verification = receipt.tool == "world.verify"
        limit = self.limits.verification_polls if is_verification else MAX_PENDING_POLLS
        failure = "verification_wait_limit" if is_verification else "tool_still_pending"
        return self.wait_for_step(lease, progress, failure, limit, receipt)

    def wait_for_step(
        self,
        lease: TaskLease,
        progress: TaskProgress,
        failure: str,
        limit: int,
        receipt: ToolReceipt | None = None,
    ) -> OperatorTask:
        attempts = progress.attempts + 1
        if attempts >= limit:
            timed_out = progress.model_copy(
                update={
                    "attempts": attempts,
                    "failure": failure,
                    "failed_step": len(progress.receipts) + 1,
                    "last_receipt": receipt,
                }
            )
            return self.queue.finish(lease, timed_out, "BLOCKED")
        waiting = progress.model_copy(update={"attempts": attempts, "last_receipt": receipt})
        return self.queue.finish(lease, waiting, "QUEUED", delay_seconds=1)

    def verify(self, scope: ToolScope, receipt: ToolReceipt, number: int) -> VerifiedStep:
        if receipt.world_id != scope.world_id or receipt.branch_id != scope.branch_id:
            raise ValueError("operator receipt is outside its requested scope")
        if receipt.tool == DELEGATE_TOOL:
            return VerifiedStep(number=number, receipt=receipt, verification="DELEGATED_TASK")
        if receipt.tool not in COMMAND_TOOLS:
            return VerifiedStep(
                number=number,
                receipt=receipt,
                verification="AUTHORITATIVE_READ"
                if receipt.tool
                in {"world.inspect", "world.verify", "event.inspect", "checkpoint.list"}
                else "SERVICE_RECEIPT",
            )
        if receipt.event_id is None or receipt.state_hash is None:
            raise ValueError("command did not return committed evidence")
        source = self.tools.snapshot()
        event = source.events.get(receipt.event_id)
        command = next(
            (
                record
                for record in reversed(source.command_history.get(scope.branch_id, ()))
                if stable_event_id(record.proposal) == receipt.event_id
            ),
            None,
        )
        if (
            event is None
            or event.world_id != scope.world_id
            or event.branch_id != scope.branch_id
            or event.run_id != receipt.run_id
            or event.actor_id != scope.actor_id
            or event.event_type != receipt.tool
            or stable_hash(event.payload) != stable_hash(receipt.output)
            or command is None
            or not command.result.accepted
            or command.expected_state_hash != receipt.state_hash
        ):
            raise ValueError("operator command event could not be verified")
        return VerifiedStep(number=number, receipt=receipt, verification="COMMITTED_EVENT")

    @staticmethod
    def advance(
        progress: TaskProgress, receipt: ToolReceipt, verified: VerifiedStep
    ) -> TaskProgress:
        updates = {
            "receipts": (*progress.receipts, verified),
            "attempts": 0,
            "failure": None,
            "failed_step": None,
            "last_receipt": None,
        }
        if receipt.tool == "revision.activate":
            continuation = receipt.output["receipt"]
            updates["active_branch_id"] = uuid.UUID(continuation["branch_id"])
            updates["active_run_id"] = uuid.UUID(continuation["run_id"])
        return progress.model_copy(update=updates)

    def run_forever(self) -> None:
        self.heartbeat = WorkerHeartbeat(
            "operator-runner", model_configured=self.provider is not None
        )
        while True:
            self.run_once()
            self.current_provider()
            self.heartbeat.pulse()
            time.sleep(0.5)
