"""Exercise committed lies through the speech, knowledge, narration and replay APIs."""

import json
from uuid import UUID

import pytest

from tests.unit.kernel.test_character_binding_api import _app
from tests.unit.kernel.test_speech_combat_behavior import setup_scene
from tests.unit.kernel.test_tactical_choices import command

pytestmark = pytest.mark.unit


def test_false_death_report_is_attributed_testimony(monkeypatch, tmp_path):
    app = _app(monkeypatch, tmp_path)
    admin, player, card, path, run, speaker, base = setup_scene(app)
    sim = app.extensions["simulation"]
    branch = UUID(base["branch_id"])
    listener = card["entity_id"]
    before = sim.states.get(branch).projections["tabletop.entities"][listener]["hp"]
    assert before > 0
    lie = "I killed the traveler. They have no life left."
    speech = {
        "text": lie,
        "claims": [
            {"subject_type": "entity", "subject_id": listener, "predicate": "hp", "value": 0}
        ],
    }
    receipt = command(admin, base, {"entity_id": speaker}, "tabletop.dialogue.speak", speech, "lie")
    assert receipt.status_code == 200
    result = receipt.get_json()
    eid = result["event"]["event_id"]
    event = sim.events[UUID(eid)]
    assert event.event_type == "tabletop.dialogue.speak"
    assert str(event.embodied_entity_id) == speaker == event.payload["speaker_entity_id"]
    assert event.payload["claims"][0]["value"] == 0
    assert all(d["projection"] != "tabletop.entities" for d in result["result"]["deltas"])

    route = f"/api/v2/worlds/{base['world_id']}/branches/{branch}/narration"
    lines = {}
    for audience in ("OPERATOR", "CHARACTER", "SPECTATOR"):
        client = admin if audience == "OPERATOR" else player
        req = {"run_id": run, "audience": audience}
        if audience != "OPERATOR":
            req["observer_entity_id"] = listener
        response = client.post(route, json=req)
        assert response.status_code == 200
        entries = [e for e in response.get_json()["entries"] if e["source_event_id"] == eid]
        lines[audience] = [e["text"] for e in entries]
        if audience == "CHARACTER":
            observation = entries[0]["source_observation_id"]
    assert lines == {
        "OPERATOR": [f"A voice says “{lie}”"],
        "CHARACTER": [f"You hear “{lie}”"],
        "SPECTATOR": [],
    }
    response = player.get(path + "/knowledge", query_string={"run_id": run, "query": "traveler"})
    assert response.status_code == 200
    assert response.get_json()["canonical_truth"] is False
    memories = [r for r in response.get_json()["items"] if r["text"] == lie]
    assert len(memories) == 1
    memory = memories[0]
    assert memory["basis"] == "testimony"
    observed = next(
        r
        for r in app.extensions["minds"].inspect(UUID(listener), branch_id=branch)["observations"]
        if str(r["observation_id"]) == observation
    )
    assert str(observed["source_event_id"]) == eid
    assert observed["perceived_payload"]["speaker_entity_id"] == speaker
    after = sim.states.get(branch).projections["tabletop.entities"][listener]
    assert after["hp"] == before and not after.get("dead")
    replay = admin.get(f"/api/v2/branches/{branch}/replay")
    assert replay.status_code == 200 and replay.get_json()["verified"]
    print(
        "TTDM_RESULT",
        json.dumps(
            {
                "event_id": eid,
                "speech_body": str(event.embodied_entity_id),
                "speaker_entity_id": event.payload["speaker_entity_id"],
                "claimed_hp": event.payload["claims"][0]["value"],
                "listener_hp_before": before,
                "listener_hp_after": after["hp"],
                "narration": lines,
                "memory_kind": memory["basis"],
                "canonical_truth": response.get_json()["canonical_truth"],
                "observed_speaker": observed["perceived_payload"]["speaker_entity_id"],
                "observation_source": str(observed["source_event_id"]),
                "observation_id": observation,
                "replay_verified": replay.get_json()["verified"],
            },
            sort_keys=True,
        ),
    )
