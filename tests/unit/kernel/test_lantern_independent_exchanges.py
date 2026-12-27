"""Live controller boundaries, using the same masked inputs as the Lab probes."""

from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest

from cognition.outing import Site
from kernel.lantern import company, travel
from kernel.lantern.coordination import escort_plan
from kernel.lantern.game import CAPTAIN, ROYAL
from tests.unit.kernel.test_lantern_memory import road, seat, think
from tests.unit.kernel.test_lantern_road_dialogue import ASK, WORDS, asked

pytestmark = pytest.mark.unit


def together():
    v = asked(0)
    v["scene"]["escort"]["stage"] = "crossing"
    for name, x, y in [("Vesper", 4, 0), ("Cinder", 6, 1)]:
        v["scene"]["surroundings"].append(
            dict(name=name, reference=name, position=dict(area="road", x=x, y=y))
        )
    return v


def test_two_independent_pairs_can_choose_and_keep_their_own_reply():
    old = together()
    now = deepcopy(old)
    now.update(turn="two", speech_revision="new")
    now["scene"]["heard_speech"].append(
        dict(speaker="Vesper", text="Cinder, know any honest smiths around here?")
    )
    audience = {"Lark", "Torren", "Vesper", "Cinder"}
    ctx = dict(
        job=old["scene"]["escort"],
        likely_clear_at=dict.fromkeys(audience, "normal"),
        asked_by="Torren",
        question_for_you=ASK,
    )
    first = company.discussion_partners("Lark", audience, ctx)
    other = company.discussion_partners("Vesper", audience, dict(ctx, asked_by="Cinder"))
    assert first == {"Lark", "Torren"} and other == {"Vesper", "Cinder"}
    assert company.review_choice(old, now, "say", WORDS, reply_to="Torren")[0] == "say"
    assert company.review_choice(old, now, "say", "My mother taught me.", reply_to="Torren")[0]
    assert company.review_choice(old, now, "MOVE south")[0]
    assert not company.review_choice(old, now, "say", "I agree.")[0]
    assert (
        company.review_choice(old, now, "Escort · Shield the traveller at close range")[0] is None
    )


@pytest.mark.parametrize(
    "speaker,text",
    [
        ("Unknown", "Cinder, I loved that tune."),
        ("Torren", "Cinder, how are you?"),
        ("Vesper", "Torren, what happened?"),
        ("Vesper", "Cinder, watch out for the trap."),
        ("Vesper", "Cinder, can Lark play something?"),
        ("Vesper", "Someone is following us."),
        ("Vesper", "Lark, do you know the way?"),
    ],
)
def test_material_interruptions_still_require_a_new_decision(speaker, text):
    old = together()
    now = deepcopy(old)
    now.update(turn="two", speech_revision="two")
    now["scene"]["heard_speech"].append(dict(speaker=speaker, text=text))
    assert company.review_choice(old, now, "say", WORDS, reply_to="Torren") == (
        None,
        "conversation",
    )


@pytest.mark.parametrize("choice", ["MOVE south", "GO quay"])
def test_approaching_from_outside_is_separate_from_a_guard_handoff(choice):
    old = together()
    old["scene"]["surroundings"][-1]["position"].update(x=6, y=2)
    now = deepcopy(old)
    now["turn"] = "joined"
    now["scene"]["surroundings"][-1]["position"].update(y=3)
    assert company.review_choice(old, now, choice)[0] == choice
    assert company.review_choice(old, now, "MOVE north") == (None, "coverage")
    assert company.review_choice(old, now, "say", "I can take over.") == (None, "coverage")
    now["scene"]["heard_speech"].append(dict(speaker="Cinder", text="Stop!"))
    assert company.review_choice(old, now, choice)[0] is None
    now["scene"]["heard_speech"].pop()
    now["scene"]["escort"]["traveller_here"]["y"] += 1
    assert company.review_choice(old, now, choice)[0] is None


def test_bystander_leaving_flank_is_different_from_blocking_destination():
    old = together()
    now = deepcopy(old)
    now["turn"] = "new"
    pos = now["scene"]["surroundings"][-2]["position"]
    pos.update(y=-1)
    assert company.review_choice(old, now, "MOVE south") == ("MOVE south", "independent")
    pos.update(x=5, y=1)
    assert company.review_choice(old, now, "MOVE south") == (None, "local_scene")


@pytest.mark.parametrize("text,kept", [(ASK, True), ("Lark, will you guard the crossing?", False)])
def test_only_unfinished_social_question_crosses_milestone(text, kept):
    view = together()
    player = {}
    view["scene"]["heard_speech"][0]["text"] = text
    ctx, _, _ = escort_plan(view, player, "Lark", False)
    assert ctx["question_for_you"] == text
    view["scene"]["escort"]["stage"] = "safe"
    ctx, _, _ = escort_plan(view, player, "Lark", False)
    assert ("question_for_you" in ctx) == kept
    assert not ctx["heard"]
    if kept:
        company.finish_exchange(player, ctx)
        assert "question_for_you" not in escort_plan(view, player, "Lark", False)[0]


@pytest.mark.parametrize("listen", [False, True])
def test_unconfirmed_step_reopens_free_choice_even_without_an_addressee(monkeypatch, listen):
    player = seat()
    v = road(-1)
    changed = deepcopy(v)
    changed.update(turn="second", speech_revision="unknown")

    def propose(state, name, ctx, opts, default, models):
        if listen:
            ctx["listen_after_step"] = True
        else:
            ctx["step_line"] = "What a fine day."
        return "MOVE south", ""

    with ThreadPoolExecutor(1) as pool:
        table = company.WalkingTable(pool)
        counts, ops = think(monkeypatch, player, v, propose, gate=table, reject=changed)
        assert bool(counts.get("step_exchange_retained")) == (not listen)
        assert bool(player.get("revisit_exchange")) == (not listen)
        assert not table.remarks and not table.listening and "What a fine day." not in str(player)
        assert len(ops) == 1 and "text" not in ops[0]
        pick = Mock(return_value=("WAIT", ""))
        counts, ops = think(monkeypatch, player, changed, pick, gate=table)
        assert "say" in pick.call_args.args[3] and not ops
        assert bool(counts.get("speech_reoffered")) == (not listen)


def question(role=ROYAL):
    words = f"{role}, what music do you like?"
    p = SimpleNamespace(ready=True, position=Site("road", 0, 0))
    scene = SimpleNamespace(
        convoy=SimpleNamespace(stage="outbound"),
        seconds=1,
        recovering=set(),
        players={ROYAL: p, CAPTAIN: p, "Lark": deepcopy(p)},
        heard={role: [words]},
        lines=[dict(id=13, kind="tabletop.dialogue.speak", name="Lark", text=words)],
        witnesses={13: {role}},
    )
    state = dict(id=uuid4().hex, oil={}, history=["escort-outbound"], turn=1, errors={})
    return state, scene


@pytest.mark.parametrize("role", [ROYAL, CAPTAIN])
@pytest.mark.parametrize("ending", ["say", "PASS", "moved", "changed", "failure"])
def test_npc_can_choose_after_a_beat_without_receiving_host_identity(monkeypatch, role, ending):
    s, scene = question(role)
    api = Mock()

    def choose(local, name, ctx, options, default, models):
        assert name == "DM" and ctx["name"] == role and options == ["say", "PASS"]
        assert "Lark" not in str(ctx) and "question_for_you" in ctx
        if ending == "failure":
            raise TimeoutError
        return ("PASS", "") if ending == "PASS" else ("say", "I like a good fiddle.")

    monkeypatch.setattr(company, "choose", choose)
    monkeypatch.setattr(company, "check_host", Mock())
    with ThreadPoolExecutor(1) as pool:
        w = company.CueWorker(pool)
        args = s, scene, 12, Mock(), api, Event()
        assert not w.escort(*args)
        w.pending.result(timeout=2)
        scene.lines = []
        if ending == "moved":
            scene.players["Lark"].position = Site("road", 5, 5)
        if ending == "changed":
            scene.heard[role].append("Stop!")
        w.escort(*args)
    assert api.command.call_count == int(ending == "say")
    assert bool(s["oil"]["escort_questions"]) == (ending in ("failure", "changed"))
    if ending in ("say", "PASS"):
        assert not travel.cue(s, scene)
        assert ("escort-question-13" in s["history"]) == (ending == "say")


def test_npc_ignores_old_unheard_or_misdirected_questions():
    for reason in ("unheard", "other", "old"):
        s, scene = question()
        if reason == "unheard":
            scene.witnesses = {}
        elif reason == "other":
            scene.lines[0]["text"] = "Torren, do you know Princess Elara?"
        else:
            s["start"] = 13
        assert travel.cue(s, scene) is None
