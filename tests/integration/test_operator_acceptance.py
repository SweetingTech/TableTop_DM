from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
import uuid
from contextlib import closing, contextmanager
from datetime import timedelta
from pathlib import Path

import psycopg2
import pytest
from psycopg2.extras import RealDictCursor

from domains.tabletop.campaign.faction_plans import STOCKS
from domains.tabletop.campaign.operator.principal import principal_id
from domains.tabletop.campaign.protection import PROTECTIONS
from domains.tabletop.campaign.setup import SETUP
from domains.tabletop.campaign.story import CONFIGURE, DIRECTOR
from domains.tabletop.world_time import read_clock
from kernel.database import transaction
from tests.integration.test_campaign_corrections import spawn, state_at
from tests.integration.test_campaign_protection import bolt
from tests.integration.test_clean_boot import _runtime_output, _stop_runtime
from tests.integration.test_operator_planning import OperatorFixture, natural
from tests.integration.test_operator_tasks import submit_task, task_path, world_grant
from tests.integration.test_relationship_snapshot_repairs import fresh_client
from tests.integration.test_world_time import prepare
from tests.unit.cognition.test_deliberation_transport import model_server
from tests.unit.kernel.test_campaign_checkpoint_holds import hold_path
from tests.unit.kernel.test_campaign_operator_principal import grant_path
from tests.unit.kernel.test_population_runtime_api import seed_routine
from tests.unit.kernel.test_quest_evidence_api import accepted, configure_quest
from tests.unit.kernel.test_world_time import NOW, api_command
from tests.unit.tabletop.test_campaign_protection import parameters as protection
from tests.unit.tabletop.test_campaign_story import adventure

pytestmark = pytest.mark.integration
operator_model_server = model_server


def tool(name, **parameters):
    return {"tool": name, "parameters": parameters}


def instruct(client, scope, instruction, key, *, outcome=None):
    task = submit_task(client, scope, natural(scope, instruction, key, outcome=outcome))
    return f"{task_path(scope)}/{task['task_id']}"


def task_read(client, url, state):
    task = client.get(url).get_json()
    assert task["status"] == state, task
    return task


def ready_to_poll(stack, url):
    with transaction(dsn=stack.admin_url) as connection, connection.cursor() as cursor:
        cursor.execute(
            "UPDATE sim.campaign_operator_tasks "
            "SET available_at=clock_timestamp() WHERE task_id=%s",
            (url.rsplit("/", 1)[-1],),
        )


@contextmanager
def operator_process(stack, artifact_root, *, endpoint=None):
    env = {key: value for key, value in os.environ.items() if not key.startswith("TTDM_OPERATOR_")}
    env.update(
        DATABASE_URL=stack.database_url,
        REDIS_URL=stack.redis_url,
        TTDM_ARTIFACT_ROOT=str(artifact_root),
        TTDM_OPERATOR_MODE="off",
    )
    if endpoint is not None:
        env.update(
            TTDM_OPERATOR_MODE="openai-compatible",
            TTDM_OPERATOR_BASE_URL=endpoint,
            TTDM_OPERATOR_MODEL="campaign-fixture",
        )
    with tempfile.TemporaryFile(mode="w+t", encoding="utf-8") as output:
        process = subprocess.Popen(
            [sys.executable, "main.py", "operator-runner"],
            cwd=Path(__file__).resolve().parents[2],
            env=env,
            stdout=output,
            stderr=subprocess.STDOUT,
            text=True,
        )
        process.runtime_output = output
        try:
            yield process
        finally:
            _stop_runtime(process)


def wait_for_task(process, client, url, predicate, *, timeout=45):
    until = time.monotonic() + timeout
    while time.monotonic() < until:
        if process.poll() is not None:
            pytest.fail(f"operator worker exited early: {_runtime_output(process)}")
        task = client.get(url).get_json()
        if predicate(task):
            return task
        if task["status"] in {"FAILED", "BLOCKED", "CANCELLED"}:
            pytest.fail(f"operator task stopped: {task}")
        time.sleep(0.2)
    pytest.fail(f"operator task timed out: {task}\n{_runtime_output(process)}")


def test_natural_world_setup_and_run_until_actual_capital_arrival(
    isolated_integration_stack, monkeypatch, tmp_path
):
    monkeypatch.setenv("TTDM_OPERATOR_MODE", "off")
    stack = isolated_integration_stack
    app, (admin, player, card, path, _, _, scope) = prepare(stack, monkeypatch, tmp_path)
    world_grant(admin, scope)
    world, _ = adventure(card["entity_id"])
    capital = world["locations"][0]["zone_id"]
    world["locations"][0]["name"] = "Capital"
    courier = spawn(
        admin, scope, app.extensions["demo_ids"]["actor_id"], "Courier", hp=10, max_hp=10
    )
    gate = str(uuid.uuid4())
    api_command(
        admin,
        scope,
        "tabletop.entity.spawn",
        {"entity_id": gate, "name": "Capital Gate", "entity_type": "LANDMARK"},
        "capital-gate",
    )
    world["placements"].append({"entity_id": courier, "zone_id": capital, "x": 20, "y": 20})
    world["placements"].append({"entity_id": gate, "zone_id": capital, "x": 23, "y": 20})
    world["factions"].append({"faction_id": "wardens", "name": "Capital Wardens"})
    factions = ["boats", "guild", "wardens"]
    world["conflicts"][0]["factions"] = factions
    rivalry = tool(
        "world.verify", conditions=[{"kind": "FACTION_RIVALRY", "faction_ids": factions}]
    )
    destination = {"entity_id": courier, "zone_id": capital, "point": {"x": 23, "y": 20}}
    initial = read_clock(state_at(app, scope))
    assert initial is not None
    provider = OperatorFixture(
        *({"steps": [{"tool": "world.inspect"}]} for _ in range(3)),
        {"steps": [{"tool": "world.inspect"}, rivalry]},
        {"steps": [tool(SETUP, definition=world), rivalry]},
        {
            "steps": [
                tool(
                    "tabletop.clock.configure",
                    expected_epoch=initial.epoch,
                    executor_actor_id=str(initial.executor_actor_id),
                    wall_time=NOW.isoformat(),
                    paused=False,
                    seconds_per_tick=30,
                    until_arrival=destination,
                ),
            ]
        },
    )
    runner = app.extensions["operator_task_runner"]
    runner.provider = provider
    inspection = instruct(admin, scope, "Create three rival factions", "inspect-instead-of-create")
    before = state_at(app, scope).state_hash
    for retry in (1, 2):
        assert runner.run_once() == 1
        pending = task_read(admin, inspection, "QUEUED")["progress"]
        assert pending["planning_issue"] == "invalid_plan"
        assert pending["planning_retries"] == retry and pending["receipts"] == []
        assert state_at(app, scope).state_hash == before
        ready_to_poll(stack, inspection)
    assert runner.run_once() == 1
    rejection = task_read(admin, inspection, "BLOCKED")["progress"]
    assert rejection["failure"] == "invalid_operator_plan" and rejection["receipts"] == []
    assert state_at(app, scope).state_hash == before

    premature = instruct(
        admin,
        scope,
        "Check that three rival factions exist",
        "before-factions",
        outcome=rivalry["parameters"],
    )
    for _ in range(3):
        assert runner.run_once() == 1
    blocked = task_read(admin, premature, "BLOCKED")["progress"]
    assert blocked["failed_step"] == 2 and blocked["failure"] == "postcondition_unmet"
    assert not blocked["last_receipt"]["output"]["checks"][0]["matched"]
    assert len(blocked["receipts"]) == 1

    create = instruct(admin, scope, "Create three rival factions", "three-rival-factions")
    for _ in range(3):
        assert runner.run_once() == 1
    established = task_read(admin, create, "COMPLETED")["progress"]["receipts"]
    assert [row["verification"] for row in established] == [
        "COMMITTED_EVENT",
        "AUTHORITATIVE_READ",
    ]
    faction_result = established[1]["receipt"]
    assert faction_result["state_hash"] == state_at(app, scope).state_hash
    assert faction_result["output"]["checks"][0]["observed"] == {
        "factions": factions,
        "new_factions": factions,
        "rivalries": [["boats", "guild"], ["boats", "wardens"], ["guild", "wardens"]],
    }
    assert admin.post(premature + "/retry").status_code == 200
    assert runner.run_once() == 1
    recovered = task_read(admin, premature, "COMPLETED")["progress"]
    assert recovered["receipts"][0] == blocked["receipts"][0]
    assert recovered["failed_step"] is None and recovered["failure"] is None

    seed_routine(app, admin, scope, courier)
    api_command(
        admin,
        scope,
        "tabletop.routine.configure",
        {
            "entity_id": courier,
            "expected_version": 1,
            "work_seconds": 120,
            "rest_seconds": 60,
            "hunger_limit": 10000,
            "fatigue_limit": 10000,
            "life": {
                "home": {"zone_id": capital, "x": 20, "y": 20},
                "workplace": {"zone_id": capital, "x": 23, "y": 20},
                "step_seconds": 2,
                "sleep_start_seconds": 600,
                "sleep_seconds": 60,
            },
        },
        "capital-route",
    )
    travel = instruct(admin, scope, "Run until the courier reaches the capital gate", "capital")
    for _ in range(3):
        assert runner.run_once() == 1
    waiting = task_read(admin, travel, "QUEUED")["progress"]
    assert waiting["last_receipt"]["status"] == "PENDING"
    assert not waiting["last_receipt"]["output"]["checks"][0]["matched"]
    context = provider.requests[-1]
    assert context.facts["zones"][capital]["name"] == "Capital"
    assert context.outcome.model_dump(mode="json", exclude_defaults=True) == {
        "conditions": [{"kind": "CLOCK_ARRIVAL", "target": destination}]
    }

    restarted, manager = fresh_client(tmp_path)
    assert restarted.extensions["operator_task_runner"].provider is None
    world_runner = restarted.extensions["world_runner"]
    assert world_runner.run_once(NOW + timedelta(seconds=1)) == 1
    assert world_runner.run_once(NOW + timedelta(seconds=2)) == 0
    reached = state_at(restarted, scope)
    clock = read_clock(reached)
    assert clock is not None and clock.paused and clock.seconds == clock.arrived_at == 6
    assert reached.projections["tabletop.spatial.positions"][courier]["x"] == 23
    assert reached.projections["tabletop.spatial.positions"][card["entity_id"]]["x"] == 11
    ready_to_poll(stack, travel)
    assert restarted.extensions["operator_task_runner"].run_once() == 1
    observed = task_read(manager, travel, "COMPLETED")["progress"]["receipts"][1]["receipt"]
    assert observed["state_hash"] == reached.state_hash
    assert observed["output"]["checks"][0]["observed"] == {"arrived_at": 6}
    assert [request.repair for request in provider.requests] == [
        None,
        "invalid_plan",
        "invalid_plan",
        None,
        None,
        None,
    ]
    assert player.get(travel).status_code == 403
    assert "Run until the courier" not in player.get(path + "/scene").get_data(as_text=True)
    replay = manager.get(f"/api/v2/branches/{scope['branch_id']}/replay").get_json()
    assert replay["verified"] and replay["state_hash"] == reached.state_hash


def test_natural_rewind_protect_and_continue_survives_worker_restart(
    isolated_integration_stack, monkeypatch, tmp_path, operator_model_server
):
    monkeypatch.setenv("TTDM_OPERATOR_MODE", "off")
    stack = isolated_integration_stack
    app, (manager, player, card, path, _, _, base) = prepare(stack, monkeypatch, tmp_path)
    grant = manager.put(
        grant_path(base["world_id"]), json={"enabled": True, "allow_revision": True}
    )
    assert grant.status_code == 200, grant.get_json()
    actor = app.extensions["demo_ids"]["actor_id"]
    giver = spawn(manager, base, actor, "Ferryman", x=1, y=1, hp=2, max_hp=6, gold=10)
    raiders = [
        spawn(
            manager,
            base,
            actor,
            f"Raider {index}",
            x=index - 1,
            y=2,
            hp=10,
            max_hp=10,
            mana=8,
            max_mana=8,
            known_spells=["ARCANE_BOLT"],
        )
        for index in range(4)
    ]
    definition, story = adventure(card["entity_id"])
    definition["placements"] = []
    api_command(manager, base, SETUP, {"definition": definition}, "raid-world")
    api_command(manager, base, CONFIGURE, {"definition": story}, "raid-story")
    saltworks = story["set_pieces"][0]["location_id"]
    quest = configure_quest(
        manager,
        base,
        giver,
        [{"kind": "MOVE", "description": "Check the crossing", "x": -1, "y": 0}],
    )
    accepted(player, base, card, quest)
    hold = hold_path(base)
    hold_id = str(uuid.uuid4())
    assert manager.post(hold, json={"request_id": hold_id}).get_json()["status"] == "READY"
    capture = manager.post(hold + f"/{hold_id}/capture", json={"label": "Before the raid"})
    assert capture.status_code == 200, capture.get_json()
    checkpoint = capture.get_json()["manifest"]["checkpoint_id"]
    assert manager.post(hold + f"/{hold_id}/release").status_code == 200
    api_command(
        manager,
        base,
        "tabletop.clock.advance",
        {"expected_epoch": 1, "expected_seconds": 0, "to_seconds": 20},
        "archived-raid",
    )
    deaths = set()
    for index, raider in enumerate(raiders):
        hit = bolt(manager, base, raider, giver, f"archived-hit-{index}")
        assert hit.status_code == 200, hit.get_json()
        deaths.add(hit.get_json()["event"]["event_id"])
    archived = state_at(app, base)
    assert archived.projections["tabletop.entities"][giver]["dead"]
    assert archived.projections[STOCKS][saltworks]["resources"]["salt"] == 6

    revision_id = str(uuid.uuid4())
    private_instruction = "Return before the raid, keep the Ferryman alive, continue"
    endpoint, requests, replies = operator_model_server
    outcome = {
        "conditions": [
            {
                "kind": "RESTORED_CHECKPOINT",
                "checkpoint_id": checkpoint,
                "source_branch_id": base["branch_id"],
            },
            {"kind": "BODY_ALIVE", "entity_id": giver},
            {"kind": "BODY_PROTECTED", "entity_id": giver},
            {"kind": "CLOCK_RUNNING"},
            {"kind": "STORY_STAGE", "scene_id": "first_raid", "stage": "COMPLETED"},
        ],
        "wait_until_seconds": story["set_pieces"][0]["deadline_seconds"],
    }
    plan = {
        "steps": [
            tool(
                "revision.prepare",
                request_id=revision_id,
                expected_epoch=0,
                source_checkpoint_id=checkpoint,
                source_live_run_id=base["run_id"],
                reason=private_instruction,
            ),
            tool("revision.activate", request_id=revision_id),
            tool("tabletop.protection.configure", **protection(giver)),
            {
                **tool(
                    "revision.resume",
                    revision_request_id=revision_id,
                    request_id=str(uuid.uuid4()),
                    expected_epoch=1,
                ),
                "branch": "ORIGINAL",
            },
        ]
    }
    replies.append(
        (200, {"choices": [{"finish_reason": "stop", "message": {"content": json.dumps(plan)}}]})
    )
    url = instruct(manager, base, private_instruction, "return-protect-continue")
    with operator_process(stack, tmp_path, endpoint=endpoint) as first:
        waiting = wait_for_task(
            first,
            manager,
            url,
            lambda row: (
                (row["progress"]["last_receipt"] or {}).get("status") == "PENDING"
                and len(row["progress"]["receipts"]) == 4
            ),
        )
    assert first.poll() is not None
    assert len(requests) == 1
    endpoint_path, payload = requests[0]
    assert endpoint_path == "/v1/chat/completions"
    context = json.loads(payload["messages"][1]["content"])
    assert context["facts"]["checkpoints"] == [
        {"label": "Before the raid", "checkpoint_id": checkpoint, "seconds": 0}
    ]
    pending = waiting["progress"]
    assert pending["plan"]["outcome"] == outcome
    assert [check["matched"] for check in pending["last_receipt"]["output"]["checks"]] == [
        True,
        True,
        True,
        True,
        False,
    ]
    successor = {
        "world_id": base["world_id"],
        "branch_id": pending["active_branch_id"],
        "run_id": pending["active_run_id"],
    }
    assert successor["branch_id"] != base["branch_id"]
    assert not state_at(app, successor).projections["tabletop.entities"][giver].get("dead")

    restarted, operator = fresh_client(tmp_path)
    shielded = state_at(restarted, successor)
    assert giver in shielded.projections[PROTECTIONS]
    hit = bolt(operator, successor, raiders[0], giver, "replayed-raid-hit")
    assert hit.status_code == 200, hit.get_json()
    assert hit.get_json()["event"]["payload"]["power"] == 1
    clock = read_clock(state_at(restarted, successor))
    assert clock is not None and not clock.paused and clock.seconds == 0
    with operator_process(stack, tmp_path) as second:
        assert second.pid != first.pid
        world_runner = restarted.extensions["world_runner"]
        for shift in range(5):
            assert world_runner.run_once(clock.next_due + timedelta(seconds=shift)) == 1
        completed = wait_for_task(
            second, operator, url, lambda row: row["status"] == "COMPLETED", timeout=85
        )["progress"]
    assert second.poll() is not None and len(requests) == 1
    assert len(completed["receipts"]) == 5
    assert completed["receipts"][:4] == pending["receipts"]
    assert completed["plan"] == pending["plan"]
    proof = completed["receipts"][-1]["receipt"]
    assert [check["observed"] for check in proof["output"]["checks"]] == [
        {"checkpoint_id": checkpoint, "source_branch_id": base["branch_id"]},
        {"alive": True, "hp": 1},
        {"protected": True},
        {"running": True},
        {"stage": "COMPLETED"},
    ]
    restored = state_at(restarted, successor)
    assert proof["state_hash"] == restored.state_hash
    raid = restored.projections[DIRECTOR]["singleton"]["scenes"]["first_raid"]
    assert raid["stage"] == "COMPLETED"
    assert restored.projections[STOCKS][saltworks]["resources"]["salt"] == 6
    assert state_at(restarted, base).state_hash == archived.state_hash
    successor_path = path.replace(base["branch_id"], successor["branch_id"])
    scene = player.get(successor_path + "/scene").get_json()
    assert private_instruction not in str(scene)
    assert not {row["source_event_id"] for row in scene["recent_observations"]} & deaths


def test_035_backfills_only_existing_enabled_timeline_grants(
    isolated_integration_stack, monkeypatch, tmp_path
):
    stack = isolated_integration_stack
    _, (manager, _, _, _, _, _, base) = prepare(stack, monkeypatch, tmp_path)
    ordinary = manager.post("/api/v2/worlds", json={"name": "Ordinary operator"}).get_json()
    assert (
        manager.put(
            grant_path(base["world_id"]), json={"enabled": True, "allow_revision": True}
        ).status_code
        == 200
    )
    world_grant(manager, ordinary)
    selected = str(principal_id(uuid.UUID(base["world_id"])))
    control = str(principal_id(uuid.UUID(ordinary["world_id"])))
    required = ("entity.read.secret", "mind.write.all")
    directory = Path(__file__).resolve().parents[2] / "infra" / "sql" / "migrations"
    migration = (directory / "035_campaign_operator_timeline_grant.sql").read_text(encoding="utf-8")
    with closing(psycopg2.connect(stack.admin_url)) as connection:
        with connection.cursor(cursor_factory=RealDictCursor) as cursor:
            # Recreate the optional grants present at the end of migration 034.
            cursor.execute(
                "DELETE FROM sim.actor_capabilities WHERE actor_id=%s AND capability IN %s",
                (selected, required),
            )
            connection.commit()
            cursor.execute(migration)
            connection.rollback()
            table = "sim.actor_capabilities"
            query = (
                f"SELECT actor_id,capability FROM {table} "
                "WHERE actor_id IN %s AND capability IN %s ORDER BY capability"
            )
            cursor.execute(query, ((selected, control), required))
            assert cursor.fetchall() == []
            cursor.execute(migration)
            cursor.execute(migration)
            cursor.execute(query, ((selected, control), required))
            assert [(row["actor_id"], row["capability"]) for row in cursor] == [
                (selected, capability) for capability in required
            ]
            cursor.execute(
                "SELECT 1 FROM sim.actor_capabilities "
                "WHERE actor_id=%s AND capability='canonical.promote'",
                (selected,),
            )
            assert cursor.fetchone() is None
            connection.commit()
