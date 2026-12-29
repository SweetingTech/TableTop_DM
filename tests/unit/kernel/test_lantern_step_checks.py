"""A moving party can still hear and choose a response during physical recovery."""

from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from threading import Event
from unittest.mock import Mock

import pytest

from kernel.lantern import company
from tests.unit.kernel.test_lantern_freshness import walk
from tests.unit.kernel.test_lantern_memory import road, seat, think
from tests.unit.kernel.test_lantern_walk_and_talk import moving_choice

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("choice", ["PASS", "say"])
def test_request_to_listen_uses_voice_during_recovery(monkeypatch, choice):
    with ThreadPoolExecutor(1) as pool:
        player = seat()
        gate = company.WalkingTable(pool)
        with gate.discussion({"Lark", "Torren"}, Event()):
            counts, _ = think(monkeypatch, player, road(), moving_choice(words=""), gate=gate)
            assert counts["listen_after_step"] == 1
            waiting = road(0)
            waiting["scene"]["physical_wait"] = 1
            waiting["actions"] = waiting["speech_actions"]
            waiting["scene"]["destinations"][0]["steps"] = []
            pick = Mock(return_value=(choice, "A fine tune." if choice == "say" else ""))
            counts, acts = think(monkeypatch, player, waiting, pick, gate=gate)
        assert pick.call_args.args[2]["after_listening"]
        assert pick.call_args.args[3] == ["say", "PASS"]
        assert counts["listened_in_recovery"] == 1
        assert not gate.listening
        assert len(acts) == int(choice == "say")
        if acts:
            assert acts[0]["turn"] == waiting["turn"] and acts[0]["text"] == "A fine tune."


def approaching():
    old, _ = walk()
    scene = old["scene"]
    pos = scene["surroundings"][0]["position"]
    location = dict(x=pos["x"], y=pos["y"] - 4)
    scene["escort"].update(traveller_here=location, near=False)
    scene["surroundings"].append(
        dict(reference="guest", name="Elara", position=dict(pos, **location))
    )
    old["speech_references"] = {"guest": "stable"}
    fresh = deepcopy(old)
    fresh["turn"] = "next"
    fresh["scene"]["surroundings"][-1]["position"]["y"] -= 1
    fresh["scene"]["escort"]["traveller_here"]["y"] -= 1
    return old, fresh


@pytest.mark.parametrize(
    "change",
    [
        "progress",
        "identity",
        "near",
        "new_work",
        "defeated",
        "side",
        "turn",
        "stop",
        "missing",
        "attack",
        "wrong_leg",
        "controller",
    ],
)
def test_traveller_progress_requires_same_clear_approach(change):
    old, fresh = approaching()
    scene = fresh["scene"]
    actor = scene["surroundings"][0]
    guest = scene["surroundings"][-1]
    job = scene["escort"]
    if change == "identity":
        fresh["speech_references"]["guest"] = "new"
    if change == "near":
        job["near"] = True
    if change == "new_work":
        job["witnessed_work"] = [{"worker": "Torren", "completed": "Held the crossing"}]
    if change == "defeated":
        guest["status"] = "DEFEATED"
    if change == "side":
        guest["position"]["z"] = 2
    if change == "turn":
        actor["position"]["x"] += 1
    if change == "stop":
        scene["heard_speech"].append(dict(speaker="Torren", text="Stop!"))
    if change == "missing":
        scene["surroundings"].pop()
    if change == "attack":
        fresh["actions"].append("Take a defensive guard")
    if change == "wrong_leg":
        job["stage"] = "crossing"
    if change == "controller":
        fresh["control_ref"] = "new"
    original = deepcopy((old, fresh))
    assert (company.review_choice(old, fresh, "MOVE north")[0] == "MOVE north") == (
        change == "progress"
    )
    assert (old, fresh) == original


def test_catch_up_submits_only_a_fresh_turn_and_keeps_speech_separate(monkeypatch):
    old, fresh = approaching()
    execute = Mock(return_value=True)
    monkeypatch.setattr(company, "execute", execute)
    s = {"oil": {"step_line_selected": 1}}
    assert company.dispatch(s, Mock(), "Lark", old, "MOVE north", "", False, Event(), fresh)
    assert execute.call_count == 1 and execute.call_args.args[3] is fresh
    assert execute.call_args.args[4] == ("MOVE north", "")
    assert s["oil"]["rechecked_paired_traveller"] == 1
    assert not company.review_choice(old, fresh, "say", "She is still standing there.")[0]


@pytest.mark.parametrize(
    "change", ["side", "new_contact", "landing", "injury", "question", "guard", "body"]
)
def test_corridor_companion_can_walk_alongside_but_not_change_the_step(change):
    old, fresh = walk()
    for view in (old, fresh):
        row = view["scene"]["surroundings"][1]
        own = view["scene"]["surroundings"][0]["position"]
        row["position"].update(x=own["x"] + 1, y=own["y"])
        row.update(health=8, max_health=8, guarded=False, status="ACTIVE")
        view["speech_references"] = {row["reference"]: "stable"}
    row["position"]["y"] -= 1
    if change == "new_contact":
        old["scene"]["surroundings"][1]["position"]["x"] += 1
        row["position"]["y"] += 1
    if change == "landing":
        row["position"]["x"] -= 1
    if change == "injury":
        row["health"] = 3
    if change == "question":
        for view in (old, fresh):
            view["scene"]["heard_speech"] = [dict(speaker=row["name"], text="Which side?")]
    if change == "guard":
        row["guarded"] = True
    if change == "body":
        fresh["speech_references"][row["reference"]] = "new"
    assert (company.review_choice(old, fresh, "MOVE north")[0] is not None) == (change == "side")
