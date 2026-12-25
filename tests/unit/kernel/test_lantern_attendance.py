"""The host can wait for a journey without sharing its private progress with a player."""

import json
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from dataclasses import replace
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest

from cognition.outing import Site, Traveller
from kernel.lantern import company, travel
from kernel.lantern.attendance import attendance
from kernel.lantern.coordination import escort_plan, obsolete_draft
from kernel.lantern.game import EAST, QUAY, ROYAL, SITES
from tests.unit.kernel.test_lantern_memory import SOUTH, road, seat, think
from tests.unit.kernel.test_lantern_walk_and_talk import WORDS, moving_choice

pytestmark = pytest.mark.unit


def test_count_only_current_sight_not_voices_or_old_positions():
    v = road(4)
    scene = v["scene"]
    scene["heard_speech"] = [dict(speaker="Vesper", text="We're all together!")]
    own, torren = scene["surroundings"]
    here = own["position"]
    scene["surroundings"].extend(
        [
            dict(reference="one", name="Cinder", position=here, status="DEFEATED"),
            dict(reference="two", name="Nera", position=dict(here, z=3)),
            dict(reference="three", name="Serev", position=dict(here, area="hill")),
            dict(reference="four", name="Vesper", position=here, landmark=True),
        ]
    )
    ctx = escort_plan(v, seat(), "Lark", True)[0]
    assert ctx["attendance"] == dict(
        around="traveller",
        within_group=["Lark"],
        visible_outside=["Torren"],
        unconfirmed_count=4,
        all_six_confirmed=False,
    )
    scene["surroundings"].append(dict(torren, reference="other", position=here))
    assert attendance(v)["unconfirmed_count"] == 5
    del scene["escort"]["traveller_here"]
    assert attendance(v)["around"] == "you"
    assert not attendance(v)["all_six_confirmed"]


@pytest.mark.parametrize(
    "line",
    [
        "Glad everyone's here at Wardens' Quay safe.",
        "We've all made it. Good work.",
        "At last! We're all here",
        "Nera is here.",
        "Torren's with us!",
        "We are all together here now—shall I announce the route?",
        "Everyone's here, should we head out?",
    ],
)
def test_claim_needs_visible_support(line):
    assert obsolete_draft(road(4), line)


@pytest.mark.parametrize(
    "line",
    [
        "I heard we're all here.",
        "If we're all here, let's go.",
        "I hope everyone is here.",
        "Everyone's here?",
        "We're all here, right?",
        "If we're all here, shall we head out?",
        "Torren was here last night.",
        "Once we are all together we can rest.",
    ],
)
def test_questions_reports_and_hypotheses_remain_available(line):
    assert not obsolete_draft(road(4), line)


@pytest.mark.parametrize("stage,place,radius", [("crossing", EAST, 2), ("safe", QUAY, 1)])
def test_best_distance_extends_only_the_active_journey(stage, place, radius):
    x, y = SITES[place]
    p = Traveller(uuid4(), "Lark", Site("road", x, y - 8), 10)
    guest = Traveller(uuid4(), ROYAL, Site("road", x, y), 10)
    scene = SimpleNamespace(
        convoy=SimpleNamespace(stage=stage, members=lambda deed: [p.entity]),
        players={ROYAL: guest, p.name: p},
    )
    state = dict(oil={})

    def check(elapsed, distance):
        scene.players[p.name] = replace(p, position=Site("road", x, y - distance))
        return travel.wait_for_company(state, scene, place, radius, elapsed, 10)

    assert check(10, 8) == (False, True)
    assert check(90, 6) == (False, True)
    state = json.loads(json.dumps(state))
    assert check(110, 6) == (False, True)
    assert check(155, 4) == (False, True)
    saved = deepcopy(state)
    assert check(202, radius) == (True, False)
    state = saved
    assert check(232, 5) == (False, True)
    assert check(245, 4) == (False, False)
    assert guest.position == Site("road", x, y)


@pytest.mark.parametrize("speak", [True, False])
def test_occupied_discussion_allows_an_explicit_remark_on_a_real_step(monkeypatch, speak):
    player = seat()

    def pick(state, name, ctx, opts, default, models):
        assert "say" not in opts and ctx["step_only_voice"]
        return moving_choice(flag=speak)(state, name, ctx, opts, default, models)

    with ThreadPoolExecutor(1) as pool:
        gate = company.WalkingTable(pool)
        with gate.discussion({"Lark", "Torren"}, Event()):
            counts, acts = think(monkeypatch, player, road(-1), pick, gate=gate)
            assert counts["parallel_step_offers"] == 1
            assert len(acts) == 1 and acts[0]["action"] == SOUTH and "text" not in acts[0]
            assert bool(gate.remarks) is speak
            if speak:
                _, acts = think(
                    monkeypatch, player, road(0), Mock(side_effect=AssertionError), gate=gate
                )
                assert len(acts) == 1 and acts[0]["text"] == WORDS


def test_stale_remark_gets_a_fresh_choice_without_replaying_it(monkeypatch):
    player = seat()
    with ThreadPoolExecutor(1) as pool:
        gate = company.WalkingTable(pool)
        think(monkeypatch, player, road(-1), moving_choice(), gate=gate)
        gate.remarks["Lark"].expires = 0
        fresh = Mock(return_value=("WAIT", ""))
        counts, acts = think(monkeypatch, player, road(0), fresh, gate=gate)
        assert counts["walking_changed"] == 1 and counts["speech_reoffered"] == 1
        fresh.assert_called_once()
        ctx = fresh.call_args.args[2]
        assert ctx["wanted_to_address"] == "Torren"
        assert WORDS not in json.dumps(ctx)
        assert not acts and not gate.remarks


def test_interrupted_address_can_be_reconsidered_on_a_busy_step(monkeypatch):
    player = seat(revisit_exchange="Torren")

    def pick(state, name, ctx, opts, default, models):
        assert "say" not in opts and ctx["wanted_to_address"] == "Torren"
        return moving_choice()(state, name, ctx, opts, default, models)

    with ThreadPoolExecutor(1) as pool:
        gate = company.WalkingTable(pool)
        with gate.discussion({"Lark", "Torren"}, Event()):
            counts, acts = think(monkeypatch, player, road(-1), pick, gate=gate)
        assert counts["step_speech_reconsidered"] == 1
        assert "speech_reconsidered_silent" not in counts
        assert len(acts) == 1 and "text" not in acts[0]
        assert "revisit_exchange" not in player
        counts, acts = think(
            monkeypatch, player, road(0), Mock(side_effect=AssertionError), gate=gate
        )
        assert counts["step_speech_committed"] == 1 and acts[0]["text"] == WORDS
