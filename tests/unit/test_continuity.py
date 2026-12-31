"""Controlled resource, pause, agency and delivery tests. No inference endpoint."""

import time

import pytest

from domains.tabletop.continuity import Body, Intent
from experiments.guild_timeline import Mind, Voice, opportunity, playback, schedule_speed

pytestmark = pytest.mark.unit


def test_duration_is_simulated_not_delivery_latency():
    v = Voice(words=["word"] * 80, call="one", start=0, wpm=160)
    assert v.end(80) == 30
    assert v.end(80) / 0.25 == 120
    assert v.fragment(2, 8) is None
    assert v.fragment(3, 8)[1] == 8
    v.sent = 8
    v.suspend(3)
    assert v.fragment(120, 8) is None
    v.resume(123)
    assert v.end(80) == 150
    v.breaks = {9: 10}
    assert v.end(80) == 160
    assert Voice(words=["word"] * 1600, call="two", start=3, wpm=80).end(1600) == 1203


def test_concurrent_resources_interruption_and_hand_choice():
    b = Body().change(1, Intent(kind="hold", hand="left"))
    b = b.change(2, Intent(kind="drink", seconds=6))
    assert b.jobs["drink"].uses == ("right", "mouth")
    with pytest.raises(ValueError):
        b.change(3, Intent(kind="speak"))
    with pytest.raises(ValueError):
        b.change(3, Intent(kind="point", hand="left"))
    b = b.change(3, Intent(kind="drink", op="pause"))
    b = b.change(3, Intent(kind="speak", seconds=30))
    assert b.jobs["drink"].elapsed(32) == 1
    with pytest.raises(ValueError):
        b.change(32, Intent(kind="drink", op="resume"))
    b = b.change(33, Intent(kind="drink", op="resume"))
    assert set(b.current(38)) == {"hold:left"}
    assert not b.change(38, Intent(kind="hold", hand="left", op="cancel")).jobs
    b = Body().change(1, Intent(kind="study", seconds=20, recurring=True))
    assert b.visible(63)[0]["cycles"] == 3
    with pytest.raises(ValueError):
        b.change(63, Intent(kind="cook"))
    b = b.change(64, Intent(kind="listen", interruptible=False))
    with pytest.raises(ValueError):
        b.change(65, Intent(kind="listen", op="cancel"))


def test_priority_routine_and_individual_intelligence():
    m = Mind(routine=[Intent(kind="sleep"), Intent(kind="eat")], dialogue=["Good morning"])
    assert opportunity("principal", Body(), m, 0, {}) is None
    assert opportunity("routine", Body(), m, 0, {"eat": 4})["activity"]["kind"] == "eat"
    m.waiting = {"speech"}
    assert opportunity("authored", Body(), m, 0, {})["text"] == "Good morning"
    assert opportunity("generated", Body(), m, 0, {}) is None
    assert opportunity("hybrid", Body(), m, 0, {}) is None
    assert m.routine[0].kind == "sleep"


def test_inflight_events_honor_new_wake_condition():
    m = Mind(waiting={"finished", "speech", "question"}, remembered={"L1": "Wait!"})
    m.quiet(15, 900, "own time")
    assert not m.due(914) and m.remembered == {"L1": "Wait!"}
    assert m.due(915)
    m.waiting = {"speech", "question"}
    m.quiet(916, None, "question")
    assert m.waiting == {"question"} and m.due(916)


def test_silence_clock_and_scoped_playback():
    m = Mind(waiting=set())

    def pace(jobs, **kw):
        return schedule_speed(
            0.25, 8, [m], jobs, **dict(dict(pending=False, intervention=False, safe=True), **kw)
        )

    assert pace(["sleep"]) == 8
    assert pace(["sleep"], pending=True) == 0.25
    assert pace(["walk"], intervention=True) == 0.25
    assert pace(["sleep"], safe=False) == 0.25
    assert pace([]) == 0.25
    m.quiet(1, 90, "own time")
    m.notify("speech", 4)
    assert not m.due(90) and pace(["wait"]) == 0.25
    assert m.due(91)
    m.waiting.clear()
    m.questions["L2"] = "Why?"
    assert pace(["walk"]) == 0.25
    rows = [
        dict(kind="received", world=3, actor="A", text="open"),
        dict(kind="received", world=4, actor="B", text="hidden"),
        dict(kind="action", world=3, actor="B", text="private"),
    ]
    assert list(playback(rows, 0.25, "A")) == [dict(rows[0], play_at=12)]


def test_ending_a_conversation_does_not_prevent_other_work():
    m = Mind(waiting=set(), closed=True)
    m.notify("speech", 3)
    assert not m.due(4)
    m.notify("finished", 5)
    assert m.due(5) and m.waiting == {"finished"}
    assert Mind(waiting=set(), closed=True, deadline=100).due(100)


@pytest.mark.parametrize("size", [10, 100, 1000])
def test_independent_population_progress_without_model_polling(size):
    bodies = [
        Body().change(0, Intent(kind="craft" if i % 2 else "eat", seconds=120)) for i in range(size)
    ]
    minds = [Mind(waiting=set()) for _ in bodies]
    minds[0].notify("question", 1)
    start = time.perf_counter()
    for now in range(1, 16):
        assert sum(m.due(now) for m in minds) == 1
        assert all(b.visible(now)[0]["elapsed"] == now for b in bodies)
    print("population", size, "activity samples", size * 15, "elapsed", time.perf_counter() - start)
