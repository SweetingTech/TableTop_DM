import threading
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest

from kernel.lantern import company
from kernel.lantern.coordination import escort_plan, share
from kernel.lantern.transport import ChangedView, Pending
from tests.unit.kernel.test_shipment import discussion_view

pytestmark = pytest.mark.unit


def briefing():
    view = discussion_view()
    del view["scene"]["shipment"]
    view["scene"]["escort"] = dict(
        traveller="Elara",
        route=["Inn", "Crossing", "Quay"],
        own=["join"],
        stage="outbound",
        traveller_here=dict(x=3, y=0),
    )
    view["scene"]["heard_speech"] = [dict(speaker="Torren", text="Lark, meet at the crossing?")]
    view["actions"] = ["Escort · Shield the traveller at close range"]
    return view


def test_reports_are_personal_and_do_not_change_work_or_set_a_destination():
    seat = {}
    view = briefing()
    ctx, options, _ = escort_plan(view, seat, "Lark", False)
    share(ctx, seat)
    assert ctx["asked_by"] == "Torren" and ctx["companions_nearby"] == ["Torren"]
    assert {"say", "WAIT", view["actions"][0]} <= set(options)
    assert "follow_up" not in seat
    view["scene"]["heard_speech"] = [dict(speaker="Torren", text="I got her to the quay!")]
    ctx, _, _ = escort_plan(view, seat, "Lark", False)
    share(ctx, seat)
    view["scene"]["heard_speech"] = []
    for memory in (seat, {}):
        ctx, _, _ = escort_plan(view, memory, "Lark", False)
        share(ctx, memory)
        assert bool(ctx["companion_reports"]) == (memory is seat)
        assert ctx["job"]["stage"] == "outbound" and ctx["job"]["own"] == ["join"]
        assert ctx["destination"] == "Crossing"


@pytest.mark.parametrize("changed", [False, True])
def test_revalidate_one_definite_refusal_without_repeating_observation(monkeypatch, changed):
    before = briefing()
    fresh = deepcopy(before)
    fresh["turn"] = "two"
    if changed:
        fresh["scene"]["escort"]["stage"] = "standoff"
    execute = Mock(side_effect=[ChangedView(fresh), True])
    observe = Mock(side_effect=AssertionError)
    monkeypatch.setattr(company, "execute", execute)
    monkeypatch.setattr(company, "observe", observe)
    s = {"oil": {}}
    assert (
        company.dispatch(
            s, Mock(), "Lark", before, before["actions"][0], "", True, threading.Event()
        )
        is not changed
    )
    assert execute.call_count == (1 if changed else 2)
    assert not observe.called


def test_ambiguous_refusal_is_never_replayed(monkeypatch):
    execute = Mock(side_effect=Pending)
    monkeypatch.setattr(company, "execute", execute)
    with pytest.raises(Pending):
        company.dispatch(
            {"oil": {}}, Mock(), "Lark", briefing(), "say", "Hello", True, threading.Event()
        )
    execute.assert_called_once()


def test_wall_time_never_overrides_world_readiness():
    from cognition.outing import Site, Traveller
    from kernel.lantern import travel
    from kernel.lantern.game import ROYAL

    pos = Site("road", 1, 0)
    person = Traveller(uuid4(), "Lark", pos, 10)
    princess = Traveller(uuid4(), ROYAL, pos, 10)
    job = SimpleNamespace(
        stage="outbound", hold_until=0, revision=7, members=lambda deed: [person.entity]
    )
    scene = SimpleNamespace(
        seconds=3, convoy=job, recovering={ROYAL}, players={ROYAL: princess, "Lark": person}
    )
    save = {"oil": {"step_due": 25}, "history": ["escort-outbound"], "id": uuid4().hex}
    api = Mock()
    args = save, scene, 170, Mock(), api, threading.Event(), Mock()
    assert not travel.direction(*args)
    api.command.assert_not_called()
    scene.recovering.clear()
    assert travel.direction(*args)
    api.command.assert_called_once()


def test_busy_seat_does_not_block_an_unrelated_ready_actor(monkeypatch):
    from kernel.lantern.game import CAST

    scene = SimpleNamespace(
        shipment=SimpleNamespace(delivered=0, paid=False),
        witnesses={},
        recovering=set(CAST) - {"Vesper"},
    )
    stop = threading.Event()
    ran = []
    for fn in ("validate", "refresh", "direction", "check_host"):
        monkeypatch.setattr(company, fn, lambda *args: None)

    def ready(local, name, *args):
        ran.append(name)
        stop.set()
        return company.Result(local, 0)

    monkeypatch.setattr(company, "work", ready)
    state = dict(oil={}, turn=0, seats={n: {} for n in CAST}, models=dict.fromkeys(CAST, "hosted"))
    company.play(state, Mock(), lambda: scene, Mock(), Mock(), stop, Mock())
    assert ran == ["Vesper"]


def test_projection_check_is_cancellable_and_releases_transaction(monkeypatch):
    from contextlib import contextmanager

    from kernel.lantern import records

    stop = threading.Event()
    opened = []

    @contextmanager
    def transaction(**kwargs):
        opened.append(True)
        try:
            yield MockDatabase()
        finally:
            opened.pop()

    class MockDatabase:
        @contextmanager
        def cursor(self):
            yield "cursor"

    def wait(seconds):
        assert not opened and seconds > 0

    monkeypatch.setattr(stop, "wait", wait)
    monkeypatch.setattr(records, "transaction", transaction)
    pending = Mock(side_effect=[{"body"}, set()])
    monkeypatch.setattr(records, "pending_observers", pending)
    state = {"actor": str(uuid4()), "scope": dict(world_id="world", branch_id="branch")}
    assert records.await_projection(state, "db", "body", stop)
    pending.assert_called_with("cursor", "world", "branch", ["body"])
    stop.set()
    assert not records.await_projection(state, "db", "body", stop)
    assert pending.call_count == 2
