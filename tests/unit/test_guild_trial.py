"""Offline scheduler, privacy and routing regressions for the Guild Master runner."""

import json
import threading
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import pytest

from experiments.guild_cast import Fault, Role
from experiments.guild_trial import Fragment, Invitation, Memory, Trial, Walk
from kernel.lantern.speaking import FairSpeakingTurns

pytestmark = pytest.mark.unit


def invite():
    view = dict(
        scene=dict(surroundings=[dict(name="B", reference="subject")], heard_speech=[]),
        actions=["Try to take one step west"],
        speech_actions=["Say assert in a normal voice"],
    )
    return Invitation(
        "A", view, 10, dict(directions=["west"], notes=[], results=[]), {"L2": "event"}, {}
    )


def test_new_input_private_holds_and_end_do_not_submit(tmp_path):
    t = Trial(
        SimpleNamespace(seats={"A": None}), {"A": ["a", "b"], "DM": ["d", "e"]}, set(), tmp_path
    )
    m = t.mem["A"]
    m.fragment = Fragment("half", None)
    inv = invite()
    t.apply("A", inv, dict(action="hold", thought="not said"), "p")
    assert m.fragment.paused and m.thought == "not said"
    assert not t.mem["DM"].thought
    t.apply("A", inv, dict(action="listen"), "q")
    assert m.fragment.paused
    t.apply("A", inv, dict(action="drop"), "r")
    assert m.fragment is None and not m.thought
    m.walk = Walk("west", 3, "original", (0, 0))
    t.apply("A", inv, dict(action="end"), "s")
    assert m.ended and m.walk.left == 3 and not t.events


def test_bid_requires_listener_label_and_live_opening():
    inv = invite()
    line = dict(action="say", to="B", text="Still there.", reply="L2")
    assert inv.valid(line)
    for values in (
        dict(to="A"),
        dict(reply="event"),
        dict(to="absent"),
        dict(action="interrupt"),
        dict(reply="L1"),
    ):
        assert not inv.valid({**line, **values})
    assert not inv.valid(dict(action="move", direction="west", steps=-1))
    assert not inv.valid(dict(action="move", direction="south"))
    assert inv.valid(dict(action="move", direction="west", steps=4))
    now = [9.9]
    floor = FairSpeakingTurns(clock=lambda: now[0])
    with floor.compete("B", inv.group(), 9, threading.Event()) as start:
        start.spoken = "There is more"
        start.occurrence = "event"
    opening = floor.opening("A", 10, "B", start.spoken, "event")
    assert opening
    inv.openings["L2"] = opening
    p = {**line, "action": "interrupt"}

    def respond(*args):
        return json.dumps(p)

    role = Role("A", ("a", "b"), {"a"}, lambda _: None, respond)
    now[0] = 10
    with inv.stack:
        assert inv.decide(role, floor, threading.Event(), None)[0] == p
        assert inv.turn.cut_in
    late = invite()
    late.openings.update(inv.openings)
    now[0] = 20
    with late.stack:
        assert late.decide(role, floor, threading.Event(), None)
        assert late.turn and not late.turn.cut_in


@pytest.mark.parametrize(("fault", "attempts"), [("timeout", 2), ("rate limit", 1)])
def test_only_same_role_memory_survives_switch_and_return(fault, attempts):
    rows = []
    seen = []
    memory = Memory(notes=["personal"])

    def provider(model, system, context, limit, row):
        seen.append((model, context["notes"].copy()))
        if model == "main" and len(seen) <= attempts:
            raise Fault(fault)
        return '{"action":"listen"}'

    def run():
        role = Role("A", ("main", "backup"), {"main", "backup"}, rows.append, provider)
        return role.decide(
            "test", lambda _: memory.private(), invite().valid, "event", lambda: True, lambda: False
        )

    assert run()
    assert seen == [("main", ["personal"])] * attempts + [("backup", ["personal"])]
    memory.notes.append("later")
    assert run()
    assert seen[-1] == ("main", ["personal", "later"])
    assert [r["last_event"] for r in rows if r["kind"] == "switch"] == ["event"]
    assert "personal" not in json.dumps(rows)


def test_changed_timeout_and_unavailable_routes_cannot_consume_an_action():
    seen = []

    def fail(*args):
        raise Fault("timeout")

    role = Role("A", ("p", "s"), {"p", "s"}, seen.append, fail)
    assert not role.decide("", lambda _: {}, invite().valid, None, lambda: False, lambda: False)
    assert len(seen) == 1 and role.index == 0
    role.available.clear()
    assert not role.decide("", lambda _: {}, invite().valid, None, lambda: True, lambda: False)
    assert role.index == 2 and seen[-1]["replacement"] is None


def test_other_seat_deliberates_while_one_is_slow():
    entered = threading.Event()
    finish = threading.Event()

    def respond(model, *args):
        if model == "slow":
            entered.set()
            assert finish.wait(5)
        return '{"action":"listen"}'

    floor = FairSpeakingTurns()
    with ThreadPoolExecutor(2) as pool:

        def ask(n):
            inv = invite()
            inv.name = n
            role = Role(n, (n, "secondary"), {n}, lambda _: None, respond)
            return pool.submit(inv.decide, role, floor, threading.Event(), None)

        slow = ask("slow")
        try:
            assert entered.wait(3)
            assert ask("quick").result(3)
            assert not slow.done()
        finally:
            finish.set()
        assert slow.result(3)
