from __future__ import annotations

import threading
import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest
from redis import Redis
from rq import Queue, SimpleWorker

from experiments.scenario_queue import _lock, deliver
from kernel.api.app import create_app
from kernel.database import transaction
from tests.integration.test_controller_runner import setup
from tests.integration.test_relationship_snapshot_repairs import snapshot

pytestmark = pytest.mark.integration


def prepare(stack, monkeypatch, tmp_path):
    monkeypatch.setenv("REDIS_URL", stack.redis_url)
    queue = Queue("scenarios-" + uuid.uuid4().hex, connection=Redis.from_url(stack.redis_url))
    monkeypatch.setattr("experiments.scenario_queue.Queue", lambda *a, **kw: queue)
    monkeypatch.setenv("TTDM_ARTIFACT_ROOT", str(tmp_path))
    app, (admin, _, card, _, _, _, user) = setup(stack, monkeypatch, tmp_path)
    app.extensions["test_queue"] = queue
    app.extensions["test_player"] = (user, card["world_id"])
    checkpoint = snapshot(admin, card["world_id"])["snapshot_id"]
    key = "harbor-" + uuid.uuid4().hex
    request = {
        "scenario_id": key,
        "version": "1.0.0",
        "name": "Harbor taxes",
        "base_snapshot_id": checkpoint,
        "intervention": {
            "deltas": [
                {"projection": "tabletop.economy", "operation": "SET", "values": {"tax_percent": 7}}
            ]
        },
    }
    assert admin.post("/api/v2/scenarios", json=request).status_code == 201
    endpoint = f"/api/v2/scenarios/{key}/run"
    payload = {"version": "1.0.0", "queue": True, "cohort_size": 1, "seeds": [223]}
    sent = admin.post(endpoint, json=payload)
    assert sent.status_code == 202
    job = sent.get_json()["job"]
    assert job["status"] == "QUEUED" and job["request"]["snapshot_id"] == checkpoint
    assert admin.post(endpoint, json=payload).get_json()["job"]["job_id"] == job["job_id"]
    return app, admin, job["job_id"]


def test_worker_trial_cannot_restore_revoked_player_grants(
    isolated_integration_stack, monkeypatch, tmp_path
):
    from experiments.reference_runner import ReferenceScenarioRunner

    stack = isolated_integration_stack
    app, admin, identity = prepare(stack, monkeypatch, tmp_path)
    user, world = app.extensions["test_player"]
    original = ReferenceScenarioRunner.run

    def grants():
        with transaction(dsn=stack.admin_url) as conn, conn.cursor() as cursor:
            cursor.execute(
                "SELECT EXISTS (SELECT 1 FROM sim.actor_roles r WHERE r.actor_id=u.actor_id "
                "AND r.world_id=%s AND r.role='PLAYER'), "
                "EXISTS (SELECT 1 FROM sim.actor_capabilities c WHERE c.actor_id=u.actor_id "
                "AND c.world_id=%s AND c.capability='entity.act') "
                "FROM identity.users u WHERE u.id=%s",
                (world, world, user),
            )
            return cursor.fetchone()

    def revoke_after_worker_hydration(self, *args, **kwargs):
        # The worker still has the earlier in-memory grants when the API revokes them.
        path = f"/api/v2/admin/users/{user}/worlds/{world}/roles"
        assert admin.put(path, json={"roles": []}).status_code == 200
        assert grants() == (False, False)
        return original(self, *args, **kwargs)

    assert grants() == (True, True)
    monkeypatch.setattr(ReferenceScenarioRunner, "run", revoke_after_worker_hydration)
    deliver(identity, 1)
    assert admin.get("/api/v2/jobs/" + identity).get_json()["status"] == "COMPLETED"
    assert grants() == (False, False)


def test_worker_startup_leaves_concurrent_inline_checkpoint_running(
    isolated_integration_stack, monkeypatch, tmp_path
):
    from experiments.onboarding import OnboardingExperiment

    app, admin, identity = prepare(isolated_integration_stack, monkeypatch, tmp_path)
    inline = app.test_client()
    inline.environ_base.update(admin.environ_base)
    started, resume = threading.Event(), threading.Event()
    original = OnboardingExperiment.run_trial

    def pause_second_trial(self, persona, seed):
        if seed == 302:
            started.set()
            assert resume.wait(timeout=60)
        return original(self, persona, seed)

    monkeypatch.setattr(OnboardingExperiment, "run_trial", pause_second_trial)
    with ThreadPoolExecutor(max_workers=1) as pool:
        response = pool.submit(
            inline.post,
            "/api/v2/scenarios/player-onboarding/run",
            json={"cohort_size": 1, "seeds": [301, 302]},
        )
        try:
            assert started.wait(timeout=20)
            job = next(row for row in app.extensions["jobs"].list() if row.status == "RUNNING")
            path = f"/api/v2/jobs/{job.job_id}"
            before = admin.get(path).get_json()
            assert before["status"] == "RUNNING" and before["completed"] == 1
            deliver(identity, 1)
            assert admin.get("/api/v2/jobs/" + identity).get_json()["status"] == "COMPLETED"
            assert admin.get(path).get_json() == before
            assert job in app.extensions["experiment_history"].jobs()
        finally:
            resume.set()
        assert response.result().status_code == 201
    assert admin.get(path).get_json()["status"] == "COMPLETED"


def test_real_queue_stale_attempt_retry_and_fresh_reads(
    isolated_integration_stack, monkeypatch, tmp_path
):
    stack = isolated_integration_stack
    app, admin, identity = prepare(stack, monkeypatch, tmp_path)
    path = "/api/v2/jobs/" + identity
    assert admin.post(path + "/cancel").get_json()["status"] == "CANCELLED"
    assert admin.post(path + "/retry").status_code == 202
    connection = Redis.from_url(stack.redis_url)
    queue = app.extensions["test_queue"]
    worker = SimpleWorker([queue], connection=connection, name="experiment-" + uuid.uuid4().hex)
    # A cancelled delivery still booting must not swallow the new attempt.
    with transaction(dsn=stack.admin_url) as conn, conn.cursor() as cursor:
        cursor.execute(
            "SELECT pg_advisory_xact_lock(hashtextextended(%s,0))", (_lock(uuid.UUID(identity), 1),)
        )
        worker.work(burst=True, logging_level="WARNING")
    finished = admin.get(path).get_json()
    assert finished["status"] == "COMPLETED" and finished["attempt"] == 2
    assert finished["completed"] == 1
    report_id = finished["result"]["report_id"]
    assert admin.get("/api/v2/reports/" + report_id).get_json() == finished["report"]
    trial_id = finished["report"]["sample_trials"][0]["trial_id"]
    assert admin.get("/api/v2/trials/" + trial_id).get_json()["status"] == "COMPLETED"
    deliver(identity, 2)
    assert admin.get(path).get_json() == finished
    assert any(
        row["job_id"] == identity and row["status"] == "COMPLETED"
        for row in admin.get("/api/v2/jobs").get_json()
    )


def test_missing_delivery_recovers_and_same_seed_keeps_separate_trials(
    isolated_integration_stack, monkeypatch, tmp_path
):
    stack = isolated_integration_stack
    app, admin, identity = prepare(stack, monkeypatch, tmp_path)
    path = "/api/v2/jobs/" + identity
    queue = app.extensions["test_queue"]
    queue.fetch_job(f"scenario-{identity}-1").delete()
    assert admin.get(path).get_json()["status"] == "QUEUED"
    with transaction(dsn=stack.admin_url) as conn, conn.cursor() as cursor:
        cursor.execute(
            "UPDATE experiments.jobs SET parameters=jsonb_set(parameters,"
            "'{job_record,checkpoint,queued_at}',to_jsonb(now()-interval '45 seconds')) "
            "WHERE id=%s",
            (identity,),
        )
    failed = admin.get(path).get_json()
    assert failed["status"] == "FAILED" and failed["error"] == "job execution failed"
    assert admin.post(path + "/retry").status_code == 202
    deliver(identity, 2)
    first = admin.get(path).get_json()
    assert first["status"] == "COMPLETED"
    key = first["request"]["scenario_id"]
    other = admin.post(
        f"/api/v2/scenarios/{key}/run",
        json={
            "version": "1.0.0",
            "queue": True,
            "cohort_size": 1,
            "seeds": [223],
            "include_trials": 0,
        },
    ).get_json()["job"]
    assert other["job_id"] != identity
    other_path = "/api/v2/jobs/" + other["job_id"]
    assert admin.post(other_path + "/cancel").get_json()["status"] == "CANCELLED"
    assert admin.post(other_path + "/retry").status_code == 202
    deliver(other["job_id"], 2)
    second = admin.get(other_path).get_json()
    assert second["status"] == "COMPLETED"
    assert second["checkpoint"]["last_trial_id"] != first["checkpoint"]["last_trial_id"]
    for job in (first, second):
        trial = admin.get("/api/v2/trials/" + job["checkpoint"]["last_trial_id"]).get_json()
        assert trial["status"] == "COMPLETED" and trial["seed"] == 223
    assert admin.get(path).get_json() == first


def test_live_worker_survives_api_restart_and_cancels(
    isolated_integration_stack, monkeypatch, tmp_path
):
    from experiments.reference_runner import ReferenceScenarioRunner

    stack = isolated_integration_stack
    _, admin, identity = prepare(stack, monkeypatch, tmp_path)
    path = "/api/v2/jobs/" + identity
    started = threading.Event()
    resume = threading.Event()
    original = ReferenceScenarioRunner.run

    def hold(self, *args, **kwargs):
        started.set()
        assert resume.wait(timeout=25)
        return original(self, *args, **kwargs)

    monkeypatch.setattr(ReferenceScenarioRunner, "run", hold)
    with ThreadPoolExecutor(max_workers=1) as pool:
        worker = pool.submit(deliver, identity, 1)
        try:
            assert started.wait(timeout=20)
            other = create_app(artifact_root=tmp_path).test_client()
            other.environ_base.update(admin.environ_base)
            assert other.get(path).get_json()["status"] == "RUNNING"
            deliver(identity, 1)
            assert other.post(path + "/cancel").get_json()["cancellation_requested"]
            assert other.post(path + "/retry").status_code == 400
        finally:
            resume.set()
        worker.result()
    assert admin.get(path).get_json()["status"] == "CANCELLED"
    assert admin.get(path).get_json()["report"] is None


def test_crash_leaves_exact_trial_recoverable(isolated_integration_stack, monkeypatch, tmp_path):
    from experiments.executor import ApplicationBranchExecutor

    stack = isolated_integration_stack
    _, admin, identity = prepare(stack, monkeypatch, tmp_path)
    path = "/api/v2/jobs/" + identity

    def crash(*args, **kwargs):
        raise SystemExit("abrupt worker exit")

    with monkeypatch.context() as patch:
        patch.setattr(ApplicationBranchExecutor, "execute", crash)
        with pytest.raises(SystemExit, match="abrupt"):
            deliver(identity, 1)
    failed = admin.get(path).get_json()
    assert failed["status"] == "FAILED"
    with transaction(dsn=stack.admin_url) as conn, conn.cursor() as cursor:
        cursor.execute(
            "SELECT status,failure_code FROM experiments.trials WHERE id=%s",
            (failed["checkpoint"]["current_trial"],),
        )
        assert cursor.fetchone() == ("FAILED", "WorkerInterrupted")
    retry = admin.post(path + "/retry")
    assert retry.status_code == 202
    deliver(identity, 1)
    assert admin.get(path).get_json()["status"] == "QUEUED"
    deliver(identity, 2)
    assert admin.get(path).get_json()["status"] == "COMPLETED"
