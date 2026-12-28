from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, wait
from dataclasses import replace
from threading import Event
from uuid import UUID

import pytest

from cognition.projector import WorldEventProjector
from kernel.database import transaction
from tests.integration.test_world_time import prepare
from tests.unit.kernel.test_world_time import api_command

pytestmark = pytest.mark.integration


def test_claim_owner_does_not_abandon_a_temporarily_locked_speech_event(
    integration_stack, monkeypatch, tmp_path
):
    stack = integration_stack
    app, (admin, _, card, _, _, target, base) = prepare(stack, monkeypatch, tmp_path)
    owner = WorldEventProjector(stack.database_url)
    topic = f"world.{base['world_id']}.branch.{base['branch_id']}"
    with monkeypatch.context() as patch:
        patch.setattr(app.extensions["simulation"], "subjective_projector", None)
        event_id = api_command(
            admin,
            {**base, "embodied_entity_id": target},
            "tabletop.dialogue.speak",
            {"text": "Anyone still with me?"},
            "contended-speech",
        )["event"]["event_id"]
    (head,) = owner._claim(1, topic=topic)
    assert str(head.event.event_id) == event_id
    started = Event()

    def process():
        started.set()
        owner._process_claim(head)

    with ThreadPoolExecutor(max_workers=1) as pool:
        with transaction(dsn=stack.admin_url) as db, db.cursor() as cur:
            cur.execute("SELECT id FROM sim.outbox WHERE id=%s FOR UPDATE", (head.outbox_id,))
            assert cur.fetchone()
            processing = pool.submit(process)
            assert started.wait(3)
            # Release the transient lock well before expiry. No second poll,
            # manual lease reset or out-of-order delivery should be needed.
            wait([processing], timeout=0.25)
        processing.result(timeout=5)
    with transaction(dsn=stack.admin_url) as db, db.cursor() as cur:
        cur.execute(
            "SELECT published_at IS NOT NULL, claimed_by FROM sim.outbox WHERE id=%s",
            (head.outbox_id,),
        )
        assert cur.fetchone() == (True, None)
        cur.execute(
            "SELECT count(*) FROM cognition.observations "
            "WHERE source_event_id=%s AND observer_entity_id=%s",
            (event_id, card["entity_id"]),
        )
        assert cur.fetchone() == (1,)


def test_branch_head_blocks_later_observations_until_retry(
    integration_stack, monkeypatch, tmp_path
):
    stack = integration_stack
    app, (admin, player, card, path, run, target, base) = prepare(stack, monkeypatch, tmp_path)
    first = WorldEventProjector(stack.database_url, worker_id="first")
    second = WorldEventProjector(stack.database_url, worker_id="second")
    topic = f"world.{base['world_id']}.branch.{base['branch_id']}"

    def speak(message, key):
        return api_command(
            admin,
            {**base, "embodied_entity_id": target},
            "tabletop.dialogue.speak",
            {"text": message},
            key,
        )["event"]["event_id"]

    with monkeypatch.context() as patch:
        patch.setattr(app.extensions["simulation"], "subjective_projector", None)
        first_event = speak("The pass is open.", "ordered-first")
    (head,) = first._claim(1, topic=topic)
    assert str(head.event.event_id) == first_event
    second_event = speak("The pass is closed.", "ordered-second")
    event_ids = [first_event, second_event]

    def observations():
        with transaction(dsn=stack.admin_url) as connection, connection.cursor() as cursor:
            cursor.execute(
                "SELECT source_event_id FROM cognition.observations WHERE observer_entity_id=%s "
                "AND source_event_id=ANY(%s::uuid[])",
                (card["entity_id"], event_ids),
            )
            return {row[0] for row in cursor.fetchall()}

    assert second._claim(1, topic=topic) == ()
    assert observations() == set()
    decision = {"run_id": run, "idempotency_key": "after-ordering"}
    pending = player.post(path + "/character-proposals", json=decision)
    assert pending.status_code == 409 and pending.get_json()["error"] == "character_context_pending"
    movement = api_command(
        player,
        {**base, "embodied_entity_id": card["entity_id"]},
        "tabletop.spatial.move",
        {"dx": 0, "dy": -1},
        "player-moves-during-projection",
    )
    assert movement["result"]["accepted"]
    with transaction(dsn=stack.admin_url) as connection, connection.cursor() as cursor:
        cursor.execute(
            "SELECT count(*) FROM cognition.human_movement_evidence WHERE run_id=%s", (run,)
        )
        assert cursor.fetchone() == (1,)
        cursor.execute(
            "SELECT count(*) FROM cognition.human_choice_evidence WHERE run_id=%s", (run,)
        )
        assert cursor.fetchone() == (0,)

    def project_then_interrupt(item):
        project(item)
        raise RuntimeError("fault after persisting an observation")

    project = first._project
    with monkeypatch.context() as patch:
        patch.setattr(first, "_project", project_then_interrupt)
        first._process_claim(head)
    assert observations() == {event_ids[0]}
    with monkeypatch.context() as patch:
        attempted = []
        patch.setattr(first, "_project", attempted.append)
        first._process_claim(replace(head, claim_owner="stale"))
        assert attempted == []
    assert second._claim(1, topic=topic) == ()
    assert player.post(path + "/character-proposals", json=decision).status_code == 409
    with transaction(dsn=stack.admin_url) as connection, connection.cursor() as cursor:
        cursor.execute(
            "UPDATE sim.outbox SET available_at=clock_timestamp() - interval '1 second' "
            "WHERE event_id=%s AND published_at IS NULL",
            (event_ids[0],),
        )
        assert cursor.rowcount == 1
    assert second.run_once(topic=topic) == 3
    assert observations() == set(event_ids)
    observer = UUID(card["entity_id"])
    grant = next(g for g in head.perceptions if g.observer_entity_id == observer)
    principal = grant.controller_actor_id or first._projection_actor(head.event.world_id)
    context = dict(
        world_id=head.event.world_id,
        branch_id=head.event.branch_id,
        entity_id=observer,
        actor_id=principal,
    )
    full, history, _ = first.repository.load_projection(**context)
    partial, matching = first.repository.load_event_input(**context, event_id=head.event.event_id)
    assert partial == full.model_copy(update={"memories": ()})
    assert len(history) > len(matching) == 1
    assert matching == tuple(row for row in history if row.source_event_id == head.event.event_id)
    # Reprocessing either item cannot overwrite the other event or append duplicate memories.
    project(head)
    assert first.repository.load_projection(**context)[:2] == (full, history)
    api_command(
        admin,
        base,
        "tabletop.clock.advance",
        {"expected_epoch": 1, "expected_seconds": 0, "to_seconds": 6},
        "finish-move-recovery",
    )
    ready = player.post(path + "/character-proposals", json=decision)
    assert ready.status_code == 200, ready.get_json()
    with transaction(dsn=stack.admin_url) as connection, connection.cursor() as cursor:
        cursor.execute(
            "SELECT source_event_id,count(*) FROM cognition.observations "
            "WHERE observer_entity_id=%s "
            "AND source_event_id=ANY(%s::uuid[]) GROUP BY source_event_id",
            (card["entity_id"], event_ids),
        )
        assert dict(cursor.fetchall()) == dict.fromkeys(event_ids, 1)


def test_publication_survives_a_clock_change_after_claim(integration_stack, monkeypatch, tmp_path):
    stack = integration_stack
    app, (admin, _player, _card, _path, _run, target, base) = prepare(stack, monkeypatch, tmp_path)
    projector = WorldEventProjector(stack.database_url)
    with monkeypatch.context() as patch:
        patch.setattr(app.extensions["simulation"], "subjective_projector", None)
        receipt = api_command(
            admin,
            {**base, "embodied_entity_id": target},
            "tabletop.dialogue.speak",
            {"text": "The pass is open."},
            "speak-before-clock-change",
        )
    (claim,) = projector._claim(1, topic=f"world.{base['world_id']}.branch.{base['branch_id']}")
    assert str(claim.event.event_id) == receipt["event"]["event_id"]
    # Move availability ahead of wall time to simulate a backward clock step after claim.
    with transaction(dsn=stack.admin_url) as connection, connection.cursor() as cursor:
        cursor.execute(
            "UPDATE sim.outbox SET available_at=clock_timestamp() + interval '1 minute' "
            "WHERE id=%s",
            (claim.outbox_id,),
        )
    projector._process_claim(claim)
    with transaction(dsn=stack.admin_url) as connection, connection.cursor() as cursor:
        cursor.execute(
            "SELECT published_at=available_at, claimed_by, last_error FROM sim.outbox WHERE id=%s",
            (claim.outbox_id,),
        )
        assert cursor.fetchone() == (True, None, None)


def test_pending_observation_projects_after_roster_control_changes(
    integration_stack, monkeypatch, tmp_path
):
    app, (admin, player, card, path, _, target, base) = prepare(
        integration_stack, monkeypatch, tmp_path
    )
    projector = WorldEventProjector(integration_stack.database_url)
    topic = f"world.{base['world_id']}.branch.{base['branch_id']}"
    with monkeypatch.context() as patch:
        patch.setattr(app.extensions["simulation"], "subjective_projector", None)
        receipt = api_command(
            admin,
            {**base, "embodied_entity_id": target},
            "tabletop.dialogue.speak",
            {"text": "The pass is open."},
            "speak-before-control-changes",
        )
    event_id = receipt["event"]["event_id"]
    (head,) = projector._claim(1, topic=topic)
    assert str(head.event.event_id) == event_id
    grant = next(
        row for row in head.perceptions if str(row.observer_entity_id) == card["entity_id"]
    )
    assert grant.controller_actor_id is not None

    api_command(
        admin,
        base,
        "tabletop.entity.set_controllers",
        {"changes": [{"entity_id": card["entity_id"], "controller_actor_id": None}]},
        "remove-controller-before-projection",
    )
    assert player.get(path + "/scene").status_code == 403
    projector._process_claim(head)
    with transaction(dsn=integration_stack.admin_url) as connection, connection.cursor() as cursor:
        cursor.execute(
            "SELECT published_at IS NOT NULL, last_error FROM sim.outbox WHERE id=%s",
            (head.outbox_id,),
        )
        assert cursor.fetchone() == (True, None)
        cursor.execute(
            "SELECT perceived_payload->>'text' FROM cognition.observations "
            "WHERE source_event_id=%s AND observer_entity_id=%s",
            (event_id, card["entity_id"]),
        )
        assert cursor.fetchall() == [("The pass is open.",)]
    assert projector.run_once(topic=topic) == 1
