"""Fresh speaking turns, independent travel and deliberate response targets."""

import json
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Event
from unittest.mock import Mock

import pytest

from kernel.lantern import company
from kernel.lantern.director import propose
from kernel.lantern.discourse import Conversation, read_plan, reply_options
from kernel.lantern.game import CAST
from kernel.lantern.speaking import SpeakingTurns, duration
from tests.unit.kernel.test_lantern_discourse import proposal, scene
from tests.unit.kernel.test_lantern_independent_exchanges import question
from tests.unit.kernel.test_lantern_memory import SOUTH, seat, think
from tests.unit.kernel.test_lantern_navigation import client_reply
from tests.unit.kernel.test_lantern_road_dialogue import ASK

pytestmark = pytest.mark.unit


def test_single_winner_and_no_waiting_list_after_a_shared_line():
    now = 1.0
    tokens = SpeakingTurns(lambda: now)
    group = set(CAST)
    with tokens.claim(group, now) as first:
        assert first
        first.spoken = "What is our plan?"
        with tokens.claim(group, now) as second:
            assert second is None
    now += duration(first.spoken) + 1
    with tokens.claim(group, 1.5) as stale:
        assert stale is None
    # Six fresh contenders start together. No predetermined speaker order.
    start = Barrier(len(CAST))

    def compete(name):
        seen = now
        start.wait(timeout=5)
        with tokens.claim({name, "shared listener"}, seen) as turn:
            if turn:
                turn.spoken = "An answer."
                return name
        return None

    with ThreadPoolExecutor(len(CAST)) as pool:
        winners = [x for x in pool.map(compete, CAST) if x]
    assert len(winners) == 1


def test_overlapping_listener_excludes_speech_but_never_a_separate_pair():
    tokens = SpeakingTurns(lambda: 10.0)
    for i in range(6):
        names = list(CAST)[i:] + list(CAST)[:i]
        with tokens.claim(set(names[:2]), 10.0) as first:
            assert first
            with tokens.claim({names[1], names[2]}, 10.0) as shared:
                assert not shared
            with tokens.claim(set(names[2:4]), 10.0) as separate:
                assert separate
            with tokens.claim(set(names[4:]), 10.0) as third:
                assert third


def test_failed_speaker_releases_immediately():
    tokens = SpeakingTurns(lambda: 10.0)
    with pytest.raises(TimeoutError), tokens.claim({"Lark"}, 10.0) as attempt:
        assert attempt
        raise TimeoutError
    with tokens.claim({"Lark"}, 10.0) as next_turn:
        assert next_turn


def test_escort_npc_losing_the_floor_reconsiders_without_answering(monkeypatch):
    now = 1.0
    tokens = SpeakingTurns(lambda: now)
    state, snapshot = question()
    api = Mock()
    monkeypatch.setattr(company, "check_host", Mock())
    decide = Mock(side_effect=[("say", "Old words."), ("say", "Fresh words.")])
    monkeypatch.setattr(company, "choose", decide)
    with ThreadPoolExecutor(1) as pool:
        cue = company.CueWorker(pool)
        cue.turns = tokens
        args = state, snapshot, 12, Mock(), api, Event()
        assert not cue.escort(*args)
        cue.pending.result(timeout=2)
        with tokens.claim({"actor:Lark"}, now) as first:
            assert first
            first.spoken = "Another line."
        assert not cue.escort(*args)
        assert state["oil"]["dm_yielded"] == 1 and state["oil"]["escort_questions"]
        assert not cue.escort(*args) and not cue.pending
        api.command.assert_not_called()
        now = 10.0
        assert not cue.escort(*args)
        cue.pending.result(timeout=2)
        assert cue.escort(*args) and not state["oil"]["escort_questions"]
        assert api.command.call_args.args[3]["text"] == "Fresh words."
        assert tokens.remaining({"actor:Lark"}, now) > 0


def test_busy_voice_allows_move_and_does_not_settle_question(monkeypatch):
    tokens = SpeakingTurns(lambda: 10.0)
    player = seat()

    def step(state, name, ctx, opts, default, models):
        assert "say" not in opts and "MOVE south" in opts
        return "MOVE south", ""

    with ThreadPoolExecutor(1) as pool, tokens.claim({"actor:Torren"}, 10.0):
        gate = company.WalkingTable(pool, activities=True, turns=tokens)
        counts, ops = think(monkeypatch, player, scene(), step, gate=gate)
    assert counts["speaker_busy"] == 1 and ops[0]["action"] == SOUTH
    assert player["pending_replies"]


def test_queued_old_line_cannot_win_next_turn_even_if_arriving_late(monkeypatch):
    now = 1.0
    tokens = SpeakingTurns(lambda: now)
    player = seat()
    with ThreadPoolExecutor(1) as pool:
        gate = company.WalkingTable(pool, activities=True, turns=tokens)
        first, ops = think(
            monkeypatch, player, exchange(), pick("original", "reply", "MOVE south"), gate=gate
        )
        assert first["step_speech_queued"] == 1
        with tokens.claim({"actor:Torren"}, now) as other:
            assert other
            other.spoken = "A different speaker"
        now = 12.0
        counts, ops = think(monkeypatch, player, exchange(0), proposal("say"), gate=gate)
        assert not ops and counts["speech_yielded"] == 1
        assert counts["speech_chosen"] == company.speech_total(counts)
        assert player["pending_replies"] and "answered" not in player


def exchange(y=-1, *, last="The path is clear."):
    v = scene(y)
    v["scene"]["heard_speech"].append(dict(speaker="Torren", text=last))
    v["hearing_window"].append(dict(occurrence="heard2", speaker="listener", own=False))
    return v


def pick(which, kind, action="say"):
    def respond(state, name, ctx, opts, default, models):
        assert ctx["reply_options"]["original"]["text"] == ASK
        client = client_reply(
            action=action,
            text="Torren, I hear you.",
            intended="Torren",
            intent_choice="new",
            subject="a song",
            speech_act=kind,
            respond_to=which,
            speak_during_step=action != "say",
        )
        decision = propose(client, name, ctx, opts, 34)
        payload = json.loads(client._chat.call_args.args[0])
        fields = payload["response_format"]["json_schema"]["schema"]["properties"]
        assert fields["respond_to"]["enum"] == ["", "original", "latest"]
        assert "heard1" not in str(payload) and "heard2" not in str(payload)
        return decision

    return respond


@pytest.mark.parametrize("which", ["original", "latest"])
@pytest.mark.parametrize("walk", [False, True])
def test_response_selects_only_one_heard_question(monkeypatch, which, walk):
    player = seat()
    second = "Lark, do you remember the tune?"
    with ThreadPoolExecutor(1) as pool:
        gate = company.WalkingTable(pool, activities=True, turns=SpeakingTurns())
        chose = pick(which, "reply", "MOVE south" if walk else "say")
        counts, ops = think(monkeypatch, player, exchange(last=second), chose, gate=gate)
        if walk:
            assert ops[0]["action"] == SOUTH and len(player["pending_replies"]) == 2
            counts, ops = think(monkeypatch, player, exchange(0, last=second), chose, gate=gate)
        assert len(ops) == 1 and counts.get("intent_linked_reply") == 1
        assert player["settled_occurrences"] == ["heard1" if which == "original" else "heard2"]
        assert player["answered"][-1]["asked"] == (ASK if which == "original" else second)
        assert [q["text"] for q in player["pending_replies"]] == [
            second if which == "original" else ASK
        ]


@pytest.mark.parametrize("walk", [False, True])
def test_new_statement_from_same_person_does_not_answer_their_question(monkeypatch, walk):
    player = seat()
    with ThreadPoolExecutor(1) as pool:
        gate = company.WalkingTable(pool, activities=True, turns=SpeakingTurns())
        chose = pick("latest", "social", "MOVE south" if walk else "say")
        counts, ops = think(monkeypatch, player, exchange(), chose, gate=gate)
        if walk:
            assert ops[0]["action"] == SOUTH
            counts, ops = think(monkeypatch, player, exchange(0), chose, gate=gate)
        assert counts.get("intent_linked_reaction") == 1 and len(ops) == 1
        assert player["pending_replies"][0]["occurrence"] == "heard1"
        assert not player.get("answered") and not player.get("settled_occurrences")


def test_different_speaker_and_identical_words_do_not_rebind_a_stored_topic():
    v = exchange()
    v["scene"]["surroundings"].append({"name": "Nera", "reference": "n"})
    v["speech_references"]["n"] = "nera-ref"
    v["scene"]["heard_speech"][-1]["speaker"] = "Nera"
    v["hearing_window"][-1]["speaker"] = "nera-ref"

    def context():
        return dict(name="Lark", likely_clear_at={"Nera": "normal", "Torren": "normal"})

    seat_data = {}
    c = Conversation(selectable=True)
    ctx = context()
    c.offer(v, seat_data, ctx, {})
    assert ctx["reply_options"]["latest"]["speaker"] == "Nera"
    line = dict(speech_act="social", subject="song", intended="Nera", respond_to="latest")
    assert not read_plan(ctx, "Lark", dict(line, intended="Torren"), True)
    assert not read_plan(ctx, "Lark", dict(line, respond_to="guessed"), True)
    assert read_plan(ctx, "Lark", line, True)
    assert c.choose(v, seat_data, ctx, "Nera, I hear you.", {})
    c.interrupt({})
    v["hearing_window"][-1]["occurrence"] = "heard3"
    new = context()
    c.offer(v, seat_data, new, {})
    assert "pending_intent" not in new
    v["speech_references"]["n"] = "other"
    assert "heard3" not in reply_options(v, seat_data, context(), None).values()
    v["hearing_window"].pop()
    assert not reply_options(v, seat_data, context(), None)


def test_old_reaction_can_be_reconsidered_alongside_newer_utterance():
    v = exchange()
    data = {}
    c = Conversation(selectable=True)

    def refresh():
        ctx = dict(name="Lark", likely_clear_at={"Torren": "normal"})
        c.offer(v, data, ctx, {})
        return ctx

    ctx = refresh()
    plan = dict(speech_act="social", subject="path", intended="Torren", respond_to="latest")
    assert read_plan(ctx, "Lark", plan, True)
    assert c.choose(v, data, ctx, "Torren, I hear you.", {})
    c.interrupt({})
    v["hearing_window"].append(dict(occurrence="heard3", speaker="listener", own=False))
    v["scene"]["heard_speech"].append(dict(speaker="Torren", text="I'll wait here."))
    ctx = refresh()
    assert ctx["reply_options"]["original"]["text"] == "The path is clear."
    assert ctx["reply_options"]["latest"]["text"] == "I'll wait here."
    assert read_plan(ctx, "Lark", dict(plan, intent_choice="resume", respond_to="original"), True)
    assert c.choose(v, data, ctx, "Torren, I can see the path now.", {})
    assert c.active.response == "heard2"
    assert not c.receipt({}) and not c.pending


def test_ambiguous_question_selection_does_not_guess(monkeypatch):
    v = exchange(last="Lark, is the gate open?")
    player = seat()
    with ThreadPoolExecutor(1) as pool:
        gate = company.WalkingTable(pool, activities=True, turns=SpeakingTurns())
        counts, ops = think(monkeypatch, player, v, proposal("say"), gate=gate)
    assert not ops and not counts.get("intent_delivered")
    assert len(player["pending_replies"]) == 2 and not player.get("settled_occurrences")


def test_older_focus_cannot_steal_a_resumed_question():
    v = exchange(last="Lark, is that the same tune?")
    first, second = v["scene"]["heard_speech"]
    data = dict(
        focused_occurrence="heard1",
        pending_replies=[
            dict(first, occurrence="heard1", source="listener"),
            dict(second, occurrence="heard2", source="listener"),
        ],
    )

    def prompt():
        return dict(
            name="Lark",
            asked_by="Torren",
            question_for_you=ASK,
            likely_clear_at={"Torren": "normal"},
        )

    c = Conversation(selectable=True)
    ctx = prompt()
    c.offer(v, data, ctx, {})
    plan = dict(speech_act="reply", subject="music", intended="Torren")
    assert read_plan(ctx, "Lark", dict(plan, respond_to="latest"), True)
    assert c.choose(v, data, ctx, "Torren, it is.", {})
    c.interrupt({})
    data["focused_occurrence"] = "heard1"
    ctx = prompt()
    c.offer(v, data, ctx, {})
    assert list(ctx["reply_options"]) == ["original"]
    assert ctx["reply_options"]["original"]["text"] == second["text"]
    assert not read_plan(ctx, "Lark", plan, True)
    assert read_plan(ctx, "Lark", dict(plan, respond_to="original", intent_choice="resume"), True)
    assert c.choose(v, data, ctx, "Torren, it is the same tune.", {})
    assert c.active.question == "heard2"


def test_speaking_interval_never_delays_recovered_body(monkeypatch):
    v = scene()
    v["scene"]["physical_wait"] = 1
    v["speech_actions"] = ["Say ask in a normal voice"]
    player = seat()
    tokens = SpeakingTurns(lambda: 10.0)
    with tokens.claim({"actor:Torren"}, 10.0) as speaker:
        speaker.spoken = "A long line. " * 10
    with ThreadPoolExecutor(1) as pool:
        gate = company.WalkingTable(pool, activities=True, turns=tokens)
        original = company.company_turn
        results = []

        def capture(*args):
            result = original(*args)
            results.append(result)
            return result

        monkeypatch.setattr(company, "company_turn", capture)
        counts, ops = think(monkeypatch, player, v, Mock(side_effect=AssertionError), gate=gate)
        assert not ops and counts["speaker_busy"]
        assert results[0].delay <= 0.25


def test_npc_scene_read_before_release_cannot_supply_the_next_turn(monkeypatch):
    now = 1.0
    tokens = SpeakingTurns(lambda: now)
    state, snapshot = question()
    with tokens.claim({"actor:Lark"}, now) as first:
        first.spoken = "Good morning."
    now = 2.21
    with ThreadPoolExecutor(1) as pool:
        cue = company.CueWorker(pool)
        cue.turns = tokens
        choose = Mock(return_value=("PASS", ""))
        monkeypatch.setattr(company, "choose", choose)
        assert not cue.escort(state, snapshot, 12, Mock(), Mock(), Event(), observed=2.19)
        assert cue.pending is None
        choose.assert_not_called()
