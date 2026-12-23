"""A spoken plan is neither an action receipt nor a script for the next turn."""

import json
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from kernel.lantern import company
from kernel.lantern.coordination import obsolete_draft
from kernel.lantern.game import CAST
from kernel.lantern.intent import offer_follow_up, reconsider, retain_follow_up, track_promise
from kernel.lantern.scenes import Interactions
from kernel.lantern.transport import ChangedView, ObservationPending, Pending
from tests.unit.kernel.test_lantern_coordination import briefing

pytestmark = pytest.mark.unit


def promise(view, action, words="I can help."):
    seat = {"key": "opaque", "act_next": True}
    ctx = {"name": "Lark", "selected_next": action}
    offer_follow_up(ctx, ["say", action])
    retain_follow_up(seat, view, ctx, words)
    state = dict(
        phase="Escort",
        oil={"paid": False},
        turn=1,
        seats={"Lark": seat},
        models={"Lark": "hosted"},
        errors={},
    )
    track_promise(seat, state["oil"], 1)
    return state


def step(state, api, gate=None):
    state["turn"] += 1
    return company.company_turn(state, "Lark", api, Mock(), Event(), Mock(), gate or Interactions())


@pytest.mark.parametrize("decision", ["same", "alternative", "wait"])
def test_new_speech_then_provider_failure_does_not_lose_the_plan(monkeypatch, decision):
    view = briefing()
    action = view["actions"][0]
    state = promise(view, action)
    view["actions"].append("Try to take one step east")
    view["scene"]["heard_speech"].append(dict(speaker="Torren", text="I am back."))
    choice = {"same": action, "alternative": "MOVE east", "wait": "WAIT"}[decision]
    pick = Mock(side_effect=[Pending(), (choice, "")])
    monkeypatch.setattr(company, "choose", pick)
    monkeypatch.setattr(company, "check_host", Mock())
    api = Mock()
    api.peer.side_effect = [
        view,
        view,
        dict(
            accepted=True, turn=view["turn"], action=view["actions"][int(decision == "alternative")]
        ),
    ]
    step(state, api)
    state = json.loads(json.dumps(state))
    assert "reviewing" in state["seats"]["Lark"] and "fulfilled" not in state["oil"]
    step(state, api)
    for turn in pick.call_args_list:
        assert turn.args[2]["available_promise"] == action
        assert {action, "MOVE east", "WAIT"} <= set(turn.args[3])
    [record] = state["seats"]["Lark"]["promise_history"]
    assert record == dict(
        offered=1,
        resolved=3,
        serial=1,
        action=action,
        reason="conversation",
        outcome={"same": "reselected", "alternative": "changed_plan", "wait": "chose_wait"}[
            decision
        ],
    )
    assert state["oil"].get("fulfilled", 0) == int(decision == "same")
    assert api.peer.call_count == (2 if decision == "wait" else 3)


@pytest.mark.parametrize("interruption", ["changed", "projection", "uncertain", "mismatch"])
def test_delivery_uncertainty_cannot_authorize_a_second_submission(monkeypatch, interruption):
    view = briefing()
    action = view["actions"][0]
    state = promise(view, action)
    fresh = briefing()
    fresh["turn"] = "new"
    fresh["scene"]["heard_speech"].append(dict(speaker="Torren", text="Wait!"))
    api = Mock()
    pick = Mock(return_value=(action, ""))
    monkeypatch.setattr(company, "choose", pick)
    monkeypatch.setattr(company, "check_host", Mock())
    if interruption == "changed":
        api.peer.side_effect = [view, ChangedView(fresh)]
        step(state, api)
    else:
        error = {
            "projection": ObservationPending(),
            "uncertain": TimeoutError(),
            "mismatch": dict(accepted=True, turn="unexpected", action=action),
        }[interruption]
        api.peer.side_effect = [view, error, ObservationPending()]
        with pytest.raises((Pending, TimeoutError)):
            step(state, api)
    assert not pick.called and not state["oil"].get("fulfilled")
    seat = state["seats"]["Lark"]
    if interruption in ("uncertain", "mismatch"):
        assert seat["promise_history"][0]["outcome"] == "unconfirmed"
        assert "reviewing" not in seat and "follow_up" not in seat
        assert api.peer.call_count == 2
    else:
        api.peer.side_effect = [fresh, dict(accepted=True, turn="new", action=action)]
        step(state, api)
        assert pick.call_count == 1 and state["oil"]["promise_reselected"] == 1
        assert state["oil"]["fulfilled"] == state["oil"]["promised"] == 1


def test_leg_change_retires_stale_work_without_prompting_it_again():
    view = briefing()
    state = promise(view, view["actions"][0])
    view["scene"]["escort"].update(stage="crossing", mustering=False)
    ctx = {}
    seat = state["seats"]["Lark"]
    assert reconsider(seat, view, ctx, view["actions"], outing=state) is None
    assert not ctx and state["oil"]["promise_leg_changed"] == 1
    assert "reviewing" not in seat


def test_route_rebind_requires_same_landmark_and_location():
    view = briefing()
    move = "Try to take one step north"
    view["actions"].append(move)
    route = dict(key="first", steps=[move], continuing=False, here=False, name="Quay", x=4, y=0)
    view["scene"]["destinations"] = [route]
    state = promise(view, "GO first", "I'll go to the Quay.")
    seat = state["seats"]["Lark"]
    route.update(key="other")
    assert reconsider(seat, view, {}, ["GO other"], outing=state) == "GO other"
    route.update(x=99)
    assert reconsider(seat, view, {}, ["GO other"], outing=state) is None
    assert state["oil"]["promise_route_changed"] == 1


def test_overlapping_unsolicited_line_yields_only_the_voice(monkeypatch):
    view = briefing()
    view["scene"]["heard_speech"] = []
    api = Mock()
    api.peer.return_value = view
    state = promise(view, view["actions"][0])
    seat = state["seats"]["Lark"] = {"key": "opaque", "exchanges": ["outbound"]}
    pick = Mock(return_value=("WAIT", ""))
    monkeypatch.setattr(company, "choose", pick)
    gate = Interactions()
    with gate.discussion({"Torren"}, Event()):
        step(state, api, gate)
        assert gate.talking == {"Torren"}
    opts = pick.call_args.args[3]
    assert "say" not in opts and "WAIT" in opts and view["actions"][0] in opts
    assert seat["exchanges"] == ["outbound"] and state["oil"]["parallel_actions"] == 1
    assert not gate.talking


def test_departure_must_be_observed_and_past_reports_are_allowed():
    view = briefing()
    line = "I'm closing the gap before we start the crossing."
    job = view["scene"]["escort"]
    job.update(stage="crossing", mustering=True)
    assert not obsolete_draft(view, line)
    job["mustering"] = False
    assert obsolete_draft(view, line)
    assert not obsolete_draft(view, "I remember what you said before we start the crossing.")
    assert not obsolete_draft(view, "Are you ready to depart?")


def test_brief_world_recovery_does_not_cancel_a_seat_delay(monkeypatch):
    stop = Event()
    ran = []
    idle = set(CAST) - {"Vesper"}
    scene = SimpleNamespace(
        shipment=SimpleNamespace(delivered=0, paid=False), witnesses={}, recovering=idle
    )
    for fn in ("validate", "refresh", "check_host"):
        monkeypatch.setattr(company, fn, Mock())

    def worker(local, name, *args):
        ran.append(name)
        return company.Result(local, 10)

    monkeypatch.setattr(company, "work", worker)
    rounds = []

    def schedule(*args):
        rounds.append(True)
        if len(rounds) == 2:
            scene.recovering = set(CAST)
        elif len(rounds) == 3:
            scene.recovering = idle
        elif len(rounds) == 4:
            stop.set()
        return False

    monkeypatch.setattr(company, "direction", schedule)
    state = dict(oil={}, turn=0, seats={n: {} for n in CAST}, models=dict.fromkeys(CAST, "hosted"))
    company.play(state, Mock(), lambda: scene, Mock(), Mock(), stop, Mock())
    assert ran == ["Vesper"]


def test_voice_is_released_before_waiting_on_a_silent_submission(monkeypatch):
    api, gate = Mock(), Interactions()
    view = briefing()
    view["scene"]["heard_speech"] = []
    action = view["actions"][0]
    state = promise(view, action)
    state["seats"]["Lark"] = {"key": "opaque", "exchanges": ["outbound"]}

    def choose(*args):
        assert "say" in args[3] and "Torren" in gate.talking
        return action, ""

    def submit(*args):
        assert not gate.talking
        return True

    api.peer.return_value = view
    monkeypatch.setattr(company, "choose", choose)
    monkeypatch.setattr(company, "dispatch", submit)
    step(state, api, gate)
    assert not gate.speech_since("Torren", 0)


def test_new_line_during_observation_defers_only_the_affected_draft(monkeypatch):
    gate, view, api = Interactions(), briefing(), Mock()
    state = promise(view, view["actions"][0])
    seat = state["seats"]["Lark"] = {"key": "opaque"}

    def observe(*args):
        gate.spoke({"Torren", "Lark"})
        return view

    pick = Mock(side_effect=AssertionError("already stale"))
    monkeypatch.setattr(company, "choose", pick)
    api.peer.side_effect = observe
    step(state, api, gate)
    assert state["oil"]["speech_refreshes"] == 1
    assert not pick.called and seat["pending_replies"] and not gate.talking
    assert not gate.speech_since("Nera", 0)


def test_unsuccessful_drafts_defer_an_exchange_without_consuming_it(monkeypatch):
    api, view = Mock(), briefing()
    view["scene"]["heard_speech"] = []
    api.peer.return_value = view
    state = promise(view, view["actions"][0])
    seat = state["seats"]["Lark"] = {"key": "opaque"}
    pick = Mock(side_effect=[("say", "Hello."), ("say", "Hello."), ("WAIT", ""), ("PASS", "")])
    monkeypatch.setattr(company, "choose", pick)
    monkeypatch.setattr(company, "dispatch", Mock(return_value=False))
    for _ in range(3):
        step(state, api)
        assert not seat.get("exchanges")
    assert "say" not in pick.call_args.args[3]
    step(state, api)
    assert seat["exchanges"] == ["outbound"]


def test_finished_escort_has_no_handoff_but_still_checks_the_audience():
    from copy import deepcopy

    view = briefing()
    view["scene"]["escort"].update(stage="safe", traveller_here=dict(x=5, y=0))
    fresh = deepcopy(view)
    fresh["turn"] = "two"
    friend = fresh["scene"]["surroundings"][1]
    friend["position"]["x"] = 7
    assert company.reaffirm(view, fresh, "say") == "say"
    friend["position"]["x"] = 15
    assert company.reaffirm(view, fresh, "say") is None


def test_an_independent_step_can_rebind_only_on_identical_private_evidence():
    from copy import deepcopy

    view = briefing()
    view["actions"].append("Try to take one step north")
    fresh = deepcopy(view)
    fresh["turn"] = "two"
    assert company.reaffirm(view, fresh, "MOVE north") == "MOVE north"
    assert company.reaffirm(view, fresh, "MOVE east") is None
    fresh["scene"]["surroundings"][1]["position"]["x"] += 1
    assert company.reaffirm(view, fresh, "MOVE north") is None
