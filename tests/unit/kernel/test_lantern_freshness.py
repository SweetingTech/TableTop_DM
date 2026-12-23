"""Independent travel, optional dialogue, and the boundaries between them."""

from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from threading import Barrier, Event
from unittest.mock import Mock

import pytest

from kernel.lantern import company
from kernel.lantern.coordination import escort_plan
from kernel.lantern.scenes import Interactions
from kernel.lantern.transport import ChangedView, Pending
from tests.unit.kernel.test_lantern_coordination import briefing

pytestmark = pytest.mark.unit
STEP = "Try to take one step north"


def walk():
    view = briefing()
    view["actions"].append(STEP)
    scene = view["scene"]
    scene["heard_speech"] = []
    scene["experiences"] = []
    scene["surroundings"][1]["position"].update(x=9)
    fresh = deepcopy(view)
    fresh["turn"] = "new"
    fresh["scene"]["surroundings"][1]["position"].update(x=10)
    fresh["scene"]["experiences"].append("Movement to (10, -1).")
    return view, fresh


def test_fresh_authorized_step_after_a_distant_move(monkeypatch):
    original, fresh = walk()
    saved = deepcopy((original, fresh))
    api = Mock()
    api.peer.side_effect = [ChangedView(fresh), dict(accepted=True, turn="new", action=STEP)]
    monkeypatch.setattr(company, "check_host", Mock())
    s = dict(seats={"Lark": dict(key="private")}, oil={}, turn=5)
    assert company.dispatch(s, api, "Lark", original, "MOVE north", "", True, Event())
    assert [c.args[1] for c in api.peer.call_args_list] == [
        dict(op="act", turn=token, action=STEP) for token in ("one", "new")
    ]
    assert s["oil"]["independent_steps"] == s["oil"]["dispatch_step"] == 1
    assert "stale" not in s["oil"]
    assert (original, fresh) == saved


@pytest.mark.parametrize(
    "change,reason",
    [
        ("contact", "local_scene"),
        ("tile", "local_scene"),
        ("earshot", "local_scene"),
        ("level", "local_scene"),
        ("unknown", "local_scene"),
        ("status", "local_scene"),
        ("handoff", "coverage"),
        ("heard", "conversation"),
        ("traveller", "escort"),
        ("danger", "danger"),
        ("injured", "actor"),
        ("gone", "unavailable"),
        ("combat", "local_scene"),
        ("standoff", "local_scene"),
    ],
)
def test_step_never_bypasses_a_material_change(change, reason):
    original, fresh = walk()
    scene = fresh["scene"]
    row = scene["surroundings"][1]
    match change:
        case "contact":
            row["position"].update(x=6)
        case "tile":
            row["position"].update(x=5, y=-2)
        case "earshot":
            row["position"].update(x=14)
        case "level":
            row["position"].update(z=2)
        case "unknown":
            row["name"] = "Unknown"
        case "status":
            row["status"] = "DEFEATED"
        case "handoff":
            row["position"].update(x=2, y=0)
        case "heard":
            scene["heard_speech"].append(dict(speaker="Torren", text="Wait!"))
        case "traveller":
            scene["escort"]["traveller_here"]["x"] += 1
        case "danger":
            scene["travel_interrupted"] = True
        case "injured":
            scene["sheet"] = {"hp": 1}
        case "gone":
            fresh["actions"].remove(STEP)
        case "combat":
            fresh["actions"].append("Take a defensive guard")
        case "standoff":
            original["scene"]["escort"]["stage"] = scene["escort"]["stage"] = "standoff"
    api = Mock()
    api.peer.return_value = fresh
    s = dict(seats={"Lark": dict(key="private")}, oil={}, turn=5)
    assert not company.dispatch(s, api, "Lark", original, "MOVE north", "", False, Event())
    api.peer.assert_called_once_with("private", dict(op="observe"))
    assert s["oil"]["discard_step_" + reason] == s["oil"]["stale"] == 1


def test_go_cannot_switch_to_an_unreserved_step_or_different_goal():
    old, fresh = walk()
    for view in (old, fresh):
        view["actions"].append("Try to take one step east")
        view["scene"]["destinations"] = [
            dict(
                name="Quay", key=view["turn"], steps=[STEP], here=False, continuing=False, x=5, y=-6
            )
        ]
    assert company.reaffirm(old, fresh, "GO one") == "GO new"
    route = fresh["scene"]["destinations"][0]
    route["steps"] = ["Try to take one step east"]
    assert company.review_choice(old, fresh, "GO one") == (None, "step_changed")
    route["x"] = 6
    assert company.review_choice(old, fresh, "GO one") == (None, "route")


def test_second_change_counts_once_and_ambiguous_delivery_never_replays(monkeypatch):
    old, fresh = walk()
    execute = Mock(side_effect=[ChangedView(fresh), ChangedView(fresh), Pending()])
    monkeypatch.setattr(company, "execute", execute)
    s = {"oil": {}}
    assert not company.dispatch(s, Mock(), "Lark", old, "MOVE north", "", True, Event())
    assert s["oil"]["stale"] == s["oil"]["discard_step_churn"] == 1
    with pytest.raises(Pending):
        company.dispatch(s, Mock(), "Lark", old, "MOVE north", "", True, Event())
    assert execute.call_count == 3 and s["oil"]["dispatch_step"] == 2


def test_two_ordinary_menus_can_both_offer_speech_while_deliberating(monkeypatch):
    barrier = Barrier(2, timeout=4)
    gate = Interactions()

    def choose(s, name, ctx, options, *rest):
        assert {"say", "WAIT", "MOVE north"} <= set(options)
        assert not ctx.get("discussion")
        barrier.wait()
        return "WAIT", ""

    monkeypatch.setattr(company, "choose", choose)

    def play(name, other):
        view, _ = walk()
        view["scene"]["identity"]["name"] = name
        view["scene"]["surroundings"][1]["name"] = other
        api = Mock()
        api.peer.return_value = view
        state = dict(
            seats={name: dict(key="opaque", exchanges=["outbound"])},
            phase="Escort",
            models={name: "hosted"},
            oil={"paid": False},
            errors={},
            turn=1,
        )
        result = company.company_turn(state, name, api, Mock(), Event(), Mock(), gate)
        assert result.resting and state["oil"]["speech_mixed_offered"] == 1
        api.peer.assert_called_once()

    with ThreadPoolExecutor(max_workers=2) as pool:
        a = pool.submit(play, "Lark", "Torren")
        b = pool.submit(play, "Torren", "Lark")
        a.result(timeout=6)
        b.result(timeout=6)
    assert not gate.talking and not gate.considering


def test_speculation_cannot_take_a_reply_slot_or_leak_through_release():
    gate = Interactions()
    audience = {"Lark", "Torren"}
    with gate.discussion(audience, Event(), mixed=True):
        with gate.discussion(audience, Event(), mixed=True):
            assert gate.talking == audience
        with gate.discussion(audience, Event()) as reply:
            assert reply == "ready"
            with gate.discussion(audience, Event(), optional=True, mixed=True) as late:
                assert late == "occupied"
        assert gate.talking == audience
    assert not gate.talking


def test_only_current_addressed_comments_are_highlighted():
    view, _ = walk()
    old = dict(speaker="Torren", text="Lark, wait.")
    new = dict(speaker="Torren", text="Lark, I can see her.")
    view["scene"]["heard_speech"] = [old, dict(speaker="Lark", text="I see."), new]
    ctx, opts, _ = escort_plan(view, {"exchanges": ["outbound"]}, "Lark", False)
    assert ctx["said_to_you"] == [new] and "say" in opts and "MOVE north" in opts
    view["scene"]["surroundings"][1]["position"]["x"] = 20
    ctx, _, _ = escort_plan(view, {"exchanges": ["outbound"]}, "Lark", False)
    assert "said_to_you" not in ctx


def test_deliberately_waiting_after_speech_allows_a_fresh_question(monkeypatch):
    view, _ = walk()
    seat = dict(key="private", act_next=True, exchanges=["outbound"])
    state = dict(
        seats={"Lark": seat},
        phase="Escort",
        models={"Lark": "hosted"},
        oil={"paid": False},
        errors={},
        turn=1,
    )
    pick = Mock(side_effect=[("WAIT", ""), ("PASS", "")])
    monkeypatch.setattr(company, "choose", pick)
    api = Mock()
    api.peer.return_value = view
    company.company_turn(state, "Lark", api, Mock(), Event(), Mock(), Interactions())
    assert not seat.get("act_next")
    view["scene"]["heard_speech"] = [dict(speaker="Torren", text="Lark, where are you?")]
    company.company_turn(state, "Lark", api, Mock(), Event(), Mock(), Interactions())
    assert pick.call_args.args[2]["asked_by"] == "Torren"
    assert pick.call_args.args[3] == ["say", "PASS"] and not seat["pending_replies"]
