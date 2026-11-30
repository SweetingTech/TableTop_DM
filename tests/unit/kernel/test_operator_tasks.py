from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import cast

import pytest
from pydantic import ValidationError

from domains.tabletop.campaign.operator.runner import OperatorTaskRunner, invocation
from domains.tabletop.campaign.operator.tasks import (
    OperatorTask,
    TaskProgress,
    TaskQueue,
    TaskRequest,
    TaskStep,
    VerifiedStep,
)
from domains.tabletop.campaign.operator.tools import (
    CampaignOperatorTools,
    ToolInvocation,
    ToolReceipt,
    ToolScope,
)
from tests.unit.kernel.test_world_time import reference

pytestmark = pytest.mark.unit


def test_task_rejects_unbounded_or_unscoped_steps():
    run, branch, prerequisite = (uuid.uuid4() for _ in range(3))
    fields = {
        "instruction": "Set up the guard",
        "idempotency_key": "guard",
        "run_id": run,
        "branch_id": branch,
    }
    with pytest.raises(ValidationError):
        TaskRequest.model_validate({**fields, "steps": []})
    with pytest.raises(ValidationError):
        TaskRequest.model_validate({**fields, "steps": [{"tool": "world.inspect"}] * 33})
    with pytest.raises(ValidationError):
        TaskRequest.model_validate(
            {**fields, "steps": [{"tool": "world.inspect"}], "depends_on": [prerequisite] * 2}
        )
    with pytest.raises(ValidationError):
        TaskStep.model_validate({"tool": "world.inspect", "world_id": uuid.uuid4()})


def test_step_ids_and_original_scope_survive_activation():
    world, branch, run, actor, requester, successor, continuation = (uuid.uuid4() for _ in range(7))
    origin = TaskStep(tool="revision.activate")
    resume = TaskStep(tool="revision.resume", branch="ORIGINAL")
    inspect = TaskStep(tool="tabletop.clock.advance")
    request = TaskRequest(
        instruction="Resume the prior timeline",
        idempotency_key="resume",
        branch_id=branch,
        run_id=run,
        steps=(origin, resume, inspect),
    )
    progress = TaskProgress(active_branch_id=branch, active_run_id=run)
    now = datetime.now(UTC)
    task = OperatorTask(
        task_id=uuid.uuid4(),
        world_id=world,
        branch_id=branch,
        run_id=run,
        requester_actor_id=requester,
        operator_actor_id=actor,
        request=request,
        progress=progress,
        status="RUNNING",
        revision=1,
        cancel_requested=False,
        created_at=now,
        updated_at=now,
    )
    receipt = ToolReceipt(
        tool="revision.activate",
        world_id=world,
        branch_id=branch,
        output={"receipt": {"branch_id": str(successor), "run_id": str(continuation)}},
    )
    step = VerifiedStep(number=1, receipt=receipt, verification="SERVICE_RECEIPT")
    next_progress = OperatorTaskRunner.advance(progress, receipt, step)
    advanced = task.model_copy(update={"progress": next_progress, "revision": 3})
    original_scope, original_call = invocation(advanced, resume, 2)
    assert original_scope == ToolScope(world, branch, actor) and original_call.run_id is None
    next_scope, next_call = invocation(advanced, inspect, 3)
    assert next_scope == ToolScope(world, successor, actor) and next_call.run_id == continuation
    assert next_call.idempotency_key == invocation(advanced, inspect, 3)[1].idempotency_key
    assert [record.number for record in advanced.progress.receipts] == [1]


def test_task_verification_reads_the_committed_outcome_digest():
    app, ids = reference()
    scope = ToolScope(ids["world_id"], ids["branch_id"], ids["actor_id"])
    tools = CampaignOperatorTools(lambda: app, app.checkpoint_holds)
    runner = OperatorTaskRunner(tools, cast(TaskQueue, None))
    receipt = tools.execute(
        scope,
        "tabletop.entity.spawn",
        ToolInvocation(
            idempotency_key="verified-captain",
            run_id=ids["run_id"],
            parameters={"entity_id": uuid.uuid4(), "name": "Captain", "entity_type": "NPC"},
        ),
    )
    assert runner.verify(scope, receipt, 1).verification == "COMMITTED_EVENT"
    changed = receipt.model_copy(update={"state_hash": "0" * 64})
    with pytest.raises(ValueError, match="could not be verified"):
        runner.verify(scope, changed, 1)
