from __future__ import annotations

import uuid
from datetime import timedelta

import pytest

from domains.tabletop.action_time import ACTION_TIME
from domains.tabletop.campaign.protection import INTERVENTIONS, PROTECTIONS
from domains.tabletop.recovery import VITALS
from domains.tabletop.world_time import read_clock
from kernel.contracts import CommandProposal
from kernel.database import transaction
from kernel.due_work import ClockLeaseLost
from tests.integration.test_campaign_checkpoint_retention import manual_capture
from tests.integration.test_campaign_corrections import spawn, state_at, submit
from tests.integration.test_campaign_revision_resume import activate_from
from tests.integration.test_relationship_snapshot_repairs import fresh_client
from tests.integration.test_world_time import prepare
from tests.unit.kernel.test_quest_evidence_api import accepted, configure_quest
from tests.unit.kernel.test_tactical_choices import command, resources
from tests.unit.kernel.test_world_time import NOW, api_command
from tests.unit.tabletop.test_campaign_protection import PRIVATE_REASON, parameters

pytestmark = pytest.mark.integration
CONFIGURE = "tabletop.protection.configure"


def bolt(client, scope, caster, target, key, *, legacy=False):
    return submit(
        client,
        scope,
        "tabletop.magic.cast" if legacy else "tabletop.magic.invoke",
        {"spell_id": "ARCANE_BOLT", "target_id": target},
        key,
        body=caster,
    )


def test_quest_giver_survives_until_expiry_and_rewind_can_install_new_protection(
    isolated_integration_stack, monkeypatch, tmp_path
):
    stack = isolated_integration_stack
    app, (admin, player, card, path, _, _, base) = prepare(stack, monkeypatch, tmp_path)
    actor = app.extensions["demo_ids"]["actor_id"]
    giver = spawn(admin, base, actor, "Ferryman", x=1, y=1, hp=2, max_hp=6, gold=10)
    raiders = [
        spawn(
            admin,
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
    quest = configure_quest(
        admin,
        base,
        giver,
        [{"kind": "MOVE", "description": "Check the crossing", "x": -1, "y": 0}],
    )
    accepted(player, base, card, quest)
    checkpoint = manual_capture(admin, base)
    assert submit(player, base, CONFIGURE, parameters(giver), "player-protect").status_code == 403
    policy = api_command(admin, base, CONFIGURE, parameters(giver), "protect")

    attack = bolt(admin, base, raiders[0], giver, "before-expiry", legacy=True)
    assert attack.status_code == 200, attack.get_json()
    event = attack.get_json()["event"]
    assert event["payload"]["power"] == 1 and event["payload"]["effect"] == "DAMAGE"
    state = state_at(app, base)
    assert state.projections["tabletop.entities"][giver]["hp"] == 1
    assert giver not in state.projections.get(VITALS, {})
    assert state.projections[INTERVENTIONS][giver]["event_id"] == event["event_id"]
    assert (
        bolt(admin, base, raiders[0], giver, "before-expiry", legacy=True).get_json()
        == attack.get_json()
    )
    scene = player.get(path + "/scene").get_json()
    source_ids = {row["source_event_id"] for row in scene["recent_observations"]}
    assert event["event_id"] in source_ids
    assert policy["event"]["event_id"] not in source_ids
    assert PRIVATE_REASON not in str(scene) and INTERVENTIONS not in str(scene)
    with transaction(dsn=stack.admin_url) as connection, connection.cursor() as cursor:
        cursor.execute(
            """SELECT parameters->>'reason' FROM sim.command_log
               WHERE run_id=%s AND command_type=%s AND idempotency_key='protect'""",
            (base["run_id"], CONFIGURE),
        )
        assert cursor.fetchone() == ("[REDACTED]",)

    restarted, operator = fresh_client(tmp_path)
    assert state_at(restarted, base).projections[PROTECTIONS][giver]["reason"] == PRIVATE_REASON
    api_command(
        operator,
        base,
        "tabletop.clock.advance",
        {"expected_epoch": 1, "expected_seconds": 0, "to_seconds": 20},
        "exact-expiry",
    )
    killing_events = []
    for index, raider in enumerate(raiders):
        hit = bolt(operator, base, raider, giver, f"expired-{index}")
        assert hit.status_code == 200, hit.get_json()
        killing_events.append(hit.get_json()["event"]["event_id"])
    old = state_at(restarted, base)
    assert old.projections["tabletop.entities"][giver]["dead"]
    assert old.projections[VITALS][giver]["status"] == "DEAD"
    replay = operator.get(f"/api/v2/branches/{base['branch_id']}/replay")
    assert replay.status_code == 200 and replay.get_json()["verified"]
    assert replay.get_json()["state_hash"] == old.state_hash

    resume, successor = activate_from(operator, base, checkpoint)
    assert PROTECTIONS not in state_at(restarted, successor).projections
    api_command(operator, successor, CONFIGURE, parameters(giver), "rewound-protect")
    response = operator.post(resume, json={"request_id": str(uuid.uuid4()), "expected_epoch": 1})
    assert response.status_code == 200, response.get_json()
    hit = bolt(operator, successor, raiders[0], giver, "rewound-bolt")
    assert hit.status_code == 200, hit.get_json()
    restored = state_at(restarted, successor)
    assert restored.projections["tabletop.entities"][giver]["hp"] == 1
    assert giver not in restored.projections.get(VITALS, {})
    assert state_at(restarted, base).projections["tabletop.entities"][giver]["dead"]
    replay = operator.get(f"/api/v2/branches/{successor['branch_id']}/replay")
    assert replay.status_code == 200 and replay.get_json()["verified"]
    assert replay.get_json()["state_hash"] == restored.state_hash
    visible = player.get(
        path.replace(base["branch_id"], successor["branch_id"]) + "/scene"
    ).get_json()
    assert not {row["source_event_id"] for row in visible["recent_observations"]} & set(
        killing_events
    )


def test_player_triggered_pause_is_atomic_and_fences_a_previously_leased_tick(
    isolated_integration_stack, monkeypatch, tmp_path
):
    stack = isolated_integration_stack
    app, (admin, player, card, path, _, _, base) = prepare(stack, monkeypatch, tmp_path)
    caster = card["entity_id"]
    resources(app, admin, base, caster, hp=12, mana=8)
    giver = spawn(
        admin, base, app.extensions["demo_ids"]["actor_id"], "Guide", x=1, y=1, hp=2, max_hp=6
    )
    api_command(admin, base, CONFIGURE, parameters(giver, behavior="PAUSE"), "hold-guide")
    initial = read_clock(state_at(app, base))
    config = {
        "executor_actor_id": str(initial.executor_actor_id),
        "wall_time": NOW.isoformat(),
        "paused": False,
    }
    api_command(admin, base, "tabletop.clock.configure", {**config, "expected_epoch": 1}, "run")
    runner = app.extensions["world_runner"]
    before = state_at(app, base)
    running = read_clock(before)
    due = NOW + timedelta(seconds=2)
    lease = runner.queue.claim(before.world_id, before.branch_id, running, due)
    assert lease is not None
    old_tick = CommandProposal(
        **base,
        actor_id=running.executor_actor_id,
        command_type="tabletop.clock.tick",
        idempotency_key="old-worker",
        parameters={
            "epoch": running.epoch,
            "step": running.step,
            "lease_token": lease,
            "wall_time": due,
        },
    )
    repository = app.extensions["simulation"].durable_repository
    with monkeypatch.context() as patch:

        def fail(*args):
            raise RuntimeError("test protection transaction rollback")

        patch.setattr(repository, "_insert_perceptions", fail)
        failure = bolt(player, base, caster, giver, "interrupt")
        assert failure.status_code == 500, failure.get_json()
    assert state_at(app, base).state_hash == before.state_hash

    response = bolt(player, base, caster, giver, "interrupt")
    assert response.status_code == 200, response.get_json()
    receipt = response.get_json()
    assert receipt["result"]["accepted"] is False
    assert receipt["result"]["deltas"] == []
    assert receipt["event"]["payload"]["power"] == 0
    assert bolt(player, base, caster, giver, "interrupt").get_json() == receipt
    restarted, operator = fresh_client(tmp_path)
    after = state_at(restarted, base)
    active = read_clock(after)
    assert active.paused and active.epoch == running.epoch + 1 and active.seconds == running.seconds
    assert after.projections["tabletop.entities"] == before.projections["tabletop.entities"]
    assert after.projections.get(ACTION_TIME) == before.projections.get(ACTION_TIME)
    assert giver not in after.projections.get(VITALS, {})
    assert after.projections[INTERVENTIONS][giver]["behavior"] == "PAUSE"
    observation_ids = {
        row["source_event_id"]
        for row in player.get(path + "/scene").get_json()["recent_observations"]
    }
    assert receipt["event"]["event_id"] not in observation_ids
    with pytest.raises(ClockLeaseLost):
        restarted.extensions["world_runner"].snapshot().submit(old_tick)
    assert restarted.extensions["world_runner"].run_once(due) == 0
    api_command(
        operator,
        base,
        "tabletop.protection.cancel",
        {"entity_id": giver, "expected_revision": 1},
        "remove-guide-hold",
    )
    api_command(
        operator,
        base,
        "tabletop.clock.configure",
        {**config, "expected_epoch": active.epoch},
        "resume",
    )
    assert restarted.extensions["world_runner"].run_once(due) == 1
    hit = command(
        player,
        base,
        card,
        "tabletop.magic.invoke",
        {"spell_id": "ARCANE_BOLT", "target_id": giver},
        "after-resume",
    )
    assert hit.status_code == 200 and hit.get_json()["result"]["accepted"], hit.get_json()
    assert state_at(restarted, base).projections["tabletop.entities"][giver]["hp"] == 0
