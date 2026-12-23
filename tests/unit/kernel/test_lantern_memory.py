"""Private spatial recall and optional, concurrent speech on an authorized journey."""

import json
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from threading import Event
from unittest.mock import Mock

import pytest

from cognition.expedition import after_rejection, operation
from kernel.api.lantern import public, read_private, write_private
from kernel.lantern import company
from kernel.lantern.coordination import escort_plan
from kernel.lantern.memory import accepted_trip, bind, observe_memory, retire
from tests.unit.kernel.test_lantern_decisions import quay, seat, think

pytestmark = pytest.mark.unit

SOUTH = "Try to take one step south"


def road(y=-1, *, key="quay", visible=True):
    v = quay(y=y)
    v["actions"].append(SOUTH)
    v["turn"] = f"at {y}"
    v["scene"]["surroundings"][1]["position"].update(x=6, y=0)
    v["scene"]["destinations"] = (
        [
            dict(
                key=key,
                name="Quay",
                x=5,
                y=4,
                here=y == 4,
                continuing=y != 4,
                steps=[SOUTH] if y != 4 else [],
            )
        ]
        if visible
        else []
    )
    return v


def memory(v, player):
    ctx, opts, _ = escort_plan(v, player, "Lark", False)
    observe_memory(player, v, ctx, opts, closing=False)
    return ctx


def test_personal_landmark_survives_a_restart_without_authorizing_a_blind_journey(tmp_path):
    player = seat(entity="body")
    s = dict(id="table", seats={"Lark": player}, scope=dict(branch_id="branch"))
    bind(s, "Lark")
    old = road()
    memory(old, player)
    accepted_trip(player, old, "GO quay")
    file = tmp_path / "save.json"
    write_private(file, s)
    s = read_private(file)
    s["models"] = {"Lark": "another-model"}
    bind(s, "Lark")
    player = s["seats"]["Lark"]
    v = road(-3, visible=False)
    ctx = memory(v, player)
    assert ctx["wayfinding"] == dict(
        place="Quay", last_seen=[5, 4], in_sight=False, steps_away=7, closer_steps=["MOVE south"]
    )
    assert ctx["personal_destination"] == "Quay" and ctx["suggested_route"] is None
    assert "destination" not in operation(v, "MOVE south")
    assert memory(after_rejection(v, {SOUTH}), player)["wayfinding"]["closer_steps"] == []
    assert memory(road(0, key="new"), player)["suggested_route"] == "GO new"
    assert "working" not in json.dumps(public(s)) and "long_term" not in json.dumps(public(s))
    assert "personal_destination" not in memory(road(4), player)
    retire(player)
    assert "working" not in player and "trip_revision" not in player
    assert player["long_term"]["outcomes"] == [{"traveller": "Elara", "outcome": "safe"}]
    assert memory(v, player)["wayfinding"]["steps_away"] == 7


@pytest.mark.parametrize(
    "changed", ["area", "level", "ambiguous", "unseen", "body", "branch", "danger"]
)
def test_no_wayfinding_from_wrong_scope_or_untrusted_report(changed):
    player = seat(entity="body")
    state = dict(id="table", seats={"Lark": player}, scope={"branch_id": "original"})
    bind(state, "Lark")
    if changed != "unseen":
        memory(road(4), player)
    v = road(-3, visible=False)
    scene = v["scene"]
    scene["heard_speech"] = [dict(speaker="Torren", text="The Quay is at five, four!")]
    pos = scene["surroundings"][0]["position"]
    if changed == "area":
        pos["area"] = "elsewhere"
    if changed == "level":
        pos["z"] = 2
    if changed == "ambiguous":
        player["long_term"]["places"].append(dict(name="Quay", x=9, y=4, z=0, area="road"))
    if changed == "body":
        player["entity"] = "new"
    if changed == "branch":
        state["scope"]["branch_id"] = "other"
    if changed == "danger":
        scene["travel_interrupted"] = True
    bind(state, "Lark")
    assert "wayfinding" not in memory(v, player)


def test_lost_contact_preserves_assignment_until_observed_resolution():
    player = {}
    v = road()
    v["scene"]["escort"]["stage"] = "crossing"
    memory(v, player)
    hidden = deepcopy(v)
    hidden["scene"]["escort"].pop("stage")
    hidden["scene"]["escort"].pop("traveller_here")
    ctx = memory(hidden, player)
    assert ctx["job"]["stage"] == "separated"
    assert ctx["last_known_assignment"]["stage"] == "crossing"
    assert "past_outcomes" not in ctx
    assert "last_known_assignment" not in memory(road(), player)
    assert player["long_term"]["outcomes"][0]["outcome"] == "safe"


def test_regroup_is_optional_and_an_intentional_reverse_step_only_needs_one_recheck(monkeypatch):
    player = seat()
    view = road()
    memory(view, player)
    accepted_trip(player, view, "GO quay")
    player["footprints"] = [[5, -2]]
    pick = Mock(return_value=("MOVE north", ""))
    first, acts = think(monkeypatch, player, view, pick)
    assert first["detours_considered"] == 1 and not acts
    _, acts = think(monkeypatch, player, view, pick)
    assert acts[0]["action"].endswith("north")
    _, acts = think(monkeypatch, player, view, Mock(return_value=("END TRIP", "")))
    assert not acts and "trip" not in player["working"]


def test_walking_does_not_wait_for_a_slow_line_and_delivery_uses_a_fresh_turn(monkeypatch):
    player = seat(travelling=True, trip_revision=None)
    started, release = Event(), Event()

    def choose(*args):
        started.set()
        assert release.wait(8)
        return ("say", "Torren, do you hear the gulls?")

    with ThreadPoolExecutor(max_workers=1) as pool:
        gate = company.WalkingTable(pool)
        try:
            _, acts = think(monkeypatch, player, road(-2), choose, gate=gate)
            assert started.wait(3) and [a["action"] for a in acts] == [SOUTH]
            counts, acts = think(monkeypatch, player, road(-1), choose, gate=gate)
            assert counts["moving_during_thought"] == 1 and acts[0]["action"] == SOUTH
        finally:
            release.set()
        gate.drafts["Lark"].future.result(timeout=2)
        counts, acts = think(monkeypatch, player, road(0, key="rekeyed"), choose, gate=gate)
        assert counts["walking_spoken"] == 1 and counts["speech_committed"] == 1
        assert len(acts) == 1 and acts[0]["turn"] == "at 0" and acts[0]["action"].startswith("Say")
        assert player["working"]["trip"]["name"] == "Quay"
        assert "destination" not in acts[0]
        assert player["travelling"]
        counts, acts = think(
            monkeypatch, player, road(1), Mock(side_effect=AssertionError), gate=gate
        )
        assert counts["continued"] == 1 and acts[0]["action"] == SOUTH


def marching(y):
    view = road(y)
    scene = view["scene"]
    scene["escort"].update(stage="crossing", traveller_here=dict(x=5, y=y), near=True)
    scene["surroundings"].append(
        dict(reference="guest", name="Elara", position=dict(x=5, y=y, area="road"))
    )
    return view


def test_personal_exchange_tracks_a_moving_company_without_exposing_positions(monkeypatch):
    player = seat(travelling=True, trip_revision=None)
    player.update(escort_stage="crossing", exchanges=["crossing"])
    pick = Mock(return_value=("say", "Torren, how did you learn your trade?"))
    with ThreadPoolExecutor(max_workers=1) as pool:
        gate = company.WalkingTable(pool)
        before, after = marching(-1), marching(0)
        before["scene"]["surroundings"][1]["position"].update(x=7)
        _, steps = think(monkeypatch, player, before, pick, gate=gate)
        assert steps[0]["action"] == SOUTH
        gate.drafts["Lark"].future.result(timeout=2)
        prompt = pick.call_args.args[2]
        assert prompt["companions_in_earshot"] == ["Torren"]
        assert not {"nearby", "job", "position", "responsibility", "places"} & prompt.keys()
        assert company.reaffirm(before, after, "say") is None
        counts, acts = think(monkeypatch, player, after, pick, gate=gate)
        assert counts["walking_spoken"] == 1 and len(acts) == 1
        assert acts[0]["turn"] == after["turn"] and "destination" not in acts[0]


@pytest.mark.parametrize("change", ["stage", "contact", "absence", "identity", "voice", "work"])
def test_moving_traveller_does_not_excuse_other_changes(change):
    before, after = marching(-1), marching(0)
    assert company.speech_change(before, after, after_step=True) is None
    scene = after["scene"]
    if change == "stage":
        scene["escort"]["stage"] = "standoff"
    elif change == "contact":
        scene["escort"]["near"] = False
    elif change == "absence":
        scene["escort"].pop("traveller_here")
    elif change == "identity":
        scene["surroundings"][-1]["reference"] = "stranger"
    elif change == "voice":
        after["speech_actions"] = []
    elif change == "work":
        scene["escort"]["witnessed_work"] = [dict(worker="Torren", completed="Joined.")]
    assert company.speech_change(before, after, after_step=True)


@pytest.mark.parametrize(
    "change",
    ["audience", "warning", "wrong_step", "lost", "arrival", "end", "danger", "pass", "injury"],
)
def test_walking_draft_never_bypasses_a_changed_view(monkeypatch, change):
    player = seat(travelling=True, trip_revision=None)
    with ThreadPoolExecutor(max_workers=1) as pool:
        gate = company.WalkingTable(pool)
        pick = Mock(return_value=("PASS", "") if change == "pass" else ("say", "A fine day."))
        _, acts = think(monkeypatch, player, road(-1), pick, gate=gate)
        assert acts[0]["action"] == SOUTH
        gate.drafts["Lark"].future.result(timeout=2)
        v = road(0)
        scene = v["scene"]
        if change == "audience":
            scene["surroundings"][1]["position"]["x"] = 22
        elif change == "warning":
            v["speech_revision"] = "new"
            scene["heard_speech"] = [dict(speaker="Torren", text="Wait!")]
        elif change == "wrong_step":
            scene["surroundings"][0]["position"]["x"] = 4
        elif change == "lost":
            scene["destinations"] = []
        elif change == "arrival":
            v = road(4)
        elif change == "danger":
            scene["travel_interrupted"] = True
        elif change == "injury":
            scene["sheet"] = {"hp": 2}
        oil, acts = think(
            monkeypatch,
            player,
            v,
            Mock(return_value=("WAIT", "")),
            gate=gate,
            closing=change == "end",
        )
        assert all("text" not in a for a in acts)
        assert oil.get("walking_passed" if change == "pass" else "walking_changed") == 1
        assert company.speech_total(oil) == oil.get("speech_chosen", 0)
