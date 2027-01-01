"""Offline metrics, provenance checks and safe host-only replay."""

import pytest

from experiments.guild_replay import render, timeline
from experiments.guild_report import report

pytestmark = pytest.mark.unit


def sample():
    rows = []

    def record(kind, t, actor="A", **kw):
        rows.append(dict(kind=kind, at="2026-12-30T03:10:01+00:00", world=t, actor=actor, **kw))

    def speech(t, n, seq, word, event, reply=None):
        record(
            "action",
            t,
            n,
            fields=dict(text=word, volume="NORMAL"),
            target="room",
            event=event,
            operation=event,
            perceived={"B": ["SOUND"]},
            sequence=seq,
            reply=reply,
            due=t,
        )

    record("start", 0, routes={}, scenario="example", cast=["A", "B", "C"])
    meal = dict(kind="eat", op="start", seconds=20)
    record("action", 0, fields=meal, event="e", operation="e", perceived={})
    record("began", 1, sequence="x", reply=None, interrupt=False)
    speech(3, "A", "x", "Coffee?", "a")
    record("received", 4, "B", source="a", speaker="A", text="Coffee?")
    record("preparing", 5, "B", reason=["question"])
    record("proposal", 6, "B", call="p", action="interrupt")
    record("began", 6, "B", sequence="y", reply="a", call="p", interrupt=True)
    speech(7, "B", "y", "Yes!", "b", "a")
    record("finished", 7, "B", sequence="y", activity="speak")
    speech(10, "A", "x", "</script><script>alert()</script>", "c")
    record("finished", 10, sequence="x", activity="speak")
    record("close", 20, elapsed=80)
    record("verified", 20, replay=True, checkpoint=True, confirmed=4)
    return rows


def test_durations_gaps_and_exact_audience():
    rows = sample()
    r = report(rows)
    assert r["throughput"] == 0.25
    assert r["response_vs_source_end"] == [-4]
    assert r["preparation_after_hearing"] == r["preparation_to_start"] == [1]
    assert r["answered_by_link"] == r["overlap_seconds"] == 1
    assert r["concurrent_actor_seconds"] == 9
    assert sorted(r["speech_seconds"]) == [1, 9]
    assert sorted(r["active_speech_seconds"]) == [1, 9]
    game = timeline(rows)
    assert [x[4] for x in game["lines"] if x[-1] == "B"] == ["Coffee?"]
    assert all(x[-1] != "C" for x in game["lines"])
    html = render({"sample": game})
    assert "TRIAL 04" in html and "TRIAL 03" not in html
    assert html.count("</script>") == 1
    assert "\\u003c/script>" in html


@pytest.mark.parametrize("resumed,seconds", [(8, 1), (10, 1), (11, 0)])
def test_planning_is_never_negative_speech_or_overlap(resumed, seconds):
    rows = sample()
    rows[7].update(start=10)
    rows[8].update(world=11)
    rows[9].update(world=11)
    rows[8:8] = [
        dict(kind="paused", sequence="y", actor="B", world=7),
        dict(kind="resumed", sequence="y", actor="B", world=resumed),
    ]
    r = report(rows)
    assert sorted(r["active_speech_seconds"]) == [seconds, 9]
    assert r["overlap_seconds"] == 0 and r["response_vs_source_end"] == [0]
    assert r["response_gaps"] == [7]


def test_exclude_the_wait_when_a_speaker_resumes_their_sentence():
    rows = sample()
    rows.insert(5, dict(kind="paused", sequence="x", actor="A", world=4))
    rows.insert(10, dict(kind="resumed", sequence="x", actor="A", world=8))
    r = report(rows)
    assert sorted(r["speech_seconds"]) == [1, 9]
    assert sorted(r["active_speech_seconds"]) == [1, 5]
    assert r["overlap_seconds"] == 0


@pytest.mark.parametrize(
    "index,corruption",
    [
        (4, {"text": "Coffee? Milk?"}),
        (4, {"actor": "C"}),
        (4, {"world": 2}),
        (5, {"world": 3}),
        (3, {"due": 4}),
        (3, {"operation": "e"}),
        (-1, {"replay": False}),
        (-1, {"confirmed": 3}),
    ],
)
def test_no_replay_for_corrupt_evidence(index, corruption):
    damaged = sample()
    damaged[index].update(corruption)
    with pytest.raises(ValueError):
        timeline(damaged)
