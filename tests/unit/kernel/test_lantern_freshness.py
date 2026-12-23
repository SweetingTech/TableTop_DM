"""Independent travel, optional dialogue, and the boundaries between them."""

from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from threading import Barrier, Event
from unittest.mock import Mock

import pytest

from kernel.lantern import company
from kernel.lantern.coordination import escort_plan
from kernel.lantern.scenes import Interactions
from kernel.lantern.transport import ChangedView, ObservationPending, Pending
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


@pytest.mark.parametrize("change", ["name", "x", "area", "level"])
def test_continuation_cannot_redirect_an_accepted_journey(monkeypatch, change):
    from tests.unit.kernel.test_lantern_memory import road, seat, think

    player = seat(travelling=True, trip_revision=None)
    company.accepted_trip(player, road(-1), "GO quay")
    view = road(0, key="new")
    scene = view["scene"]
    if change == "name":
        scene["destinations"][0]["name"] = "Docks"
    elif change == "x":
        scene["destinations"][0]["x"] += 1
    elif change == "area":
        scene["surroundings"][0]["position"]["area"] = "another town"
    else:
        scene["surroundings"][0]["position"]["z"] = 1
    choose = Mock(return_value=("WAIT", ""))
    counts, acts = think(monkeypatch, player, view, choose)
    assert choose.called and not acts and not counts.get("continued")
    assert player["working"]["trip"]["name"] == "Quay"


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


def test_escort_prompt_does_not_teach_dm_only_verbs_or_speak_a_control_label():
    from kernel.lantern.director import propose

    client = Mock(timeout=1)
    client._payload.return_value = b"{}"
    ctx = {"job": {"traveller": "Elara"}}
    client._chat.return_value = '{"action":"say","text":"Captain, STAND_DOWN."}', None
    with pytest.raises(ValueError, match="invalid spoken line"):
        propose(client, "Lark", ctx, ["say", "WAIT"], 3)
    guide = client._payload.call_args.args[0]
    assert "STAND_DOWN" not in guide and "CONTEST" not in guide
    client._chat.return_value = '{"action":"say","text":"Please stand down."}', None
    assert propose(client, "Lark", ctx, ["say", "WAIT"], 4) == ("say", "Please stand down.")
    client._chat.return_value = '{"action":"CONTEST","text":""}', None
    assert propose(client, "Captain", {}, ["STAND_DOWN", "CONTEST"], 5) == ("CONTEST", "")
    assert "STAND_DOWN" in client._payload.call_args.args[0]


def test_gathering_distance_comes_from_the_traveller_in_the_private_view():
    view, _ = walk()
    job = view["scene"]["escort"]
    job.update(stage="safe", traveller_here=dict(x=5, y=4))
    ctx, opts, _ = escort_plan(view, {}, "Lark", False)
    assert ctx["job"]["gathering"] == {"place": "Quay", "your_distance": 5}
    assert ctx["job"]["visible_steps_to_gathering"] == {"Torren": 9}
    assert "5 steps" in ctx["goal"] and "MOVE north" in opts and "WAIT" in opts
    assert "gathering" not in job
    view["scene"]["surroundings"][0]["position"]["y"] = 4
    ctx, _, _ = escort_plan(view, {}, "Lark", False)
    assert ctx["job"]["gathering"]["your_distance"] == 0
    del job["traveller_here"]
    ctx, _, _ = escort_plan(view, {}, "Lark", False)
    assert "gathering" not in ctx["job"]
    assert "visible_steps_to_gathering" not in ctx["job"]


def test_slow_stale_speech_read_does_not_reserve_listeners_or_mark_them_dirty(monkeypatch):
    original, fresh = walk()
    fresh["scene"]["heard_speech"].append(dict(speaker="Torren", text="Wait."))
    gate, entered, release = Interactions(), Event(), Event()
    with gate.reserve({"actor:Torren"}, 0):
        pass
    stamp = gate.snapshot()
    state = dict(phase="Escort", oil={})

    def read(*args):
        entered.set()
        assert release.wait(4)
        return fresh

    def listener():
        with gate.reserve({"actor:Torren"}, stamp) as changed:
            return changed

    monkeypatch.setattr(company, "observe", read)
    execute = Mock(side_effect=AssertionError)
    monkeypatch.setattr(company, "execute", execute)
    with ThreadPoolExecutor(2) as pool:
        result = pool.submit(
            company.submit_choice,
            state,
            Mock(),
            "Lark",
            original,
            "say",
            "Yes.",
            Event(),
            gate,
            0,
            None,
        )
        try:
            assert entered.wait(2)
            assert pool.submit(listener).result(2) is False
        finally:
            release.set()
        assert result.result(2) is False
    execute.assert_not_called()
    assert gate.snapshot() == stamp + 1
    assert not gate.changed_since({"actor:Lark"}, stamp)
    assert state["oil"]["preflight_stale"] == state["oil"]["speech_stale"] == 1
    assert state["oil"]["dispatch_speech"] == state["oil"]["stale_conversation"] == 1


def test_new_warning_during_preflight_still_reaches_final_turn_check(monkeypatch):
    original, fresh = walk()
    newer = deepcopy(fresh)
    newer["turn"] = "newest"
    newer["scene"]["heard_speech"].append(dict(speaker="Torren", text="Look out!"))
    gate = Interactions()
    with gate.reserve({"actor:Lark"}, 0):
        pass
    state = dict(phase="Escort", oil={})
    observe = Mock(return_value=fresh)
    execute = Mock(side_effect=ChangedView(newer))
    monkeypatch.setattr(company, "observe", observe)
    monkeypatch.setattr(company, "execute", execute)
    assert not company.submit_choice(
        state, Mock(), "Lark", original, "MOVE north", "", Event(), gate, 0, None
    )
    assert observe.call_count == execute.call_count == 1
    assert execute.call_args.args[3] == fresh
    assert state["oil"]["discard_step_conversation"] == state["oil"]["stale"] == 1


def test_pending_witness_after_preflight_forces_another_private_read(monkeypatch):
    original, fresh = walk()
    newer = deepcopy(fresh)
    newer["turn"] = "newest"
    newer["scene"]["travel_interrupted"] = True
    execute = Mock(side_effect=ObservationPending)
    monkeypatch.setattr(company, "execute", execute)
    monkeypatch.setattr(company, "observe", Mock(return_value=newer))
    state = dict(oil={})
    assert not company.dispatch(
        state, Mock(), "Lark", original, "MOVE north", "", False, Event(), fresh
    )
    assert execute.call_count == 1
    assert state["oil"]["discard_step_danger"] == 1


def test_early_reply_deadline_wakes_idle_host_before_default_poll(monkeypatch):
    from types import SimpleNamespace

    from kernel.lantern.game import CAST

    stop = Event()
    scene = SimpleNamespace(
        shipment=SimpleNamespace(delivered=0, paid=False),
        witnesses={},
        recovering=set(CAST) - {"Lark"},
    )
    for fn in ("validate", "refresh", "check_host"):
        monkeypatch.setattr(company, fn, Mock())
    monkeypatch.setattr(company, "direction", lambda *args: False)
    monkeypatch.setattr(company, "work", lambda local, *args: company.Result(local, 0.05))
    monkeypatch.setattr(company, "time", SimpleNamespace(monotonic=lambda: 10.0))
    sleep = Mock(side_effect=lambda timeout: stop.set())
    monkeypatch.setattr(stop, "wait", sleep)
    state = dict(oil={}, turn=0, seats={n: {} for n in CAST}, models=dict.fromkeys(CAST, "hosted"))
    company.play(state, Mock(), lambda: scene, Mock(), Mock(), stop, Mock())
    sleep.assert_called_once_with(pytest.approx(0.05))
    assert state["turn"] == 1
