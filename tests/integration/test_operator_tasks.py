from __future__ import annotations

import shutil
import uuid
from contextlib import closing
from dataclasses import replace
from pathlib import Path

import psycopg2
import pytest
from psycopg2 import sql
from psycopg2.extensions import make_dsn

from domains.tabletop.campaign.operator.principal import principal_id
from domains.tabletop.campaign.operator.runner import invocation
from domains.tabletop.campaign.operator.tasks import TaskLeaseLost
from infra.migrate import discover, migrate
from kernel.database import transaction
from tests.integration.test_relationship_snapshot_repairs import fresh_client
from tests.integration.test_world_time import prepare
from tests.unit.kernel.test_action_time_api import advance_clock
from tests.unit.kernel.test_campaign_operator_principal import grant_path
from tests.unit.kernel.test_world_time import NOW, api_command

pytestmark = pytest.mark.integration


def task_path(scope):
    return f"/api/v2/worlds/{scope['world_id']}/operator/tasks"


def task_body(scope, key, steps, depends_on=()):
    return {
        "instruction": f"Private campaign instruction for {key}",
        "idempotency_key": key,
        "branch_id": scope["branch_id"],
        "run_id": scope["run_id"],
        "steps": steps,
        "depends_on": list(depends_on),
    }


def submit_task(client, scope, body):
    response = client.post(task_path(scope), json=body)
    assert response.status_code == 201, response.get_json()
    return response.get_json()


def world_grant(client, scope):
    response = client.put(grant_path(scope["world_id"]), json={"enabled": True})
    assert response.status_code == 200, response.get_json()


def test_operator_waits_for_body_cooldown_and_keeps_verified_steps_once(
    isolated_integration_stack, monkeypatch, tmp_path
):
    from tests.integration.test_operator_acceptance import ready_to_poll

    app, (admin, _, _, _, _, _, scope) = prepare(isolated_integration_stack, monkeypatch, tmp_path)
    world_grant(admin, scope)
    controller = principal_id(uuid.UUID(scope["world_id"]))
    scout = str(uuid.uuid4())
    move = {
        "tool": "tabletop.spatial.move",
        "body_id": scout,
        "parameters": {"dx": 1, "dy": 0},
    }
    steps = [
        {
            "tool": "tabletop.entity.spawn",
            "parameters": {
                "entity_id": scout,
                "entity_type": "NPC",
                "name": "Scout",
                "controller_actor_id": str(controller),
                "public_state": {"speed": 30},
            },
        },
        move,
        move,
    ]
    task = submit_task(admin, scope, task_body(scope, "walk-with-cooldown", steps))
    path = f"{task_path(scope)}/{task['task_id']}"
    runner = app.extensions["operator_task_runner"]
    assert runner.run_once() == 1 and runner.run_once() == 1
    before_wait = admin.get(path).get_json()["progress"]["receipts"]
    assert len(before_wait) == 2
    assert runner.run_once() == 1
    waiting = admin.get(path).get_json()
    assert waiting["status"] == "QUEUED", waiting
    assert waiting["progress"]["attempts"] == 1
    assert waiting["progress"]["receipts"] == before_wait

    advance_clock(admin, scope, 1)
    restarted, manager = fresh_client(tmp_path)
    ready_to_poll(isolated_integration_stack, path)
    assert restarted.extensions["operator_task_runner"].run_once() == 1
    done = manager.get(path).get_json()
    assert done["status"] == "COMPLETED"
    receipts = done["progress"]["receipts"]
    assert done["progress"]["attempts"] == 0 and receipts[:2] == before_wait
    assert receipts[2]["receipt"]["output"]["destination"]["x"] == 2
    with transaction(dsn=isolated_integration_stack.admin_url) as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT idempotency_key FROM sim.command_log WHERE run_id=%s "
                "AND idempotency_key LIKE %s ORDER BY idempotency_key",
                (scope["run_id"], f"operator-task:{task['task_id']}:%"),
            )
            assert [key for (key,) in cursor.fetchall()] == [
                f"operator-task:{task['task_id']}:{i}" for i in (1, 2, 3)
            ]


def test_restart_recovers_a_committed_step_without_duplicate_world_effect(
    isolated_integration_stack, monkeypatch, tmp_path
):
    stack = isolated_integration_stack
    app, (admin, player, _, scene, _, _, scope) = prepare(stack, monkeypatch, tmp_path)
    world = uuid.UUID(scope["world_id"])
    actor = principal_id(world)
    world_grant(admin, scope)
    captain = str(uuid.uuid4())
    body = task_body(
        scope,
        "watch-captain",
        [
            {
                "tool": "tabletop.entity.spawn",
                "parameters": {"entity_id": captain, "name": "Watch captain", "entity_type": "NPC"},
            },
            {"tool": "world.inspect"},
        ],
    )
    assert player.post(task_path(scope), json=body).status_code == 403
    first = submit_task(admin, scope, body)
    repeated = admin.post(task_path(scope), json=body)
    assert repeated.status_code == 200 and repeated.get_json() == first
    assert (
        admin.post(
            task_path(scope), json={**body, "instruction": "Different instruction"}
        ).status_code
        == 409
    )
    task_url = f"{task_path(scope)}/{first['task_id']}"
    assert player.get(task_url).status_code == 403
    runner = app.extensions["operator_task_runner"]
    lease = runner.queue.claim(world, actor)
    assert lease and lease.task.status == "RUNNING"
    assert runner.queue.claim(world, actor) is None
    bound, call = invocation(lease.task, lease.task.request.steps[0], 1)
    committed = runner.tools.execute(bound, "tabletop.entity.spawn", call)
    assert committed.event_id
    with transaction(dsn=stack.admin_url) as connection, connection.cursor() as cursor:
        cursor.execute(
            "UPDATE sim.campaign_operator_tasks "
            "SET lease_until=clock_timestamp()-interval '1 second' WHERE task_id=%s",
            (first["task_id"],),
        )
    with pytest.raises(TaskLeaseLost):
        runner.process(lease)

    restarted, operator = fresh_client(tmp_path)
    durable = restarted.extensions["operator_task_runner"]
    assert durable.run_once() == 1
    partial = operator.get(task_url).get_json()
    assert partial["status"] == "QUEUED"
    assert partial["progress"]["receipts"][0]["receipt"]["event_id"] == str(committed.event_id)
    assert durable.run_once() == 1
    finished = operator.get(task_url)
    assert finished.status_code == 200 and finished.headers["Cache-Control"] == "no-store"
    report = finished.get_json()
    assert report["status"] == "COMPLETED"
    receipts = report["progress"]["receipts"]
    assert [record["verification"] for record in receipts] == [
        "COMMITTED_EVENT",
        "AUTHORITATIVE_READ",
    ]
    assert any(row["entity_id"] == captain for row in receipts[1]["receipt"]["output"]["entities"])
    assert durable.run_once() == 0
    player_scene = player.get(scene + "/scene").get_data(as_text=True)
    assert body["instruction"] not in player_scene and first["task_id"] not in player_scene
    with transaction(dsn=stack.admin_url) as connection, connection.cursor() as cursor:
        cursor.execute(
            "SELECT count(*) FROM sim.command_log "
            "WHERE (run_id,actor_id,idempotency_key)=(%s,%s,%s)",
            (scope["run_id"], str(actor), call.idempotency_key),
        )
        assert cursor.fetchone() == (1,)


def test_dependencies_retry_and_cancel_fence_following_steps(
    isolated_integration_stack, monkeypatch, tmp_path
):
    app, (admin, _, _, _, _, _, scope) = prepare(isolated_integration_stack, monkeypatch, tmp_path)
    world_grant(admin, scope)
    actor = principal_id(uuid.UUID(scope["world_id"]))
    initial = app.extensions["campaign_operator_tools"].snapshot()
    clock = initial.states.get(uuid.UUID(scope["branch_id"])).projections["tabletop.clock"][
        "singleton"
    ]
    advance = {
        "tool": "tabletop.clock.advance",
        "parameters": {"expected_epoch": 2, "expected_seconds": 0, "to_seconds": 5},
    }
    parent = submit_task(admin, scope, task_body(scope, "advance", [advance]))
    child = submit_task(
        admin, scope, task_body(scope, "observe", [{"tool": "world.inspect"}], [parent["task_id"]])
    )
    runner = app.extensions["operator_task_runner"]
    assert runner.run_once() == 1
    parent_url, child_url = (f"{task_path(scope)}/{task['task_id']}" for task in (parent, child))
    assert admin.get(parent_url).get_json()["status"] == "FAILED"
    assert runner.run_once() == 0
    assert admin.get(child_url).get_json()["status"] == "QUEUED"
    api_command(
        admin,
        scope,
        "tabletop.clock.configure",
        {
            "expected_epoch": 1,
            "executor_actor_id": clock["executor_actor_id"],
            "wall_time": NOW.isoformat(),
        },
        "correct-epoch",
    )
    assert admin.post(parent_url + "/retry").get_json()["status"] == "QUEUED"
    assert runner.run_once() == 1 and runner.run_once() == 1
    assert admin.get(parent_url).get_json()["status"] == "COMPLETED"
    assert (
        admin.get(child_url).get_json()["progress"]["receipts"][0]["receipt"]["output"]["clock"][
            "seconds"
        ]
        == 5
    )

    incomplete = submit_task(
        admin,
        scope,
        task_body(scope, "cancelled", [{"tool": "world.inspect"}, {"tool": "world.inspect"}]),
    )
    lease = runner.queue.claim(uuid.UUID(scope["world_id"]), actor)
    assert lease and str(lease.task.task_id) == incomplete["task_id"]
    cancel_url = f"{task_path(scope)}/{incomplete['task_id']}/cancel"
    requested = admin.post(cancel_url).get_json()
    assert requested["cancel_requested"] and requested["status"] == "RUNNING"
    stopped = runner.process(lease)
    assert stopped.status == "CANCELLED" and len(stopped.progress.receipts) == 1
    assert runner.run_once() == 0
    missing = task_body(
        scope, "missing-prerequisite", [{"tool": "world.inspect"}], [str(uuid.uuid4())]
    )
    assert admin.post(task_path(scope), json=missing).status_code == 400
    assert all(
        task["request"]["idempotency_key"] != "missing-prerequisite"
        for task in admin.get(task_path(scope)).get_json()["tasks"]
    )


def test_033_upgrade_retains_existing_world_grant_and_enforces_task_constraints(
    integration_stack, monkeypatch, tmp_path
):
    name = "ttdm_operator_upgrade_" + uuid.uuid4().hex
    stack = integration_stack
    owner = make_dsn(stack.admin_url, dbname=name)
    runtime = make_dsn(stack.database_url, dbname=name)
    prior_stack = replace(stack, admin_url=owner, database_url=runtime)
    migrations = Path(__file__).resolve().parents[2] / "infra/sql/migrations"
    prior = tmp_path / "prior"
    prior.mkdir()
    for item in discover(migrations)[:32]:
        shutil.copy2(item.path, prior)

    with closing(psycopg2.connect(stack.admin_url)) as maintenance:
        maintenance.autocommit = True
        with maintenance.cursor() as cursor:
            cursor.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
        try:
            assert migrate(owner, prior) == 32
            _, (admin, player, _, _, _, _, scope) = prepare(prior_stack, monkeypatch, tmp_path)
            world_grant(admin, scope)
            grant = admin.get(grant_path(scope["world_id"])).get_json()
            migration = migrations / "033_campaign_operator_tasks.sql"
            with closing(psycopg2.connect(owner)) as connection, connection.cursor() as cursor:
                cursor.execute(migration.read_text(encoding="utf-8"))
                connection.rollback()
                cursor.execute("SELECT to_regclass('sim.campaign_operator_tasks')")
                assert cursor.fetchone() == (None,)
            shutil.copy2(migration, prior)
            assert migrate(owner, prior) == 1 and migrate(owner, prior) == 0
            shutil.copy2(migrations / "034_campaign_operator_delegations.sql", prior)
            assert migrate(owner, prior) == 1 and migrate(owner, prior) == 0
            restarted, operator = fresh_client(tmp_path)
            assert operator.get(grant_path(scope["world_id"])).get_json() == grant
            task = submit_task(
                operator, scope, task_body(scope, "upgrade-check", [{"tool": "world.inspect"}])
            )
            assert restarted.extensions["operator_task_runner"].run_once() == 1
            actor = uuid.UUID(player.get("/api/v2/auth/session").get_json()["user"]["actor_id"])
            with transaction(actor_id=actor, dsn=runtime) as connection:
                with connection.cursor() as cursor:
                    cursor.execute("SELECT count(*) FROM sim.campaign_operator_tasks")
                    assert cursor.fetchone() == (0,)
            with pytest.raises(psycopg2.errors.CheckViolation):
                with transaction(dsn=owner) as connection, connection.cursor() as cursor:
                    cursor.execute(
                        "UPDATE sim.campaign_operator_tasks SET status='RUNNING' WHERE task_id=%s",
                        (task["task_id"],),
                    )
        finally:
            with maintenance.cursor() as cursor:
                cursor.execute(
                    sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(name))
                )
