"""One utterance must stay one observation per intended witness after a crash."""

from dataclasses import replace
from decimal import ROUND_HALF_UP, Decimal

import pytest

from cognition.projector import WorldEventProjector
from kernel.api.app import create_app
from kernel.database import transaction
from kernel.lantern.records import pending_observers
from tests.integration.test_campaign_status import status_path
from tests.integration.test_controller_runner import setup
from tests.unit.kernel.test_world_time import api_command

pytestmark = pytest.mark.integration


def test_four_witnesses_survive_interrupted_delivery(
    isolated_integration_stack, monkeypatch, tmp_path
):
    stack = isolated_integration_stack
    monkeypatch.setenv("REDIS_URL", stack.redis_url)
    app, (admin, player, card, _, path, run, _) = setup(stack, monkeypatch, tmp_path)
    world, branch = card["world_id"], path.split("/")[6]
    base = {
        "world_id": world,
        "branch_id": branch,
        "run_id": run,
        "embodied_entity_id": card["entity_id"],
    }
    witnesses = {card["entity_id"]}
    for i, (x, y) in enumerate([(1, 1), (2, 1), (3, 0), (60, 60)]):
        npc = admin.post(
            f"/api/v2/worlds/{world}/entities",
            json={"name": f"Patron {i}", "entity_type": "NPC", "public_state": {"x": x, "y": y}},
        ).get_json()["entity_id"]
        if i < 3:
            witnesses.add(npc)
        else:
            distant = npc
    topic = f"world.{world}.branch.{branch}"
    projector = WorldEventProjector(stack.database_url)
    projector.run_once(limit=1000, topic=topic)

    def say(client):
        return api_command(
            client, base, "tabletop.dialogue.speak", {"text": "The tide is turning."}, "speak-once"
        )["event"]["event_id"]

    with monkeypatch.context() as patch:
        patch.setattr(app.extensions["simulation"], "subjective_projector", None)
        event = say(player)
    (item,) = projector._claim(1, topic=topic)
    assert str(item.event.event_id) == event
    expected = {str(g.observer_entity_id): g.confidence for g in item.perceptions}
    assert set(expected) == witnesses
    assert any(round(n, 4) != n for n in expected.values())
    assert sum(g.controller_actor_id is None for g in item.perceptions) == 3

    def waiting():
        host = app.extensions["demo_ids"]["actor_id"]
        with (
            transaction(dsn=stack.database_url, actor_id=host) as db,
            db.cursor() as cur,
        ):
            return pending_observers(cur, world, branch, [*witnesses, distant])

    assert waiting() == witnesses
    first = item.perceptions[0]
    projector._project(replace(item, perceptions=(first,)))
    # Publishing the whole outbox row must not be a barrier to this witness.
    assert waiting() == witnesses - {str(first.observer_entity_id)}
    original = projector._project

    def crash_after_writes(claim):
        original(claim)
        raise SystemExit("worker went away before acknowledging delivery")

    with monkeypatch.context() as patch, pytest.raises(SystemExit, match="before acknowledging"):
        patch.setattr(projector, "_project", crash_after_writes)
        projector._process_claim(item)

    def observations():
        with transaction(dsn=stack.admin_url) as connection, connection.cursor() as cursor:
            cursor.execute(
                "SELECT observer_entity_id,id,confidence,perceived_payload "
                "FROM cognition.observations WHERE source_event_id=%s "
                "ORDER BY observer_entity_id,id",
                (event,),
            )
            return cursor.fetchall()

    before = observations()
    assert len(before) == 4 and {str(r[0]) for r in before} == witnesses
    for entity, _, confidence, payload in before:
        assert confidence == Decimal(str(expected[str(entity)])).quantize(
            Decimal("0.0001"), rounding=ROUND_HALF_UP
        )
        assert "secret_state" not in payload
    status = admin.get(status_path(base)).get_json()
    assert status["queues"]["projector_pending"] == 1 and status["projector_lag_seconds"] >= 0
    assert player.get(status_path(base)).status_code == 403
    with transaction(dsn=stack.admin_url) as connection, connection.cursor() as cursor:
        cursor.execute(
            "UPDATE sim.outbox SET claimed_at=now()-interval '6 minutes' "
            "WHERE id=%s AND published_at IS NULL",
            (item.outbox_id,),
        )
        assert cursor.rowcount == 1
    restarted = create_app(artifact_root=tmp_path)
    new_player = restarted.test_client()
    new_player.set_cookie("ttdm_session", player.get_cookie("ttdm_session").value)
    assert say(new_player) == event
    replacement = WorldEventProjector(stack.database_url)
    replacement.run_once(topic=topic)
    assert replacement.run_once(topic=topic) == 0
    inspect = restarted.test_client()
    inspect.environ_base.update(admin.environ_base)
    endpoint = f"/api/v2/events/{event}"
    assert new_player.get(endpoint + "/perceptions").status_code == 403
    for witness in witnesses:
        data = {"observer_entity_id": witness}
        receipt = inspect.post(endpoint + "/observe", json=data)
        assert receipt.status_code == 200 and receipt.get_json()["already_projected"]
        if witness != card["entity_id"]:
            assert new_player.post(endpoint + "/observe", json=data).status_code == 403
            assert new_player.get(f"/api/v2/entities/{witness}/mind").status_code == 403
    assert not inspect.post(endpoint + "/observe", json={"observer_entity_id": distant}).get_json()[
        "perceived"
    ]
    assert observations() == before
    assert len(inspect.get(endpoint + "/perceptions").get_json()["observations"]) == 4
    assert inspect.get(status_path(base)).get_json()["queues"]["projector_pending"] == 0
