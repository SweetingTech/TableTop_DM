from __future__ import annotations

import uuid

import pytest

from tests.integration.test_campaign_revision_plans import request_for
from tests.integration.test_relationship_snapshot_repairs import fresh_client
from tests.integration.test_world_time import prepare
from tests.unit.kernel.test_campaign_operator_tools import accepted_tool, operator_path

pytestmark = pytest.mark.integration


def test_checkpoint_and_revision_tools_use_existing_durable_receipts_across_restart(
    isolated_integration_stack, monkeypatch, tmp_path
):
    _, (admin, player, _, _, _, _, scope) = prepare(
        isolated_integration_stack, monkeypatch, tmp_path
    )
    assert player.get(operator_path(scope)).status_code == 403
    request = {"request_id": str(uuid.uuid4())}
    assert (
        accepted_tool(admin, scope, "checkpoint.begin", request, "hold")["output"]["status"]
        == "READY"
    )
    captured = accepted_tool(
        admin, scope, "checkpoint.capture", {**request, "label": "Before the raid"}, "capture"
    )["output"]
    checkpoint = captured["manifest"]["checkpoint_id"]
    accepted_tool(admin, scope, "checkpoint.release", request, "release")
    accepted_tool(
        admin,
        scope,
        "tabletop.clock.advance",
        {"expected_epoch": 1, "expected_seconds": 0, "to_seconds": 15},
        "advance",
        command=True,
    )

    _, operator = fresh_client(tmp_path)
    assert accepted_tool(
        operator, scope, "checkpoint.list", {"label": "Before the raid"}, "find-cut"
    )["output"]["checkpoints"] == [captured]
    assert (
        accepted_tool(operator, scope, "checkpoint.list", {"label": "Wrong checkpoint"}, "no-cut")[
            "output"
        ]["checkpoints"]
        == []
    )
    assert (
        accepted_tool(
            operator, scope, "checkpoint.inspect", {"checkpoint_id": checkpoint}, "verify-capture"
        )["output"]
        == captured
    )
    plan = request_for(checkpoint)
    projected = accepted_tool(operator, scope, "revision.prepare", plan, "prepare")["output"]
    ref = {"request_id": plan["request_id"]}
    assert (
        accepted_tool(operator, scope, "revision.inspect", ref, "verify-plan")["output"]
        == projected
    )
    activated = accepted_tool(operator, scope, "revision.activate", ref, "activate")["output"]
    assert activated["phase"] == "COMMITTED"
    cut = activated["receipt"]
    latest = {key: cut[key] for key in ("world_id", "branch_id", "run_id")}
    resume = {
        "request_id": str(uuid.uuid4()),
        "revision_request_id": plan["request_id"],
        "expected_epoch": cut["epoch"],
    }
    receipt = accepted_tool(operator, scope, "revision.resume", resume, "resume")
    assert accepted_tool(operator, scope, "revision.resume", resume, "resume") == receipt
    current = accepted_tool(operator, latest, "world.inspect", {}, "verify-resume")["output"]
    assert current["canonical_branch_id"] == latest["branch_id"] != scope["branch_id"]
    assert current["clock"]["seconds"] == 0 and current["clock"]["paused"] is False
    archived = accepted_tool(operator, scope, "world.inspect", {}, "verify-archive")["output"]
    assert archived["clock"]["seconds"] == 15
