"""Exercise conversation pacing with real command receipts and a controlled wall clock."""

from datetime import timedelta

import pytest

from domains.tabletop.world_time import read_clock
from kernel.world_runner import WorldRunner
from tests.unit.kernel.test_world_time import NOW, advance, configure, reference, send
from tests.unit.tabletop.test_campaign_story import adventure, install

pytestmark = pytest.mark.unit


def clock(app, ids):
    return read_clock(app.states.get(ids["branch_id"]))


def speak(app, ids, line, key="line"):
    return send(
        app,
        ids,
        "tabletop.dialogue.speak",
        {"text": line},
        key,
        embodied_entity_id=ids["hero_id"],
    )


def tick(app, ids, wall):
    assert WorldRunner(lambda: app).run_once(NOW + timedelta(seconds=wall)) == 1
    return clock(app, ids)


def test_calibration_for_whole_line_delivery():
    # Only anonymous word counts and receipt gaps. No private transcript text.
    intervals = (
        (21, 26.741),
        (36, 13.880),
        (13, 2.260),
        (27, 9.107),
        (22, 3.497),
        (21, 2.127),
        (15, 3.193),
        (29, 36.163),
        (11, 8.576),
    )

    def fit(speed, wpm):
        return sum(wall * speed <= words * 60 / wpm + 0.2 for words, wall in intervals)

    assert [fit(speed, 160) for speed in (1, 0.5, 0.25)] == [5, 7, 9]
    assert all(fit(0.25, wpm) == len(intervals) for wpm in (140, 160, 180))
    for words, wall in intervals:
        app, ids = reference()
        configure(app, ids, paused=False, adaptive=True)
        speak(app, ids, "word " * words)
        assert clock(app, ids).conversation_until * 4 >= wall


def test_partial_ticks_overlap_and_exact_replay():
    app, ids = reference()
    configure(app, ids, paused=False, adaptive=True, seconds_per_tick=30)
    assert tick(app, ids, 1).seconds == 30
    with pytest.raises(ValueError):
        speak(app, ids, " ", "rejected")
    assert clock(app, ids).conversation_until == 0
    first = speak(app, ids, "Look both ways.")
    assert clock(app, ids).conversation_until == 32
    assert tick(app, ids, 2).conversation_ticks == 1
    speak(app, ids, "How far to the bridge?", "overlap")
    assert clock(app, ids).conversation_until == 33
    assert [tick(app, ids, t).seconds for t in range(3, 10)] == [30, 30, 31, 31, 31, 31, 32]
    assert speak(app, ids, "Look both ways.").state_hash == first.state_hash
    assert clock(app, ids).conversation_until == 33
    assert [tick(app, ids, t).seconds for t in range(10, 15)] == [32, 32, 32, 33, 63]
    assert not clock(app, ids).conversation_until
    assert app.replay(ids["branch_id"]).state_hash == app.states.get(ids["branch_id"]).state_hash


@pytest.mark.parametrize("policy", ["CATCH_UP", "FREEZE"])
def test_poll_jitter_does_not_accumulate_or_cause_a_burst(policy):
    app, ids = reference()
    configure(app, ids, paused=False, adaptive=True, offline_policy=policy)
    speak(app, ids, "One moment please.")
    for wall in range(1, 5):
        current = tick(app, ids, wall + 0.24)
        assert current.next_due == NOW + timedelta(seconds=wall + 1)
    assert current.seconds == 1
    assert tick(app, ids, 6).next_due == NOW + timedelta(seconds=7)
    assert WorldRunner(lambda: app).run_once(NOW + timedelta(seconds=6)) == 0


def test_bounded_speech_pause_resume_no_burst_or_missed_stop():
    app, ids = reference()
    settings = dict(adaptive=True, seconds_per_tick=60, offline_policy="CATCH_UP", until_seconds=1)
    configure(app, ids, paused=False, **settings)
    speak(app, ids, "listen " * 100)
    assert clock(app, ids).conversation_until == 12
    assert tick(app, ids, 999).conversation_ticks == 1
    assert WorldRunner(lambda: app).run_once(NOW + timedelta(seconds=999)) == 0
    configure(app, ids, paused=True, **settings)
    assert WorldRunner(lambda: app).run_once(NOW + timedelta(days=1)) == 0
    configure(app, ids, paused=False, **settings)
    assert [tick(app, ids, t).seconds for t in (1, 2, 3)] == [0, 0, 1]
    assert clock(app, ids).paused
    advance(app, ids, 5)
    assert clock(app, ids).conversation_until == 0


def test_fixed_clock_and_explicit_opt_out():
    app, ids = reference()
    configure(app, ids, paused=False, seconds_per_tick=7)
    speak(app, ids, "Wait.")
    assert "adaptive" not in clock(app, ids).model_dump()
    assert tick(app, ids, 1).seconds == 7
    configure(app, ids, paused=False, adaptive=True)
    speak(app, ids, "Still there?", "second")
    assert tick(app, ids, 2).conversation_ticks == 1
    configure(app, ids, paused=False, adaptive=False, seconds_per_tick=3)
    assert not clock(app, ids).conversation_until and not clock(app, ids).conversation_ticks
    assert tick(app, ids, 3).seconds == 10


def test_walking_and_talking_can_hit_an_arrival_during_a_partial_second():
    app, ids = reference()
    target = {"entity_id": str(ids["hero_id"]), "zone_id": "world", "point": {"x": 3, "y": 3}}
    configure(app, ids, paused=False, adaptive=True, until_arrival=target)
    speak(app, ids, "Here we go.")
    send(
        app,
        ids,
        "tabletop.spatial.move",
        {"dx": 1, "dy": 0},
        "move",
        embodied_entity_id=ids["hero_id"],
    )
    arrived = tick(app, ids, 1)
    assert arrived.paused and arrived.arrived_at == arrived.seconds == 0


def test_initiative_has_priority_over_speech_and_catch_up():
    app, ids = reference()
    configure(app, ids, paused=False, adaptive=True, seconds_per_tick=60, offline_policy="CATCH_UP")
    speak(app, ids, "We are almost there.")
    assert tick(app, ids, 1).seconds == 0
    bodies = app.states.get(ids["branch_id"]).projections["tabletop.entities"]
    send(app, ids, "tabletop.encounter.start", {"participants": list(bodies)[:2]}, "fight", seed=3)
    assert tick(app, ids, 100).seconds == 1
    speak(app, ids, "Duck!", "combat")
    assert not clock(app, ids).conversation_until and not clock(app, ids).conversation_ticks
    assert tick(app, ids, 101).seconds == 2


def test_fast_idle_lands_on_events_and_leaves_an_offer_open():
    app, ids = reference()
    world, story = adventure(str(ids["hero_id"]))
    install(app, ids, world, story)
    configure(
        app, ids, paused=False, adaptive=True, seconds_per_tick=120, offline_policy="CATCH_UP"
    )
    assert [tick(app, ids, t).seconds for t in (500, 501, 502)] == [5, 8, 9]
    assert WorldRunner(lambda: app).run_once(NOW + timedelta(seconds=502)) == 0
    # No choice is made for the character. Allow acceleration after the initial
    # observation window, with one final paced second before the deadline.
    for t in range(503, 514):
        tick(app, ids, t)
    assert [tick(app, ids, t).seconds for t in (514, 515, 516)] == [21, 24, 25]


def test_immediate_story_opening_is_not_skipped_by_fast_idle():
    app, ids = reference()
    world, story = adventure(str(ids["hero_id"]))
    clue = story["set_pieces"][1]
    clue.update(opens_seconds=0, prerequisites=[])
    story["set_pieces"] = [clue]
    install(app, ids, world, story)
    configure(app, ids, paused=False, adaptive=True, seconds_per_tick=120)
    assert [tick(app, ids, t).seconds for t in (1, 2)] == [1, 2]
