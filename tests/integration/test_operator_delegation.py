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
from domains.tabletop.campaign.operator.tasks import DelegationRequest, TaskLeaseLost
from infra.migrate import discover, migrate
from kernel.database import transaction
from tests.integration.test_operator_tasks import submit_task, task_body, task_path, world_grant
from tests.integration.test_relationship_snapshot_repairs import fresh_client
from tests.integration.test_world_time import prepare

pytestmark = pytest.mark.integration


def delegated(steps):
    return {
        "tool": "task.delegate",
        "parameters": {"instruction": "District survey", "steps": steps},
    }


def test_delegated_child_outlives_parent_worker_and_is_verified_once(
    isolated_integration_stack, monkeypatch, tmp_path
):
    stack = isolated_integration_stack
    app, (admin, player, _, _, _, _, scope) = prepare(stack, monkeypatch, tmp_path)
    world = uuid.UUID(scope["world_id"])
    actor = principal_id(world)
    world_grant(admin, scope)
    courier = str(uuid.uuid4())
    plan = delegated(
        [
            {
                "tool": "tabletop.entity.spawn",
                "parameters": {"entity_id": courier, "name": "Courier", "entity_type": "NPC"},
            }
        ]
    )
    submitted = submit_task(admin, scope, task_body(scope, "district-survey", [plan]))
    runner = app.extensions["operator_task_runner"]
    lease = runner.queue.claim(world, actor)
    assert lease is not None
    request = DelegationRequest.model_validate(plan["parameters"])
    created = runner.queue.delegate(lease, 1, request)
    assert created.parent_task_id == lease.task.task_id and created.delegated_step == 1
    assert created.branch_id == uuid.UUID(scope["branch_id"]) and created.operator_actor_id == actor
    assert runner.queue.delegate(lease, 1, request) == created
    child_url = f"{task_path(scope)}/{created.task_id}"
    assert player.get(child_url).status_code == 403
    with transaction(actor_id=actor, dsn=stack.database_url) as connection:
        with connection.cursor() as cursor, pytest.raises(psycopg2.errors.InsufficientPrivilege):
            cursor.execute(
                """
                INSERT INTO sim.campaign_operator_tasks
                  (task_id,world_id,branch_id,run_id,requester_actor_id,operator_actor_id,
                   idempotency_key,request_hash,request,progress,status,parent_task_id,delegated_step)
                SELECT %s,world_id,branch_id,run_id,requester_actor_id,operator_actor_id,
                   'unbounded-child',request_hash,request,progress,'QUEUED',NULL,NULL
                FROM sim.campaign_operator_tasks WHERE task_id=%s
                """,
                (str(uuid.uuid4()), str(created.task_id)),
            )
        connection.rollback()
    with transaction(dsn=stack.admin_url) as connection, connection.cursor() as cursor:
        cursor.execute(
            "UPDATE sim.campaign_operator_tasks "
            "SET lease_until=clock_timestamp()-interval '1 second' WHERE task_id=%s",
            (submitted["task_id"],),
        )
    with pytest.raises(TaskLeaseLost):
        runner.queue.delegate(lease, 1, request)

    restarted, operator = fresh_client(tmp_path)
    durable = restarted.extensions["operator_task_runner"]
    assert durable.run_once() == 1
    parent_url = f"{task_path(scope)}/{submitted['task_id']}"
    waiting = operator.get(parent_url).get_json()
    assert waiting["progress"]["last_receipt"]["output"]["task_id"] == str(created.task_id)
    assert durable.run_once() == 1
    child = operator.get(child_url).get_json()
    assert child["status"] == "COMPLETED"
    assert child["progress"]["receipts"][0]["verification"] == "COMMITTED_EVENT"
    with transaction(dsn=stack.admin_url) as connection, connection.cursor() as cursor:
        cursor.execute(
            "UPDATE sim.campaign_operator_tasks "
            "SET available_at=clock_timestamp() WHERE task_id=%s",
            (submitted["task_id"],),
        )
    assert durable.run_once() == 1 and durable.run_once() == 0
    parent = operator.get(parent_url).get_json()
    verified = parent["progress"]["receipts"][0]
    assert parent["status"] == "COMPLETED" and verified["verification"] == "DELEGATED_TASK"
    assert verified["receipt"]["output"] == {
        "task_id": str(created.task_id),
        "status": "COMPLETED",
        "verified_steps": 1,
        "failure": None,
    }
    all_tasks = operator.get(task_path(scope)).get_json()["tasks"]
    assert [row["task_id"] for row in all_tasks if row["parent_task_id"]] == [str(created.task_id)]
    with transaction(dsn=stack.admin_url) as connection, connection.cursor() as cursor:
        cursor.execute(
            "SELECT count(*) FROM sim.command_log WHERE (actor_id,idempotency_key)=(%s,%s)",
            (str(actor), f"operator-task:{created.task_id}:1"),
        )
        assert cursor.fetchone() == (1,)


def test_delegation_stays_bounded_and_cancelling_parent_cancels_unstarted_child(
    isolated_integration_stack, monkeypatch, tmp_path
):
    app, (admin, _, _, _, _, _, scope) = prepare(isolated_integration_stack, monkeypatch, tmp_path)
    world_grant(admin, scope)
    read = {"tool": "world.inspect"}
    for steps in (
        [read] * 9,
        [{**read, "branch": "ORIGINAL"}],
        [delegated([read])],
        [{"tool": "revision.activate"}],
        [{"tool": "tabletop.entity.spawn", "parameters": {"unrecognized": True}}],
    ):
        request = task_body(scope, "invalid-delegation", [delegated(steps)])
        assert admin.post(task_path(scope), json=request).status_code == 400
    task = submit_task(admin, scope, task_body(scope, "cancel-delegation", [delegated([read])]))
    runner = app.extensions["operator_task_runner"]
    assert runner.run_once() == 1
    parent_url = f"{task_path(scope)}/{task['task_id']}"
    waiting = admin.get(parent_url).get_json()
    assert waiting["progress"]["last_receipt"]["status"] == "PENDING"
    child = waiting["progress"]["last_receipt"]["output"]["task_id"]
    assert admin.post(parent_url + "/cancel").get_json()["status"] == "CANCELLED"
    assert admin.get(f"{task_path(scope)}/{child}").get_json()["status"] == "CANCELLED"
    assert runner.run_once() == 0


def test_034_upgrade_adds_child_scope_without_changing_existing_tasks(
    integration_stack, monkeypatch, tmp_path
):
    name = "ttdm_delegation_upgrade_" + uuid.uuid4().hex
    stack = integration_stack
    owner = make_dsn(stack.admin_url, dbname=name)
    runtime = make_dsn(stack.database_url, dbname=name)
    migrations = discover(Path(__file__).resolve().parents[2] / "infra/sql/migrations")
    prior = tmp_path / "prior"
    prior.mkdir()
    for item in migrations[:33]:
        shutil.copy2(item.path, prior)
    with closing(psycopg2.connect(stack.admin_url)) as maintenance:
        maintenance.autocommit = True
        with maintenance.cursor() as cursor:
            cursor.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
        try:
            assert migrate(owner, prior) == 33
            _, (admin, _, _, _, _, _, scope) = prepare(
                replace(stack, admin_url=owner, database_url=runtime), monkeypatch, tmp_path
            )
            world = uuid.UUID(scope["world_id"])
            world_grant(admin, scope)
            parent, manager = (
                str(uuid.uuid4()),
                admin.get("/api/v2/auth/session").json["user"]["actor_id"],
            )
            with transaction(dsn=owner) as connection, connection.cursor() as cursor:
                cursor.execute(
                    """
                    INSERT INTO sim.campaign_operator_tasks
                      (task_id,world_id,branch_id,run_id,requester_actor_id,operator_actor_id,
                      idempotency_key,request_hash,request,progress,status)
                    VALUES (%s,%s,%s,%s,%s,%s,'original',%s,'{}','{}','QUEUED')
                    """,
                    (
                        parent,
                        str(world),
                        scope["branch_id"],
                        scope["run_id"],
                        manager,
                        str(principal_id(world)),
                        "a" * 64,
                    ),
                )
            with closing(psycopg2.connect(owner)) as connection, connection.cursor() as cursor:
                cursor.execute(migrations[33].path.read_text(encoding="utf-8"))
                connection.rollback()
                cursor.execute(
                    "SELECT count(*) FROM information_schema.columns WHERE table_schema='sim' "
                    "AND table_name='campaign_operator_tasks' AND column_name='parent_task_id'"
                )
                assert cursor.fetchone() == (0,)
            shutil.copy2(migrations[33].path, prior)
            assert migrate(owner, prior) == 1 and migrate(owner, prior) == 0
            with transaction(dsn=owner) as connection, connection.cursor() as cursor:
                cursor.execute(
                    "SELECT idempotency_key, parent_task_id, delegated_step FROM "
                    "sim.campaign_operator_tasks WHERE task_id=%s",
                    (parent,),
                )
                assert cursor.fetchone() == ("original", None, None)
            with pytest.raises(psycopg2.errors.CheckViolation):
                with transaction(dsn=owner) as connection, connection.cursor() as cursor:
                    cursor.execute(
                        "UPDATE sim.campaign_operator_tasks SET delegated_step=1 WHERE task_id=%s",
                        (parent,),
                    )
        finally:
            with maintenance.cursor() as cursor:
                cursor.execute(
                    sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(name))
                )
