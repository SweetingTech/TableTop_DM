"""Voluntary speech on the move and independent choices about a gathering."""

import json
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest

from cognition.outing import Site, Traveller
from kernel.lantern import company, travel
from kernel.lantern.coordination import obsolete_draft, remember_intention
from kernel.lantern.director import propose
from kernel.lantern.game import CAST, QUAY, ROYAL, SITES
from tests.unit.kernel.test_lantern_memory import SOUTH, memory, road, seat, think
from tests.unit.kernel.test_lantern_navigation import client_reply

pytestmark = pytest.mark.unit
WORDS = "Torren, what did you learn from the smith?"


def test_scene_renumbering_preserves_only_the_identified_listener():
    old, new = road(-1), road(0)
    for view, ref in ((old, "subject-8"), (new, "subject-7")):
        view["scene"]["surroundings"][1]["reference"] = ref
        view["speech_references"] = {ref: "same-person"}
    assert company.speech_change(old, new, after_step=True) is None
    new["speech_references"]["subject-7"] = "different-person-with-same-name"
    assert company.speech_change(old, new, after_step=True) == "audience"
    new["speech_references"]["subject-7"] = "same-person"
    for view in (old, new):
        view["scene"]["surroundings"][1].pop("name")
    assert company.speech_change(old, new, after_step=True) == "audience"


def test_moving_speaker_distinguishes_scenery_from_listeners():
    old, new = road(-1), road(0)
    before = old["scene"]["surroundings"]
    after = new["scene"]["surroundings"]
    before[1]["status"] = "ACTIVE"
    after[1].pop("status", None)
    position = dict(before[0]["position"], x=2)
    before.append(dict(reference="arch", landmark=True, name="Arch", position=position))
    after.append(dict(reference="hill", position=dict(position, x=14)))
    assert company.speech_change(old, new, after_step=True) is None
    after[1]["status"] = "DEFEATED"
    assert company.speech_change(old, new, after_step=True) == "audience"
    after[1].pop("status")
    after[-1]["position"]["x"] = 2
    assert company.speech_change(old, new, after_step=True) == "audience"
    after.pop()
    before[-1].pop("landmark")
    assert company.speech_change(old, new, after_step=True) == "audience"


def moving_choice(action="GO Quay", words=WORDS, flag=True):
    def pick(state, name, ctx, opts, default, models):
        assert ctx["moving_companions"] == ["Torren"]
        client = client_reply(
            action=action, text=words, speak_during_step=flag, meeting_plan="meet"
        )
        result = propose(client, name, ctx, opts, 2)
        payload = json.loads(client._chat.call_args.args[0])
        fields = payload["response_format"]["json_schema"]["schema"]["properties"]
        assert fields["speak_during_step"] == {"type": "boolean"}
        return result

    return pick


@pytest.mark.parametrize("action", ["GO Quay", "MOVE south"])
def test_selected_step_and_speech_require_two_receipts(monkeypatch, action):
    player = seat()
    with ThreadPoolExecutor(1) as pool:
        road_table = company.WalkingTable(pool)
        counts, acts = think(monkeypatch, player, road(-1), moving_choice(action), gate=road_table)
        assert counts["step_speech_queued"] == 1 and not counts.get("speech_committed")
        assert len(acts) == 1 and acts[0]["action"] == SOUTH and "text" not in acts[0]
        assert "step_line" not in player
        counts, acts = think(
            monkeypatch, player, road(0), Mock(side_effect=AssertionError), gate=road_table
        )
        assert counts["walking_spoken"] == counts["step_speech_committed"] == 1
        assert len(acts) == 1 and acts[0]["turn"] == "at 0" and acts[0]["text"] == WORDS
        assert "destination" not in acts[0] and "follow_up" not in player
        assert player["travelling"] == (action == "GO Quay")
        assert "Lark" not in road_table.remarks


def test_a_companion_thinking_does_not_consume_a_ready_remark(monkeypatch):
    player = seat()
    with ThreadPoolExecutor(1) as pool:
        gate = company.WalkingTable(pool)
        think(monkeypatch, player, road(-1), moving_choice(), gate=gate)
        with gate.discussion({"Lark", "Torren"}, Event()) as floor:
            assert floor == "ready"
            counts, acts = think(
                monkeypatch, player, road(0), Mock(side_effect=AssertionError), gate=gate
            )
            assert gate.talking == {"Lark", "Torren"}
            assert counts["step_speech_committed"] == 1
            assert len(acts) == 1 and acts[0]["text"] == WORDS
            assert gate.speech_since("Torren", 0)


@pytest.mark.parametrize("flag,words", [(False, WORDS), ("true", WORDS), (True, "x" * 221)])
def test_extra_text_never_implies_permission(monkeypatch, flag, words):
    with ThreadPoolExecutor(1) as pool:
        gate = company.WalkingTable(pool)
        _, acts = think(
            monkeypatch, seat(), road(-1), moving_choice(words=words, flag=flag), gate=gate
        )
        assert acts[0]["action"] == SOUTH and not gate.remarks


@pytest.mark.parametrize(
    "change", ["step", "listener", "warning", "danger", "voice", "route", "time", "end"]
)
def test_interruption_drops_only_the_undelivered_remark(monkeypatch, change):
    player = seat()
    with ThreadPoolExecutor(1) as pool:
        gate = company.WalkingTable(pool)
        think(monkeypatch, player, road(-1), moving_choice(), gate=gate)
        view = road(0)
        scene = view["scene"]
        if change == "step":
            scene["surroundings"][0]["position"]["x"] += 1
        elif change == "listener":
            scene["surroundings"][1]["reference"] = "changed"
        elif change == "warning":
            view["speech_revision"] = "new"
        elif change == "danger":
            scene["travel_interrupted"] = True
        elif change == "voice":
            view["speech_actions"] = []
        elif change == "route":
            scene["destinations"][0]["x"] += 1
        elif change == "time":
            gate.remarks["Lark"].expires = 0
        counts, acts = think(
            monkeypatch,
            player,
            view,
            Mock(return_value=("WAIT", "")),
            gate=gate,
            closing=change == "end",
        )
        assert counts["walking_changed"] == 1 and counts["speech_stale"] == 1
        assert not any(a.get("text") for a in acts) and not gate.remarks


def test_meeting_known_without_overwriting_an_independent_goal():
    player = seat()
    v = road(0)
    job = v["scene"]["escort"]
    job["own"] = []
    goal = dict(area="road", z=0, x=9, y=1, name="Causeway")
    player["working"] = dict(trip=goal)
    ctx = memory(v, player)
    assert ctx["personal_destination"] == "Causeway"
    assert ctx["rendezvous"]["place"] == "Quay"
    assert ctx["rendezvous"]["closer_steps"] == ["MOVE south"]
    assert ctx["rendezvous"]["different_personal_trip"] == "Causeway"
    ctx["meeting_choice"] = "separate"
    remember_intention(player, ctx)
    assert memory(v, player)["rendezvous"]["your_plan"] == "separate"
    assert player["working"]["trip"] == goal and "follow_up" not in player
    job.pop("traveller_here")
    job.pop("stage")
    assert "rendezvous" not in memory(v, player)


def test_arriving_on_the_chosen_step_retires_a_pre_departure_line():
    with ThreadPoolExecutor(1) as pool:
        gate = company.WalkingTable(pool)
        assert gate.remember_step("Lark", road(3), "GO quay", "Torren, I'll head to the Quay.")
        assert gate.remarks["Lark"].changed(road(4)) == "arrival"


def test_a_visible_straggler_prevents_an_unqualified_all_here_claim():
    v = road(4)
    assert obsolete_draft(v, "We're all here now. No need to travel further.")
    assert obsolete_draft(v, "We're all gathered now—she made it.")
    assert obsolete_draft(v, "We're all here at the Quay—safe and sound.")
    assert not obsolete_draft(v, "We're all here at the Quay?")
    assert not obsolete_draft(v, "Are we all here?")
    v["scene"]["surroundings"][1]["position"].update(y=4)
    assert obsolete_draft(v, "We're all here.")
    for name in sorted(set(CAST) - {"Torren", "Lark"}):
        v["scene"]["surroundings"].append(
            dict(reference=name, name=name, position=v["scene"]["surroundings"][0]["position"])
        )
    assert not obsolete_draft(v, "We're all here.")


def test_private_opt_in_allows_time_but_no_motion_and_no_obligation():
    player = Traveller(uuid4(), "Lark", Site("road", 0, 0), 10)
    guest = Traveller(uuid4(), ROYAL, Site("road", *SITES[QUAY]), 10)
    scene = SimpleNamespace(
        players={"Lark": player, ROYAL: guest},
        convoy=SimpleNamespace(stage="safe", members=lambda deed: []),
    )
    state = dict(oil={}, seats={"Lark": dict(entity=str(player.entity))})
    ctx = dict(rendezvous=dict(place=QUAY), meeting_choice="meet")
    remember_intention(state["seats"]["Lark"], ctx)
    api = Mock()
    assert not travel.direction(state, scene, 100, Mock(), api, Event(), Mock())
    assert "closing" not in state["oil"]
    remember_intention(state["seats"]["Lark"], dict(ctx, meeting_choice="separate"))
    assert not travel.direction(state, scene, 102, Mock(), api, Event(), Mock())
    assert state["oil"]["closing"] == 102
    api.command.assert_not_called()
