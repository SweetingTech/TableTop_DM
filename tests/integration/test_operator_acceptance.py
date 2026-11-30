from __future__ import annotations

import uuid
from contextlib import closing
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
from tests.integration.test_operator_planning import OperatorFixture, natural
from tests.integration.test_operator_tasks import submit_task, task_path, world_grant
from tests.integration.test_relationship_snapshot_repairs import fresh_client
from tests.integration.test_world_time import prepare
from tests.unit.kernel.test_campaign_checkpoint_holds import hold_path
from tests.unit.kernel.test_campaign_operator_principal import grant_path
from tests.unit.kernel.test_population_runtime_api import seed_routine
from tests.unit.kernel.test_quest_evidence_api import accepted, configure_quest
from tests.unit.kernel.test_world_time import NOW, api_command
from tests.unit.tabletop.test_campaign_protection import parameters as protection
from tests.unit.tabletop.test_campaign_story import adventure

pytestmark = pytest.mark.integration


def tool(name, **parameters):
    return {"tool": name, "parameters": parameters}


def instruct(client, scope, instruction, key):
    task = submit_task(client, scope, natural(scope, instruction, key))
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


def test_natural_world_setup_and_run_until_actual_capital_arrival(
    isolated_integration_stack, monkeypatch, tmp_path
):
    monkeypatch.setenv("TTDM_OPERATOR_MODE", "off")
    stack = isolated_integration_stack
    app, (admin, player, card, path, _, courier, scope) = prepare(stack, monkeypatch, tmp_path)
    world_grant(admin, scope)
    world, _ = adventure(card["entity_id"])
    capital = world["locations"][0]["zone_id"]
    world["locations"][0]["name"] = "Capital"
    world["placements"].append({"entity_id": courier, "zone_id": capital, "x": 20, "y": 20})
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
                tool(
                    "world.verify",
                    conditions=[{"kind": "CLOCK_ARRIVAL", "target": destination}],
                    wait_until_seconds=30,
                ),
            ]
        },
    )
    runner = app.extensions["operator_task_runner"]
    runner.provider = provider
    premature = instruct(admin, scope, "Check that three rival factions exist", "before-factions")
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
    assert provider.requests[-1].facts["zones"][capital]["name"] == "Capital"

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
    assert len(provider.requests) == 3
    assert player.get(travel).status_code == 403
    assert "Run until the courier" not in player.get(path + "/scene").get_data(as_text=True)
    replay = manager.get(f"/api/v2/branches/{scope['branch_id']}/replay").get_json()
    assert replay["verified"] and replay["state_hash"] == reached.state_hash


def test_natural_rewind_protect_and_continue_survives_worker_restart(
    isolated_integration_stack, monkeypatch, tmp_path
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
    provider = OperatorFixture(
        {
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
                tool(
                    "world.verify",
                    conditions=[
                        {"kind": "BODY_ALIVE", "entity_id": giver},
                        {"kind": "CLOCK_RUNNING"},
                        {"kind": "STORY_STAGE", "scene_id": "first_raid", "stage": "COMPLETED"},
                    ],
                    wait_until_seconds=19,
                ),
            ]
        }
    )
    runner = app.extensions["operator_task_runner"]
    runner.provider = provider
    url = instruct(manager, base, private_instruction, "return-protect-continue")
    for _ in range(3):
        assert runner.run_once() == 1
    pending = task_read(manager, url, "QUEUED")["progress"]
    assert len(pending["receipts"]) == 2
    assert provider.requests[0].facts["checkpoints"] == [
        {"label": "Before the raid", "checkpoint_id": checkpoint, "seconds": 0}
    ]
    successor = {
        "world_id": base["world_id"],
        "branch_id": pending["active_branch_id"],
        "run_id": pending["active_run_id"],
    }
    assert successor["branch_id"] != base["branch_id"]
    assert not state_at(app, successor).projections["tabletop.entities"][giver].get("dead")

    restarted, operator = fresh_client(tmp_path)
    resumed = restarted.extensions["operator_task_runner"]
    assert resumed.provider is None and len(provider.requests) == 1
    assert resumed.run_once() == 1 and resumed.run_once() == 1
    shielded = state_at(restarted, successor)
    assert giver in shielded.projections[PROTECTIONS]
    hit = bolt(operator, successor, raiders[0], giver, "replayed-raid-hit")
    assert hit.status_code == 200, hit.get_json()
    assert hit.get_json()["event"]["payload"]["power"] == 1
    assert resumed.run_once() == 1
    assert task_read(operator, url, "QUEUED")["progress"]["last_receipt"]["status"] == "PENDING"
    clock = read_clock(state_at(restarted, successor))
    assert clock is not None and not clock.paused and clock.seconds == 0
    world_runner = restarted.extensions["world_runner"]
    for second in range(5):
        assert world_runner.run_once(clock.next_due + timedelta(seconds=second)) == 1
    ready_to_poll(stack, url)
    assert resumed.run_once() == 1 and resumed.run_once() == 0
    completed = task_read(operator, url, "COMPLETED")["progress"]
    assert len(completed["receipts"]) == 5
    proof = completed["receipts"][-1]["receipt"]
    assert [check["observed"] for check in proof["output"]["checks"]] == [
        {"alive": True, "hp": 1},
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
