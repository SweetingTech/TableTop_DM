from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import time
from datetime import UTC, datetime, timedelta

import pytest

from cognition.projector import WorldEventProjector
from kernel.worker_status import PULSE_LIFETIME, WorkerStatusStore
from tests.integration.test_clean_boot import _runtime_output, _stop_runtime
from tests.integration.test_operator_acceptance import operator_process
from tests.integration.test_operator_planning import natural
from tests.integration.test_operator_tasks import submit_task, world_grant
from tests.integration.test_world_time import clock_path, prepare
from tests.unit.cognition.test_deliberation_transport import model_server
from tests.unit.kernel.test_world_time import api_command

pytestmark = pytest.mark.integration
operator_model_server = model_server


def status_path(scope):
    return f"/api/v2/worlds/{scope['world_id']}/operator/status"


def wait_for_status(process, client, path, predicate, *, timeout=25):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        assert process.poll() is None, _runtime_output(process)
        response = client.get(path)
        assert response.status_code == 200, response.get_json()
        if predicate(response.get_json()):
            return response.get_json()
        time.sleep(0.2)
    pytest.fail("worker did not report the expected status")


def test_http_readiness_and_world_progress_have_separate_evidence(
    isolated_integration_stack, monkeypatch, tmp_path
):
    stack = isolated_integration_stack
    monkeypatch.setenv("REDIS_URL", stack.redis_url)
    monkeypatch.setenv("TTDM_ARTIFACT_ROOT", str(tmp_path))
    app, (admin, player, _, _, run, _, scope) = prepare(stack, monkeypatch, tmp_path)
    path = status_path(scope)
    initial = admin.get(clock_path(scope)).get_json()["clock"]
    assert admin.get("/readyz").status_code == 200
    assert player.get(path).status_code == 403
    assert "workers" not in app.test_client().get("/readyz").get_json()
    with monkeypatch.context() as stalled_projector:
        stalled_projector.setattr(WorldEventProjector, "run_once", lambda self, **kwargs: 0)
        api_command(
            admin,
            scope,
            "tabletop.clock.configure",
            {
                "expected_epoch": initial["epoch"],
                "executor_actor_id": initial["executor_actor_id"],
                "wall_time": (datetime.now(UTC) - timedelta(seconds=30)).isoformat(),
                "paused": False,
                "until_seconds": 1,
            },
            "status-autonomy",
        )
    response = admin.get(path)
    overdue = response.get_json()
    assert response.status_code == 200 and response.headers["Cache-Control"] == "no-store"
    assert overdue["clock_phase"] == "OVERDUE" and overdue["clock_seconds"] == 0
    assert overdue["branch_id"] == scope["branch_id"] and overdue["run_id"] == run
    assert overdue["clock_executor_actor_id"] == initial["executor_actor_id"]
    assert overdue["queues"]["clock_work"]["attempts"] == 0
    assert overdue["queues"]["projector_pending"] >= 1
    assert overdue["projector_lag_seconds"] >= 0
    assert overdue["workers"]["pulses"]["world-runner"] is None
    assert overdue["operator_model"] == "UNKNOWN"

    with tempfile.TemporaryFile(mode="w+t", encoding="utf-8") as output:
        process = subprocess.Popen(
            [sys.executable, "main.py", "world-runner"],
            stdout=output,
            stderr=subprocess.STDOUT,
            text=True,
        )
        process.runtime_output = output
        try:
            completed = wait_for_status(
                process,
                admin,
                path,
                lambda status: (
                    status["clock_seconds"] == 1
                    and status["workers"]["pulses"]["world-runner"] is not None
                ),
            )
            assert completed["clock_phase"] == "PAUSED"
            assert completed["queues"]["clock_work"] is None
        finally:
            _stop_runtime(process)

    store = WorkerStatusStore.from_environment(stack.database_url)
    assert store is not None
    key = store.key("world-runner")
    assert 0 < store.redis.ttl(key) <= PULSE_LIFETIME
    store.redis.expire(key, 0)
    assert admin.get(path).get_json()["workers"]["pulses"]["world-runner"] is None


def test_operator_status_uses_the_real_worker_provider_outcome(
    isolated_integration_stack, monkeypatch, tmp_path, operator_model_server
):
    stack = isolated_integration_stack
    monkeypatch.setenv("REDIS_URL", stack.redis_url)
    monkeypatch.setenv("TTDM_OPERATOR_MODE", "off")
    _, (admin, player, _, _, _, _, scope) = prepare(stack, monkeypatch, tmp_path)
    path = status_path(scope)
    world_grant(admin, scope)
    endpoint, requests, replies = operator_model_server
    replies.extend(
        [
            (401, {"error": "PRIVATE_PROVIDER_RESPONSE"}),
            (
                200,
                {"choices": [{"message": {"content": json.dumps({"question": "Which guard?"})}}]},
            ),
        ]
    )
    with operator_process(stack, tmp_path, endpoint=endpoint) as process:
        wait_for_status(
            process, admin, path, lambda status: status["workers"]["pulses"]["operator-runner"]
        )
        assert not requests
        submit_task(admin, scope, natural(scope, "PRIVATE_TASK_INSTRUCTION", "status-fail"))
        first = wait_for_status(
            process, admin, path, lambda status: status["operator_model"] == "UNAVAILABLE"
        )
        assert first["queues"]["blocked_operator_tasks"] == 1
        submit_task(admin, scope, natural(scope, "Report on the guard", "status-succeed"))
        second = wait_for_status(
            process, admin, path, lambda status: status["operator_model"] == "AVAILABLE"
        )
    assert len(requests) == 2
    assert second["queues"]["blocked_operator_tasks"] == 2
    assert player.get(path).status_code == 403
    for private in ("PRIVATE_PROVIDER_RESPONSE", "PRIVATE_TASK_INSTRUCTION", endpoint):
        assert private not in json.dumps(second)
