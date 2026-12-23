"""Hearing a fresh warning, holding a meeting point and deliberately leaving it."""

import json
from copy import deepcopy
from threading import Event
from unittest.mock import Mock

import pytest

from kernel.lantern import company
from kernel.lantern.coordination import escort_plan
from kernel.lantern.director import propose
from kernel.lantern.intent import offer_follow_up, reconsider, retain_follow_up
from kernel.lantern.scenes import Interactions
from kernel.lantern.transport import ChangedView
from tests.unit.kernel.test_lantern_freshness import STEP, walk

pytestmark = pytest.mark.unit


def quay(*, route="stair", y=4):
    view, _ = walk()
    scene = view["scene"]
    scene["escort"].update(stage="safe", traveller_here=dict(x=5, y=4))
    scene["surroundings"][0]["position"].update(x=5, y=y)
    scene["destinations"] = [
        dict(name="Quay", x=5, y=4, key="home", here=y == 4, continuing=False, steps=[]),
        dict(name="Tide Stair", x=1, y=3, key=route, here=False, continuing=False, steps=[STEP]),
    ]
    return view


def seat(**changes):
    return dict(key="opaque", escort_stage="safe", exchanges=["safe"], **changes)


def think(monkeypatch, player, view, pick, *, gate=None, closing=False, reject=None):
    state = dict(
        phase="Escort",
        seats={"Lark": player},
        models={"Lark": "hosted"},
        turn=1,
        errors={},
        oil={"paid": closing},
    )
    api = Mock()

    def peer(key, op):
        assert key == "opaque"
        if op["op"] == "observe":
            return view
        if reject:
            raise ChangedView(reject)
        return dict(accepted=True, action=op["action"], turn=op["turn"])

    api.peer.side_effect = peer
    monkeypatch.setattr(company, "choose", pick)
    monkeypatch.setattr(company, "check_host", Mock())
    company.company_turn(state, "Lark", api, Mock(), Event(), Mock(), gate or Interactions())
    return state["oil"], [c.args[1] for c in api.peer.call_args_list if c.args[1]["op"] == "act"]


@pytest.mark.parametrize("choice", ["say", "MOVE north", "GO stair"])
@pytest.mark.parametrize("change", ["expiry", "new", "repeat", "relabel", "empty", "legacy"])
def test_latest_heard_occurrence_is_part_of_every_recheck(choice, change):
    before = quay()
    before["speech_revision"] = "heard-2"
    lines = [dict(speaker="Torren", text=t) for t in ("Here.", "Wait!")]
    before["scene"]["heard_speech"] = lines
    after = deepcopy(before)
    after["turn"] = "later"
    after["scene"]["heard_speech"] = lines[1:]
    match change:
        case "new":
            after["scene"]["heard_speech"].append(dict(speaker="Nera", text="Stop!"))
            after["speech_revision"] = "heard-3"
        case "repeat":
            after["scene"]["heard_speech"] = deepcopy(lines)
            after["speech_revision"] = "heard-3"
        case "relabel":
            after["scene"]["heard_speech"] = [dict(speaker="Unknown", text="Wait!")]
        case "empty":
            after["scene"]["heard_speech"] = []
        case "legacy":
            for view in (before, after):
                del view["speech_revision"]
    confirmed, reason = company.review_choice(before, after, choice)
    if change == "expiry":
        assert confirmed == choice
    else:
        assert confirmed is None and reason == "conversation"


def test_reconsider_draft_without_replaying_it_or_forcing_an_answer(monkeypatch):
    view, player = quay(), seat()
    newer = deepcopy(view)
    newer.update(turn="next", speech_revision="warning")
    newer["scene"]["heard_speech"] = [dict(speaker="Torren", text="Stay clear!")]
    old = "I'll go on ahead."
    pick = Mock(return_value=("say", old))
    oil, _ = think(monkeypatch, player, view, pick, reject=newer)
    assert oil["speech_stale"] == 1 and "recent_lines" not in player
    pick.return_value = ("WAIT", "")
    oil, acts = think(monkeypatch, player, newer, pick)
    assert oil["speech_reoffered"] == oil["speech_reconsidered_silent"] == 1
    ctx = pick.call_args.args[2]
    assert "Stay clear!" in str(ctx) and old not in str(ctx) and "speech_revision" not in str(ctx)
    assert not acts and "revisit_exchange" not in player


@pytest.mark.parametrize("occupied", [False, True])
def test_quiet_prompt_keeps_staying_and_new_travel_available(monkeypatch, occupied):
    gate = Interactions()
    view = quay()
    pick = Mock(return_value=("WAIT", ""))
    player = seat(act_next=not occupied)
    with gate.discussion({"Lark"} if occupied else set(), Event()):
        oil, acts = think(monkeypatch, player, view, pick, gate=gate)
    ctx, opts = pick.call_args.args[2:4]
    assert "say" not in opts and {"WAIT", "GO stair", "MOVE north"} <= set(opts)
    assert bool(oil.get("parallel_actions")) == occupied
    assert not acts and ctx["job"]["at_gathering"] and ctx["suggested_route"] is None
    client = Mock(timeout=1)
    client._payload.return_value = b"{}"
    client._chat.return_value = ('{"action":"WAIT","text":""}', None)
    assert propose(client, "Lark", ctx, opts, 2) == ("WAIT", "")
    guide, payload = client._payload.call_args.args[:2]
    assert "No further travel is required" in guide and "reason to delay" not in guide
    assert "WAIT" in json.loads(payload)["scene"]["goal"]


@pytest.mark.parametrize("action,y", [("GO stair", 4), ("MOVE north", 3)])
def test_departure_is_a_fresh_optional_choice_with_or_without_rekey(monkeypatch, action, y):
    player = seat()
    pick = Mock(return_value=(action, ""))
    oil, acts = think(monkeypatch, player, quay(y=y), pick)
    assert not acts and oil["departure_checks"] == 1
    player = json.loads(json.dumps(player))
    pick.return_value = (action.replace("stair", "new"), "")
    oil, acts = think(monkeypatch, player, quay(route="new", y=y), pick)
    assert oil["departures_confirmed"] == 1 and acts[0]["action"] == STEP
    assert ("destination" in acts[0]) == action.startswith("GO")
    assert "departure" not in player and "WAIT" in pick.call_args.args[3]


def test_pause_or_changed_destination_does_not_confirm_old_departure(monkeypatch):
    player = seat()
    pick = Mock(return_value=("GO stair", ""))
    for x in (1, 2):
        view = quay()
        view["scene"]["destinations"][1]["x"] = x
        assert not think(monkeypatch, player, view, pick)[1]
    pick.return_value = ("WAIT", "")
    assert not think(monkeypatch, player, view, pick)[1]
    pick.return_value = ("GO stair", "")
    assert not think(monkeypatch, player, view, pick)[1]


def test_world_resolution_is_remembered_only_if_seen():
    player, view = {}, quay()
    escort_plan(view, player, "Lark", False)
    job = view["scene"]["escort"]
    del job["stage"], job["traveller_here"]
    view["scene"]["destinations"] = []
    ctx, _, _ = escort_plan(view, player, "Lark", False)
    assert ctx["destination"] == "Quay" and "responsibility" not in ctx
    assert "gathering" not in ctx["job"] and "traveller_here" not in ctx["job"]
    unseen, _, _ = escort_plan(view, {}, "Lark", False)
    assert unseen["destination"] == "Crossing" and "settled" not in unseen["job"]


@pytest.mark.parametrize("change", ["unchanged", "warning", "closing"])
def test_autowalk_yields_to_a_warning_or_session_close(monkeypatch, change):
    view = quay(y=0)
    view["scene"]["destinations"][1]["continuing"] = True
    player = seat(travelling=True, trip_revision=None, act_next=True)
    pick = Mock(return_value=("PASS", ""))
    if change == "warning":
        view["speech_revision"] = "later"
        view["scene"]["heard_speech"] = [dict(speaker="Torren", text="Lark, wait for me?")]
    oil, acts = think(monkeypatch, player, view, pick, closing=change == "closing")
    if change == "unchanged":
        assert len(acts) == 1 and oil["continued"] == 1
        pick.assert_not_called()
    else:
        assert not acts and oil["trip_rechecks"] == 1
        assert pick.call_args.args[3] == ["say", "PASS"]
        if change == "warning":
            assert pick.call_args.args[2]["asked_by"] == "Torren"


def test_spoken_trip_cannot_bypass_the_gathering_check():
    view, player = quay(), seat()
    ctx, opts, _ = escort_plan(view, player, "Lark", False)
    offer_follow_up(ctx, opts)
    ctx["selected_next"] = "GO stair"
    retain_follow_up(player, view, ctx, "I'll head to Tide Stair.")
    assert reconsider(player, view, ctx, opts, outing={"oil": {}, "turn": 3}) is None
    assert ctx["available_promise"] == "GO stair" and "WAIT" in opts


def test_passing_through_meeting_requires_a_choice_but_confirmed_departure_continues(monkeypatch):
    player = seat(travelling=True, trip_revision=None)
    view = quay()
    view["scene"]["destinations"][1]["continuing"] = True
    choose = Mock(return_value=("GO stair", ""))
    oil, acts = think(monkeypatch, player, view, choose)
    assert oil["departure_checks"] == 1 and not acts
    oil, acts = think(monkeypatch, player, view, choose)
    assert oil["departures_confirmed"] == 1 and acts[0]["destination"] == "stair"
    later = quay(y=3, route="new")
    later["scene"]["destinations"][1].update(continuing=True, steps=["Try to take one step west"])
    later["actions"].append("Try to take one step west")
    oil, acts = think(monkeypatch, player, later, choose)
    assert choose.call_count == 2 and oil["continued"] == 1
    assert acts[0]["destination"] == "new"


@pytest.mark.parametrize("repeat", [True, False])
def test_promise_hears_a_repeated_warning_after_the_speakers_own_announcement(repeat):
    view, player = quay(y=0), seat()
    view["speech_revision"] = "old"
    warning = dict(speaker="Torren", text="Wait!")
    view["scene"]["heard_speech"] = [warning]
    ctx, opts, _ = escort_plan(view, player, "Lark", False)
    offer_follow_up(ctx, opts)
    ctx["selected_next"] = "GO stair"
    words = "I'll head to Tide Stair."
    retain_follow_up(player, view, ctx, words)
    spoken = dict(speaker="Lark", text=words)
    view["speech_revision"] = "another-warning" if repeat else "own-words"
    view["scene"]["heard_speech"] = [spoken, warning] if repeat else [warning, spoken]
    choice = reconsider(player, view, ctx, opts, outing={"oil": {}, "turn": 3})
    assert choice == (None if repeat else "GO stair")
