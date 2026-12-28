"""Independent travel, private intent and delivery at the current turn."""

import json
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from threading import Event
from unittest.mock import Mock

import pytest

from kernel.lantern import company
from kernel.lantern.attention import Attention, independent_aside
from kernel.lantern.director import propose
from kernel.lantern.memory import accepted_trip
from tests.unit.kernel.test_lantern_independent_exchanges import together
from tests.unit.kernel.test_lantern_memory import road, seat, think
from tests.unit.kernel.test_lantern_navigation import client_reply
from tests.unit.kernel.test_lantern_road_dialogue import ASK, WORDS, answer, asked

pytestmark = pytest.mark.unit


def test_a_slow_thought_keeps_its_subject_while_two_steps_commit(monkeypatch):
    player = seat(travelling=True, trip_revision=None, revisit_exchange="Torren")
    started, release = Event(), Event()

    def pick(state, name, ctx, options, default, models):
        assert ctx["private_thought"]["to"] == "Torren"
        assert "mother" in ctx["private_thought"]["subjects"]
        assert "job" not in ctx
        started.set()
        assert release.wait(6)
        return "say", "Torren, my mother sang that song too."

    with ThreadPoolExecutor(1) as pool:
        gate = company.WalkingTable(pool)
        gate.attention["Lark"].interrupt(road(-2), {}, WORDS, {})
        try:
            for y in [-2, -1]:
                _, ops = think(monkeypatch, player, road(y), pick, gate=gate)
                assert started.wait(2)
                assert len(ops) == 1 and "text" not in ops[0]
        finally:
            release.set()
        gate.drafts["Lark"].future.result(timeout=2)
        oil, ops = think(monkeypatch, player, road(0), pick, gate=gate)
        assert oil["thought_spoken"] == 1 and oil["walking_spoken"] == 1
        assert len(ops) == 1 and ops[0]["turn"] == "at 0"
        assert not gate.attention["Lark"].pending and "revisit_exchange" not in player
        assert player["travelling"]


def test_failed_model_decision_preserves_unspent_attention(monkeypatch):
    player = seat()
    with ThreadPoolExecutor(1) as pool:
        gate = company.WalkingTable(pool)
        gate.attention["Lark"].interrupt(road(), {}, WORDS, {})
        oil, ops = think(monkeypatch, player, road(), Mock(side_effect=TimeoutError), gate=gate)
        assert not ops and oil["thought_offered"] == 1
        assert gate.attention["Lark"].pending[0].offers == 0

        def drop(state, name, ctx, options, default, models):
            return propose(
                client_reply(action="WAIT", text="", thought_choice="drop"), name, ctx, options, 4
            )

        oil, ops = think(monkeypatch, player, road(), drop, gate=gate)
        assert not ops and oil["thought_declined"] == 1
        assert not gate.attention["Lark"].pending


def context(**change):
    data = dict(job=dict(stage="safe"), likely_clear_at={"Torren": "normal"})
    data.update(change)
    return data


def test_failed_reply_retains_private_subject_until_a_new_voluntary_utterance(monkeypatch):
    player = seat()
    old = asked(-1)
    changed = dict(old, turn="new", speech_revision="different")
    with ThreadPoolExecutor(1) as pool:
        table = company.WalkingTable(pool)
        oil, _ = think(monkeypatch, player, old, answer(), gate=table, reject=changed)
        assert oil["thought_retained"] == 1 and "mother" not in json.dumps(player)
        assert "mother" not in json.dumps(oil)
        assert not table.attention["Nera"].pending
        assert not company.WalkingTable(pool).attention["Lark"].pending
        line = "Torren, my mother taught me as a child."
        pick = Mock(return_value=("say", line))
        oil, acts = think(monkeypatch, player, changed, pick, gate=table)
        scene = pick.call_args.args[2]
        cue = scene["private_thought"]
        assert cue["purpose"] == "reply" and cue["to"] == "Torren"
        assert "mother" in cue["subjects"] and WORDS not in str(scene)
        assert scene["question_for_you"] == ASK
        assert [op["text"] for op in acts] == [line]
        assert oil["thought_spoken"] == 1 and not table.attention["Lark"].pending
        assert player["answered"][-1]["you_said"] == line


@pytest.mark.parametrize("change", ["gone", "danger", "standoff", "question", "uncertain"])
def test_yield_attention_without_treating_the_topic_as_delivered(change):
    a = Attention()
    a.interrupt(road(), {}, WORDS, {})
    ctx = context()
    if change == "gone":
        ctx["likely_clear_at"] = {}
    elif change == "danger":
        ctx["danger"] = True
    elif change == "standoff":
        ctx["job"]["stage"] = "standoff"
    elif change == "question":
        ctx.update(asked_by="Nera", question_for_you="Lark, can you hear me?")
    else:
        ctx["likely_clear_at"]["Torren"] = "uncertain"
    assert not a.offer(ctx, {}) and "private_thought" not in ctx
    assert a.offer(context(), {})
    a.spoke(road(), {}, "Nera, I heard my mother sing.", {})
    assert a.pending


@pytest.mark.parametrize("drop", ["drop", "pass", "age", "owner", "offers"])
def test_silence_can_defer_but_intent_has_a_lifetime(drop, monkeypatch):
    clock = Mock(return_value=1)
    monkeypatch.setattr("kernel.lantern.attention.time", Mock(monotonic=clock))
    a = Attention()
    a.bind(dict(mind_owner=["table", "Lark", "entity", "branch"]))
    a.interrupt(road(), {}, WORDS, {})
    a.decide(a.offer(context(), {}), {}, "MOVE south", {})
    t = a.offer(context(), {})
    assert t and t.offers == 1
    if drop == "age":
        clock.return_value = 95
    elif drop == "owner":
        assert a.bind(dict(mind_owner=["table", "Lark", "entity", "trial"]))
    elif drop == "offers":
        a.decide(t, {}, "WAIT", {})
        a.decide(a.offer(context(), {}), {}, "WAIT", {})
    else:
        a.decide(t, dict(thought_choice=drop), "PASS" if drop == "pass" else "MOVE south", {})
    assert not a.offer(context(), {}) and not a.pending


def test_two_purposes_do_not_merge_and_a_completed_job_expires_orders():
    a = Attention()
    a.interrupt(road(), {}, WORDS, {})
    prior = road()
    prior["scene"]["escort"]["stage"] = "outbound"
    a.interrupt(prior, {}, "Nera, guard the road!", {})
    assert len(a.pending) == 2
    ctx = context(
        job=dict(stage="withdrawn", settled=True),
        likely_clear_at={"Nera": "normal", "Torren": "normal"},
    )
    assert a.offer(ctx, {}).listener == "Torren" and len(a.pending) == 1


@pytest.mark.parametrize("stage", ["crossing", "safe", "returning", "withdrawn"])
def test_settled_passage_is_not_a_permanent_ban_on_new_topics(stage):
    v = road()
    job = v["scene"]["escort"]
    job.update(stage=stage, mustering=False)
    a = Attention()
    a.interrupt(v, {}, "Torren, shall we meet beside the quay?", {})
    ctx = context(job=dict(job, settled="Negotiations are over"))
    oil = {}
    assert a.offer(ctx, oil) and oil["thought_after_settlement"] == 1
    ctx["job"]["mustering"] = True
    assert not a.offer(ctx, {})


def test_a_settled_toll_does_not_resurface_as_an_unfinished_thought():
    a = Attention()
    a.interrupt(road(), {}, "What are your terms?", {})
    assert not a.pending


@pytest.mark.parametrize(
    "other,expected",
    [
        ("Cinder, was the lute expensive?", True),
        ("Cinder, ambush!", False),
        ("Lark, how does the tune end?", False),
        ("Everyone, over here!", False),
    ],
)
def test_travel_can_ignore_only_proven_independent_speech(other, expected):
    a = Attention()
    before = together()
    player = seat(travelling=True, trip_revision=before["speech_revision"])
    a.observe_road(before, player)
    now = deepcopy(before)
    now["speech_revision"] = "changed"
    now["scene"]["heard_speech"].append(dict(speaker="Vesper", text=other))
    assert a.observe_road(now, player) is expected
    assert not a.observe_road(dict(now, speech_revision="unknown"), player)


def test_speaking_does_not_clear_an_authorized_trip_or_create_a_trip(monkeypatch):
    for active in [True, False]:
        v = asked(-1)
        player = seat(travelling=active, trip_revision=v["speech_revision"])
        accepted_trip(player, v, "GO quay")
        with ThreadPoolExecutor(1) as pool:
            gate = company.WalkingTable(pool)
            counts, ops = think(
                monkeypatch, player, v, Mock(return_value=("say", WORDS)), gate=gate
            )
            assert len(ops) == 1 and "destination" not in ops[0]
            assert bool(player.get("travelling")) == active
            assert bool(counts.get("trip_kept_through_speech")) == active


@pytest.mark.parametrize("mode", ["allow", "conditional", "tactical", "warning", "gone", "silent"])
def test_blocked_move_can_only_send_an_explicitly_independent_safe_aside(monkeypatch, mode):
    v = asked(-1)
    new = deepcopy(v)
    new["turn"] = "blocked"
    new["scene"]["surroundings"][1]["position"].update(x=5, y=0)
    if mode == "warning":
        new["scene"]["heard_speech"].append(dict(speaker="Torren", text="Stop!"))
    if mode == "gone":
        new["scene"]["surroundings"].pop()
    line = "Torren, guard the road!" if mode == "tactical" else WORDS
    player = seat()

    def pick(state, name, ctx, opts, default, models):
        client = client_reply(
            action="MOVE south",
            text=line if mode != "silent" else "",
            personal_to="Torren",
            speak_during_step=mode != "silent",
            also_if_blocked=mode != "conditional",
        )
        result = propose(client, name, ctx, opts, 9)
        assert (
            "also_if_blocked"
            in json.loads(client._chat.call_args.args[0])["response_format"]["json_schema"][
                "schema"
            ]["properties"]
        )
        assert independent_aside(v, ctx) == (mode not in ("silent", "tactical", "conditional"))
        return result

    api = Mock()
    observations = iter([v, new])

    def peer(key, op):
        if op["op"] == "observe":
            return next(observations)
        if "text" not in op:
            return dict(accepted=False, refreshed=new)
        assert op["turn"] == new["turn"]
        return dict(accepted=True, action=op["action"], turn=op["turn"])

    api.peer.side_effect = peer
    monkeypatch.setattr(company, "check_host", Mock())
    monkeypatch.setattr(company, "choose", pick)
    state = dict(
        phase="Escort",
        seats={"Lark": player},
        models={"Lark": "hosted"},
        turn=1,
        errors={},
        oil={"paid": False},
    )
    with ThreadPoolExecutor(1) as pool:
        company.company_turn(
            state,
            "Lark",
            api,
            Mock(),
            company.threading.Event(),
            Mock(),
            company.WalkingTable(pool),
        )
    lines = [c.args[1]["text"] for c in api.peer.call_args_list if "text" in c.args[1]]
    assert lines == ([WORDS] if mode == "allow" else [])
    assert bool(state["oil"].get("aside_without_step")) == (mode == "allow")
    assert "footprints" not in player
