"""Voice priority is local, temporary and conditional on a fresh proposal."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Event

import pytest

from kernel.lantern.game import CAST
from kernel.lantern.speaking import FairSpeakingTurns

pytestmark = pytest.mark.unit
GROUP = {"actor:Lark", "actor:Cinder", "actor:Nera"}


def contender(turns, name, group, observed, stop, *, urgent=False):
    with turns.compete(name, group, observed, stop, urgent=urgent) as ticket:
        if ticket is None:
            return False
        ticket.spoken = "Hello"
        return True


def test_late_speaker_gets_a_chance_but_cannot_reuse_old_decision(monkeypatch):
    now = 1.0
    turns = FairSpeakingTurns(lambda: now)
    stop = Event()
    assert contender(turns, "Cinder", GROUP, now, stop)
    now = 5
    assert not contender(turns, "Nera", GROUP, 1.0, stop)
    # Prove that the fast bidder waits outside the resource lock, without a sleep race.
    waiting = Event()
    wait = turns.changed.wait

    def observed_wait(delay):
        waiting.set()
        return wait(delay)

    monkeypatch.setattr(turns.changed, "wait", observed_wait)
    with ThreadPoolExecutor(1) as pool, turns.considering("Nera", GROUP, now):
        fast = pool.submit(contender, turns, "Cinder", GROUP, now, stop)
        assert waiting.wait(2)
        assert not turns.pending
        assert contender(turns, "Nera", GROUP, now, stop)
        assert not fast.result(2)
    assert not turns.thinking and not turns.pending
    assert not contender(turns, "Cinder", GROUP, now, stop)


@pytest.mark.parametrize("change", ["leave", "split", "stale", "control", "urgent", "expiry"])
def test_no_grace_when_no_live_higher_priority_peer(monkeypatch, change):
    now = 4.0
    turns = FairSpeakingTurns(lambda: now)
    turns.missed("Nera", GROUP)
    if change == "control":
        turns.forget("Nera")
    if change == "expiry":
        now += 36
    if change in ("expiry", "control"):
        assert turns._credit("Nera", GROUP) == 0
        turns.missed("Cinder", GROUP)
    if change == "stale":
        turns.finished["actor:Nera"] = 3
    monkeypatch.setattr(turns.changed, "wait", lambda *_: pytest.fail("unnecessary delay"))
    others = {"actor:Nera", "actor:Vesper"} if change == "split" else GROUP
    with turns.considering("Nera", others, 2 if change == "stale" else now):
        if change != "leave":
            assert contender(turns, "Cinder", GROUP, now, Event(), urgent=change == "urgent")
    if change == "leave":
        assert contender(turns, "Cinder", GROUP, now, Event())


def test_pass_and_stop_release_without_assigning_the_next_speaker():
    turns = FairSpeakingTurns()
    stop = Event()
    observed = turns.clock()
    turns.missed("Nera", GROUP)
    with ThreadPoolExecutor(1) as pool:
        with turns.considering("Nera", GROUP, observed):
            result = pool.submit(contender, turns, "Lark", GROUP, observed, stop)
        assert result.result(1)
    stop.set()
    with turns.compete("Nera", {"actor:other"}, turns.clock(), stop) as cancelled:
        assert cancelled is None
    assert not turns.pending and not turns.thinking


def test_no_promised_successor_when_higher_priority_thinker_never_submits():
    turns = FairSpeakingTurns()
    now = turns.clock()
    turns.missed("Nera", GROUP)
    turns.missed("Nera", GROUP)
    with turns.considering("Nera", GROUP, now):
        with ThreadPoolExecutor(1) as pool:
            assert pool.submit(contender, turns, "Cinder", GROUP, now, Event()).result(2)
    assert not turns.thinking and not turns.pending


@pytest.mark.parametrize("groups", [1, 3])
def test_six_simultaneous_claims_share_only_overlapping_listeners(groups):
    seats = list(CAST)
    turns = FairSpeakingTurns()
    start = Barrier(len(seats))

    def bid(i):
        group = {"actor:" + p for p in seats[i % groups :: groups]}
        now = turns.clock()
        with turns.considering(seats[i], group, now):
            start.wait(timeout=2)
            return contender(turns, seats[i], group, now, Event())

    with ThreadPoolExecutor(6) as pool:
        assert sum(pool.map(bid, range(6))) == groups
    assert not turns.thinking and not turns.pending
