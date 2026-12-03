from __future__ import annotations

import shutil
import uuid
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import replace
from pathlib import Path

import psycopg2
import pytest
from psycopg2 import sql
from psycopg2.extensions import make_dsn

from domains.tabletop.campaign.operator.principal import principal_id
from domains.tabletop.campaign.operator.runner import OperatorRunLimits
from domains.tabletop.campaign.operator.tasks import TaskLeaseLost
from infra.migrate import discover, migrate
from kernel.database import transaction
from kernel.operator_task_repository import PostgresOperatorTasks
from kernel.scheduling import WORLD_VISITS_PER_PASS, next_world_visits
from tests.integration.test_campaign_checkpoint_retention import manual_capture
from tests.integration.test_campaign_revision_plans import request_for, revision_path
from tests.integration.test_operator_acceptance import ready_to_poll
from tests.integration.test_operator_planning import OperatorFixture, natural
from tests.integration.test_operator_tasks import submit_task, task_body, task_path, world_grant
from tests.integration.test_relationship_snapshot_repairs import fresh_client
from tests.integration.test_world_time import clock_path, prepare
from tests.unit.kernel.test_world_time import NOW, api_command

pytestmark = pytest.mark.integration


def test_scheduler_rotates_past_the_first_batch():
    worlds = [uuid.UUID(int=index + 1) for index in range(WORLD_VISITS_PER_PASS + 7)]
    first = next_world_visits(reversed(worlds), None)
    second = next_world_visits(worlds, first[-1])
    assert len(first) == len(second) == WORLD_VISITS_PER_PASS
    assert first == tuple(worlds[:WORLD_VISITS_PER_PASS])
    assert second[:7] == tuple(worlds[WORLD_VISITS_PER_PASS:])
    assert len(set(second)) == len(second)
    assert next_world_visits([], first[-1]) == ()


def test_planning_budget_is_atomic_scoped_and_survives_restart(
    isolated_integration_stack, monkeypatch, tmp_path
):
    stack = isolated_integration_stack
    monkeypatch.setenv("TTDM_OPERATOR_MODE", "off")
    _, (admin, player, _, _, _, _, scope) = prepare(stack, monkeypatch, tmp_path)
    world_grant(admin, scope)
    world = uuid.UUID(scope["world_id"])
    actor = principal_id(world)
    queue = PostgresOperatorTasks(stack.database_url)
    for ordinal in range(2):
        submit_task(admin, scope, natural(scope, f"Check gate {ordinal}", f"budget-{ordinal}"))
    first, second = queue.claim(world, actor), queue.claim(world, actor)
    assert first is not None and second is not None and first.task.task_id != second.task.task_id
    with ThreadPoolExecutor(max_workers=2) as workers:
        slots = list(
            workers.map(lambda lease: queue.reserve_planning_call(lease, 1), (first, second))
        )
    assert sorted(slots) == ["EXHAUSTED", "RESERVED"]
    reserved = (first, second)[slots.index("RESERVED")]
    assert queue.reserve_planning_call(reserved, 1) == "ALREADY_RESERVED"
    for lease in (first, second):
        queue.finish(lease, lease.task.progress, "BLOCKED")
    with pytest.raises(TaskLeaseLost):
        queue.reserve_planning_call(reserved, 2)

    player_actor = uuid.UUID(player.get("/api/v2/auth/session").get_json()["user"]["actor_id"])
    for reader, count in ((actor, 1), (player_actor, 0)):
        with transaction(actor_id=reader, dsn=stack.database_url) as conn, conn.cursor() as cursor:
            cursor.execute("SELECT count(*) FROM sim.campaign_planning_reservations")
            assert cursor.fetchone() == (count,)
    with pytest.raises(psycopg2.errors.InsufficientPrivilege):
        with transaction(actor_id=actor, dsn=stack.database_url) as conn, conn.cursor() as cursor:
            cursor.execute("UPDATE sim.campaign_planning_reservations SET slot=2")
    with pytest.raises(psycopg2.errors.ObjectNotInPrerequisiteState, match="append-only"):
        with transaction(dsn=stack.admin_url) as conn, conn.cursor() as cursor:
            cursor.execute("DELETE FROM sim.campaign_planning_reservations")

    refused = submit_task(admin, scope, natural(scope, "Check the gate", "budget-restarted"))
    restarted, manager = fresh_client(tmp_path)
    provider = OperatorFixture()
    runner = restarted.extensions["operator_task_runner"]
    runner.provider = provider
    runner.limits = OperatorRunLimits(planning_calls_per_run=1)
    assert runner.run_once() == 1 and provider.requests == []
    refused = manager.get(f"{task_path(scope)}/{refused['task_id']}").get_json()
    assert refused["status"] == "BLOCKED"
    assert refused["progress"]["failure"] == "operator_model_budget_exhausted"

    _, (another_manager, _, _, _, _, _, another_scope) = prepare(stack, monkeypatch, tmp_path)
    world_grant(another_manager, another_scope)
    allowed = submit_task(
        another_manager, another_scope, natural(another_scope, "Check another gate", "new-budget")
    )
    assert runner.run_once() == 1 and len(provider.requests) == 1
    url = f"{task_path(another_scope)}/{allowed['task_id']}"
    assert (
        another_manager.get(url).get_json()["progress"]["failure"]
        == "operator_provider_unavailable"
    )
    assert another_manager.post(url + "/retry").status_code == 200
    assert runner.run_once() == 1 and len(provider.requests) == 1
    assert (
        another_manager.get(url).get_json()["progress"]["failure"]
        == "operator_model_budget_exhausted"
    )


def test_final_verification_wait_limit_preserves_the_prior_committed_step(
    isolated_integration_stack, monkeypatch, tmp_path
):
    stack = isolated_integration_stack
    app, (admin, _, _, _, _, _, scope) = prepare(stack, monkeypatch, tmp_path)
    world_grant(admin, scope)
    clock = admin.get(clock_path(scope)).get_json()["clock"]
    api_command(
        admin,
        scope,
        "tabletop.clock.configure",
        {
            "expected_epoch": clock["epoch"],
            "executor_actor_id": clock["executor_actor_id"],
            "paused": False,
            "wall_time": NOW.isoformat(),
        },
        "start-awaiting-outcome",
    )
    scout, witness = str(uuid.uuid4()), str(uuid.uuid4())
    plan = task_body(
        scope,
        "await-witness",
        [
            {
                "tool": "tabletop.entity.spawn",
                "parameters": {"entity_id": scout, "entity_type": "NPC", "name": "Scout"},
            }
        ],
    )
    plan["outcome"] = {
        "conditions": [{"kind": "BODY_ALIVE", "entity_id": witness}],
        "wait_until_seconds": 100,
    }
    task = submit_task(admin, scope, plan)
    url = f"{task_path(scope)}/{task['task_id']}"
    runner = app.extensions["operator_task_runner"]
    runner.limits = OperatorRunLimits(verification_polls=2)
    assert runner.run_once() == 1
    assert runner.run_once() == 1
    awaiting = admin.get(url).get_json()
    assert awaiting["status"] == "QUEUED" and awaiting["progress"]["attempts"] == 1
    assert len(awaiting["progress"]["receipts"]) == 1
    prior = awaiting["progress"]["receipts"][0]

    restarted, manager = fresh_client(tmp_path)
    loop = restarted.extensions["operator_task_runner"]
    loop.limits = OperatorRunLimits(verification_polls=2)
    ready_to_poll(stack, url)
    assert loop.run_once() == 1
    failed = manager.get(url).get_json()
    assert failed["status"] == "BLOCKED" and failed["progress"]["attempts"] == 2
    assert failed["progress"]["failure"] == "verification_wait_limit"
    assert failed["progress"]["receipts"] == [prior]

    api_command(
        manager,
        scope,
        "tabletop.entity.spawn",
        {"entity_id": witness, "entity_type": "NPC", "name": "Witness"},
        "witness-arrives",
    )
    assert manager.post(url + "/retry").status_code == 200
    assert loop.run_once() == 1
    finished = manager.get(url).get_json()
    assert finished["status"] == "COMPLETED"
    assert finished["progress"]["receipts"][0] == prior
    assert finished["progress"]["receipts"][-1]["receipt"]["status"] == "DONE"


def test_archived_planning_scope_blocks_the_queued_task_without_calling_the_provider(
    isolated_integration_stack, monkeypatch, tmp_path
):
    stack = isolated_integration_stack
    app, (admin, _, _, _, _, _, scope) = prepare(stack, monkeypatch, tmp_path)
    world_grant(admin, scope)
    queued = submit_task(admin, scope, natural(scope, "Check the guard", "archived-planning"))
    checkpoint = manual_capture(admin, scope)
    revision = request_for(checkpoint)
    path = revision_path(scope)
    assert admin.post(path, json=revision).status_code == 200
    activated = admin.post(f"{path}/{revision['request_id']}/activate")
    assert activated.status_code == 200, activated.get_json()
    assert activated.get_json()["receipt"]["branch_id"] != scope["branch_id"]

    provider = OperatorFixture()
    runner = app.extensions["operator_task_runner"]
    runner.provider = provider
    assert runner.run_once() == 1
    status = admin.get(f"{task_path(scope)}/{queued['task_id']}").get_json()
    assert (
        status["status"] == "BLOCKED"
        and status["progress"]["failure"] == "operator_timeline_changed"
    )
    assert runner.run_once() == 0 and provider.requests == []
    with transaction(dsn=stack.admin_url) as conn, conn.cursor() as cursor:
        cursor.execute("SELECT count(*) FROM sim.campaign_planning_reservations")
        assert cursor.fetchone() == (0,)


def test_036_upgrades_existing_task_queue_without_rewriting_tasks(
    integration_stack, monkeypatch, tmp_path
):
    name = "ttdm_planning_upgrade_" + uuid.uuid4().hex
    owner = make_dsn(integration_stack.admin_url, dbname=name)
    runtime = make_dsn(integration_stack.database_url, dbname=name)
    migrations = discover(Path(__file__).resolve().parents[2] / "infra/sql/migrations")
    prior = tmp_path / "prior"
    prior.mkdir()
    for item in migrations[:35]:
        shutil.copy2(item.path, prior)
    with closing(psycopg2.connect(integration_stack.admin_url)) as maintenance:
        maintenance.autocommit = True
        with maintenance.cursor() as cursor:
            cursor.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
        try:
            assert migrate(owner, prior) == 35
            _, (admin, _, _, _, _, _, scope) = prepare(
                replace(integration_stack, admin_url=owner, database_url=runtime),
                monkeypatch,
                tmp_path,
            )
            world_grant(admin, scope)
            task = submit_task(admin, scope, natural(scope, "Check the watch", "before-upgrade"))
            shutil.copy2(migrations[35].path, prior)
            assert migrate(owner, prior) == 1 and migrate(owner, prior) == 0
            _, manager = fresh_client(tmp_path)
            assert manager.get(f"{task_path(scope)}/{task['task_id']}").get_json() == task
            world = uuid.UUID(scope["world_id"])
            queue = PostgresOperatorTasks(runtime)
            lease = queue.claim(world, principal_id(world))
            assert lease is not None and queue.reserve_planning_call(lease, 1) == "RESERVED"
        finally:
            with maintenance.cursor() as cursor:
                cursor.execute(
                    sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(name))
                )
