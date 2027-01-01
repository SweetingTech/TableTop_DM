"""Injected requests exercise scheduling only. No paid calls or live cast scripts."""

import json
import threading

import pytest

from domains.tabletop.continuity import MENU, Intent
from experiments.guild_budget import Budget
from experiments.guild_cast import Role
from experiments.guild_intentions import Journal, Recollection, moment
from experiments.guild_thinking import Bucket, Decisions
from experiments.guild_watch import snapshot
from tests.unit.test_guild_continuous import advance, controlled, decide, seat_ready
from tests.unit.test_guild_table import grant as grant
from tests.unit.test_guild_table import table as table

pytestmark = pytest.mark.unit


def test_budget_unknowns_and_concurrent_tables(tmp_path):
    path = tmp_path / "test.sqlite"
    prices = {"one": {"prompt": 0.00001, "completion": 0.00001}}
    a, b = Budget(path, 0.02, prices), Budget(path, 0.02, prices)
    assert a.reserve("a", "one", "", {}, 100)
    a.settle("a", None)
    assert not b.reserve("b", "one", "", {}, 100)
    a.settle("a", 0.001)
    assert b.reserve("b", "one", "", {}, 100)
    with pytest.raises(ValueError, match="mismatch"):
        Budget(path, 0.04, prices)


@pytest.mark.parametrize(
    "bad",
    [
        {},
        {"prompt": 0},
        {"prompt": -1, "completion": 0},
        {"prompt": "nan", "completion": 0},
        {"prompt": 0, "completion": None},
    ],
)
def test_missing_rate_uses_assigned_backup_while_free_routes_are_valid(tmp_path, bad):
    prices = {"bad": bad, "free": {"prompt": "0", "completion": 0}}
    guard = Budget(tmp_path / "test.sqlite", 1, prices)
    log = []

    def send(model, system, data, limit, row):
        assert guard.reserve(row["call"], model, system, data, limit)
        assert model == "free"
        return '{"action":"listen"}'

    role = Role("A", ("bad", "free"), set(prices), log.append, send=send)
    result = role.decide(
        "", lambda compact: {}, lambda choice: True, None, lambda: True, lambda: False
    )
    assert result[0]["action"] == "listen"
    assert [r["model"] for r in log if r["kind"] == "call"] == ["bad", "free"]
    assert log[0]["status"] in {"invalid pricing", "missing pricing"}


def test_per_route_rate_is_independent_of_people():
    now = [1.0]
    a = Bucket(60, 2, lambda: now[0])
    b = Bucket(60, 1, lambda: now[0])
    assert [a.reserve() for _ in range(4)] == [0, 0, 1, 2]
    assert b.reserve() == 0
    now[0] += 3
    assert a.reserve() == 0


def test_watch_ignores_private_data_and_incomplete_tail(tmp_path):
    path = tmp_path / "ledger.jsonl"
    rows = [
        dict(kind="start"),
        dict(kind="preparing", actor="Red"),
        dict(kind="bond", text="private marker"),
        dict(kind="deferred", actor="Blue"),
        dict(kind="action", actor="Blue", fields={"text": "hello"}, world=2),
    ]
    path.write_text("".join(json.dumps(r) + "\n" for r in rows) + '{"broken":')
    assert snapshot(path) == dict(
        time=2, lines=[[2, "Blue", "hello", True]], thinking=["Red"], state="Live"
    )


def test_paused_voice_walk_then_second_draft_has_an_opportunity_without_a_loop(table, tmp_path):
    t = controlled(table, tmp_path)
    m = t.minds["Red"]
    decide(t, "Red", action="say", text="First private thought.")
    t.suspend("Red", "unavailable")
    decide(t, "Red", action="move", direction="west", steps=5)
    for _ in range(5):
        seat_ready(t, "Red")
        t.body_tick("Red")
        advance(t, 4)
    assert not m.route and m.voice.pause_at is not None
    m.waiting.clear()
    decide(t, "Red", action="say", text="Second private thought.")
    assert m.due(t.now) and m.waiting == {"weigh drafts"}
    assert len(t.observe("Red").context["intentions"]) == 2
    m.waiting.clear()
    decide(t, "Red", action="say", text="Third private thought.")
    assert not m.due(t.now)
    assert not m.voice.sent and "private thought" not in (tmp_path / "ledger.jsonl").read_text()
    decide(t, "Red", action="drop", intent="T1")
    assert not m.voice and m.journal.items["T2"].open


@pytest.mark.parametrize("self_wake", [False, True])
def test_model_can_decline_after_light_appraisal_and_initiate_later(table, tmp_path, self_wake):
    t = controlled(table, tmp_path)
    t.aux_due.clear()
    for m in t.minds.values():
        m.waiting.clear()
    phases = []

    def reply(model, system, data, limit, call):
        phases.append(call["phase"])
        if call["phase"] == "appraisal":
            return json.dumps(
                dict(
                    addressed=False,
                    relevant=False,
                    urge=0.1,
                    threshold=0.6,
                    action="listen",
                    seconds=15 if self_wake else None,
                    intent="listen",
                )
            )
        return '{"action":"do","activity":{"kind":"read","seconds":20}}'

    t.roles["Blue"].send = reply
    t.commit(
        "Red",
        table.seats["Red"].view(),
        "Say assert in a normal voice",
        "question",
        text="Did it rain?",
        first=True,
        final=True,
        sequence="one",
    )
    with Decisions() as pool:
        t.pulse(pool)
    t.collect()
    assert phases == ["appraisal"] and t.minds["Blue"].silence
    assert t.minds["Blue"].remembered and not t.minds["Absent"].remembered
    if self_wake:
        advance(t, 14)
        assert not t.minds["Blue"].due(t.now)
        advance(t, 1)
    else:
        t.stimulus("Blue", "gesture")
    with Decisions() as pool:
        t.pulse(pool)
    t.collect()
    t.body_tick("Blue")
    assert phases == ["appraisal", "decision"] and "read" in t.body("Blue").jobs


def test_planned_start_rechecks_words_during_wait_and_never_backdates(table, tmp_path):
    t = controlled(table, tmp_path)

    def say(words):
        seat_ready(t, "Red")
        t.commit(
            "Red",
            table.seats["Red"].view(),
            "Say assert in a normal voice",
            "a",
            text=words,
            first=True,
            final=True,
            sequence=words,
        )

    say("Where is the key?")
    decide(t, "Blue", action="say", reply="L1", text="Try the lock.", planning_seconds=15)
    m = t.minds["Blue"]
    start = t.now
    advance(t, 4)
    t.body_tick("Blue")
    assert m.voice.start == start + 15 and not m.voice.sent
    say("Found it!")
    advance(t, 11)
    t.body_tick("Blue")
    assert m.voice.pause_at == t.now
    assert "Found it!" in str(t.observe("Blue").context)
    decide(t, "Blue", action="replace", text="Good!", planning_seconds=0, relevance="changed")
    assert m.voice.start == t.now
    advance(t, 1)
    t.body_tick("Blue")
    seat_ready(t, "Red")
    view = t.observe("Red").context
    assert "Good!" in str(view) and "Try the lock." not in str(view)
    assert "Try the lock." not in (tmp_path / "ledger.jsonl").read_text()


@pytest.mark.parametrize("seconds", [15, 900, 6 * 3600, 2 * 86400])
def test_relevance_and_commitment_are_independent_of_age(seconds):
    history = Journal()
    then = moment(4, {"Blue"}, (1, 0), {"Offer": "bread"}, history)
    key = history.add(
        Recollection(original="Who has the key?", target="Blue", when=then, category="idea")
    )
    history.observe(8, "heard", "L2")
    now = moment(4 + seconds, {"Green"}, (2, 1), {}, history)
    heard = {"L2": "Green I found it."}
    view = history.context(now, heard, "")
    thought = view["intentions"][key]
    assert thought["age_seconds"] == seconds and thought["left"] == ["Blue"]
    assert thought["joined"] == ["Green"] and thought["prior_options"] == ("Offer",)
    assert heard["L2"] in str(view["intervening"])
    item = history.items[key]
    assert item.commitment == "undecided" and item.relevance == "open"
    item.assess(now.at, "drop", "settled")
    assert key in history.context(now, heard, "")["past_intentions"]
    item.assess(now.at + 1, "revise", "changed", "Is the key still here?")
    assert item.open and item.memory.original == "Who has the key?"
    assert item.revision == "Is the key still here?"


@pytest.mark.parametrize("table", [{"listeners": n} for n in (2, 8, 16)], indirect=True)
def test_every_listener_starts_before_any_answer_and_fastest_can_answer(table, tmp_path):
    t = controlled(table, tmp_path)
    t.aux_due.clear()
    for m in t.minds.values():
        m.waiting.clear()
    names = list(t.minds)[1:]
    fast = names[-1]
    slow = names[0]
    gates = {n: threading.Event() for n in names}
    started = {n: threading.Event() for n in names}
    calls = []

    def role(name):
        def answer(model, system, payload, *args):
            assert "Who has it?" in str(payload["scene"]["heard_speech"])
            if "Privately appraise" in system:
                return json.dumps(
                    dict(
                        addressed=True,
                        relevant=True,
                        urge=1,
                        threshold=0.7,
                        action="explore",
                        intent="consider",
                    )
                )
            calls.append(name)
            started[name].set()
            assert gates[name].wait(30)
            if name == fast:
                return '{"action":"say","planning_seconds":0,"reply":"L1","text":"I do."}'
            if name == slow:
                return '{"action":"say","reply":"L1","text":"Private draft."}'
            return '{"action":"listen"}'

        return answer

    for n in names:
        t.roles[n].send = role(n)
    t.commit(
        "Red",
        table.seats["Red"].view(),
        "Say assert in a normal voice",
        "question",
        text="Who has it?",
        first=True,
        final=True,
        sequence="one",
    )
    with Decisions() as pool:
        try:
            assert pool.active == 0
            t.pulse(pool)
            assert set(t.pending) == set(names)
            assert all(e.wait(3) for e in started.values())
            assert pool.active == len(names)
            t.pulse(pool)
            assert len(calls) == len(names)
            gates[fast].set()
            t.pending[fast].result(timeout=3)
            t.collect()
            assert t.minds[fast].voice and not t.pending[slow].done()
            advance(t, 1)
            t.body_tick(fast)
            assert len(t.events) == 2
            assert not t.pending[slow].done()
            gates[slow].set()
            t.pending[slow].result(timeout=3)
            t.collect()
            v = t.observe(slow).context
            assert v["intentions"]["T1"]["original"] == "Private draft."
            assert "I do." in str(v["intervening"])
            assert "reconsider" in v["why"] and not t.minds[slow].voice
            decide(t, slow, action="drop", intent="T1", relevance="settled", answered="L1")
            assert not t.minds[slow].questions
            assert not t.minds[slow].journal.items["T1"].open
            assert "Private draft." not in (tmp_path / "ledger.jsonl").read_text()
            seat_ready(t, "Red")
            assert "Private draft." not in str(t.observe("Red").context)
        finally:
            for event in gates.values():
                event.set()
    assert pool.active == 0 and pool.peak == len(names)


def test_own_time_work_and_voluntary_return(table, tmp_path):
    t = controlled(table, tmp_path)
    t.aux_due.clear()
    for m in t.minds.values():
        m.waiting.clear()
    t.commit(
        "Blue", table.seats["Blue"].view(), MENU, "cook", activity=Intent(kind="cook", seconds=120)
    )
    decide(t, "Blue", action="hold", thought="Ask about the bread", seconds=15, wake="own time")
    t.commit(
        "Red",
        table.seats["Red"].view(),
        "Say assert in a normal voice",
        "report",
        text="The bread is done.",
        first=True,
        final=True,
        sequence="oven",
    )
    advance(t, 14)
    m = t.minds["Blue"]
    assert not m.due(t.now)
    assert t.body("Blue").visible(t.now)[0]["elapsed"] == 14
    advance(t, 1)
    assert m.due(t.now)
    v = t.observe("Blue").context
    assert "bread is done" in str(v["intervening"])
    assert v["intentions"]["T1"]["age_seconds"] == 15
    assert "cook" not in v["available"]
    decide(t, "Blue", action="drop", intent="T1", relevance="settled")
    assert not m.voice
    decide(t, "Blue", action="inspect", intent="T1")
    assert t.observe("Blue").context["intentions"]["T1"]["original"] == "Ask about the bread"
    decide(t, "Blue", action="say", intent="T1", text="Was there any left?", relevance="changed")
    advance(t, 2)
    t.body_tick("Blue")
    assert m.journal.items["T1"].commitment == "expressed"
    seat_ready(t, "Red")
    assert "Was there any left?" in str(t.observe("Red").context)


@pytest.mark.parametrize("queued", [False, True])
def test_due_voice_cannot_count_on_a_later_release(table, tmp_path, queued):
    t = controlled(table, tmp_path)
    m = t.minds["Red"]
    t.commit("Red", table.seats["Red"].view(), MENU, "drink", activity=Intent(kind="drink"))
    decide(t, "Red", action="say", text="Later.", planning_seconds=5)
    advance(t, 5)
    assert m.voice.start <= t.now
    release = Intent(kind="drink", op="finish")
    if queued:
        t.queue_work("Red", release, "prior")
    decide(t, "Red", action="listen", wake="finished", activity=None if queued else release)
    assert not m.silence and "No active work will finish" in m.blocked
    t.body_tick("Red")
    assert m.voice.pause_at is not None and m.due(t.now)


def test_lost_completion_source_invites_a_single_new_decision(table, tmp_path):
    t = controlled(table, tmp_path)
    m = t.minds["Red"]
    m.waiting.clear()
    decide(t, "Red", action="say", text="Later.", planning_seconds=5)
    decide(t, "Red", action="listen", wake="finished")
    t.check_completion_wait("Red")
    assert m.silence and not m.waiting
    t.suspend("Red", "unavailable")
    t.check_completion_wait("Red")
    t.check_completion_wait("Red")
    assert m.due(t.now) and m.waiting == {"completion unavailable"}
    assert m.voice.pause_at is not None and not m.voice.sent
    assert (tmp_path / "ledger.jsonl").read_text().count('"wake_changed"') == 1


@pytest.mark.parametrize("blocker", ["drink", "sit"])
@pytest.mark.parametrize("queued", [False, True])
def test_completion_wake_checks_projected_resources(table, tmp_path, blocker, queued):
    t = controlled(table, tmp_path)
    m = t.minds["Red"]
    if blocker == "drink":
        decide(t, "Red", action="say", text="Later.", planning_seconds=5)
        assert m.voice.start > t.now
    else:
        decide(t, "Red", action="move", direction="west", steps=3)
        assert m.route
    job = Intent(kind=blocker)
    if queued:
        t.queue_work("Red", job, "prior")
    decide(t, "Red", action="listen", wake="finished", activity=None if queued else job)
    assert not m.silence and "No active work will finish" in m.blocked
    assert ("Red" in t.queued) == queued
    if not queued:
        decide(t, "Red", action="listen", wake="finished", activity=Intent(kind="watch"))
        assert m.silence and m.trigger == "finished"


@pytest.mark.parametrize("action", ["postpone", "revise"])
def test_pausing_last_work_cannot_supply_own_completion_wake(table, tmp_path, action):
    t = controlled(table, tmp_path)
    m = t.minds["Red"]
    decide(t, "Red", action="say", text="I was still explaining.")
    decide(t, "Red", action="pause")
    key = m.voice.intention
    assert key
    decide(t, "Red", action="resume", intent=key)
    params = dict(action=action, intent=key, wake="finished")
    if action == "revise":
        params["thought"] = "Let me put this another way."
    decide(t, "Red", **params)
    assert m.voice.pause_at is None and not m.silence
    assert "No active work will finish" in m.blocked
    decide(t, "Red", **params, activity=Intent(kind="watch", seconds=5))
    assert m.voice.pause_at is not None and m.silence
    t.body_tick("Red")
    advance(t, 5)
    t.body_tick("Red")
    assert m.due(t.now) and "finished" in m.waiting


def test_invalid_finished_is_not_silence_and_retry_needs_a_change(table, tmp_path):
    t = controlled(table, tmp_path)
    m = t.minds["Blue"]
    m.waiting.clear()
    for i in (1, 2):
        decide(t, "Blue", action="listen", wake="finished")
        assert not m.silence and bool(m.waiting) == (i == 1)
        m.waiting.clear()
    t.stimulus("Blue", "question")
    assert m.due(t.now)
    rows = [json.loads(x) for x in (tmp_path / "ledger.jsonl").read_text().splitlines()]
    assert [r["repeated"] for r in rows if r["kind"] == "discarded"] == [False, True]
