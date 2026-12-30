"""Contested speech uses the player's own observations and the real dispatch path."""

import json
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Event
from unittest.mock import Mock

import pytest

from kernel.lantern import company
from kernel.lantern.director import propose
from kernel.lantern.discourse import read_plan
from kernel.lantern.speaking import FairSpeakingTurns
from tests.unit.kernel.test_lantern_discourse import scene
from tests.unit.kernel.test_lantern_memory import SOUTH, road, seat, think
from tests.unit.kernel.test_lantern_navigation import client_reply
from tests.unit.kernel.test_lantern_road_dialogue import ASK, WORDS
from tests.unit.kernel.test_lantern_speaking import exchange

pytestmark = pytest.mark.unit
PAIR = {"actor:Lark", "actor:Torren"}


def speak(turns, speaker="Torren", pair=PAIR, text=ASK):
    with turns.compete(speaker, pair, turns.clock(), Event()) as turn:
        assert turn
        turn.spoken = text


def choose(plan, action="say", text="", *, check=None):
    def decision(state, name, ctx, opts, default, models):
        if check:
            check(ctx)
        silent = plan in ("defer", "withdraw")
        client = client_reply(
            action=action,
            text=text,
            intent_choice=plan,
            intended="" if silent else "Torren",
            subject="" if silent else "the song",
            speech_act="" if silent else "reply",
            respond_to="" if silent else "original",
            speak_during_step=action == "MOVE south",
        )
        result = propose(client, name, ctx, opts, 77)
        request = json.loads(client._chat.call_args.args[0])
        schema = request["response_format"]["json_schema"]["schema"]
        assert plan in schema["properties"]["intent_choice"]["enum"]
        assert "heard1" not in str(request) and "heard2" not in str(request)
        return result

    return decision


@pytest.mark.parametrize("walk", [False, True])
def test_hold_question_while_speaker_talks_then_answer_in_fresh_words(monkeypatch, walk):
    now = 5.0
    turns = FairSpeakingTurns(lambda: now)
    speak(turns)
    player = seat()

    def waiting(ctx):
        assert ctx["pending_intent"] == dict(to="Torren", purpose="reply", subject="the song")
        assert ctx["reply_options"]["original"]["text"] == ASK
        assert WORDS not in str(ctx)

    with ThreadPoolExecutor(1) as pool:
        gate = company.WalkingTable(pool, activities=True, turns=turns)
        dialogue = gate.dialogues["Lark"]
        # A provider filling text even when holding must never send or save a draft.
        hold = choose("hold", "MOVE south" if walk else "say", WORDS)
        counts, acts = think(monkeypatch, player, scene(), hold, gate=gate)
        assert counts["intent_held"] == 1 and not counts.get("speech_chosen")
        assert [op["action"] for op in acts] == ([SOUTH] if walk else [])
        assert not gate.remarks and not turns.pending and not dialogue.active
        assert WORDS not in str((acts, dialogue.pending, player))
        assert player["pending_replies"] and not player.get("settled_occurrences")
        now += 10
        view = exchange(0 if walk else -1, last="Lark, are you coming along?")
        for _ in range(5):
            defer = choose("defer", "PASS", check=waiting)
            counts, acts = think(monkeypatch, player, view, defer, gate=gate)
            assert counts["intent_deferred"] == 1 and not acts
            assert len(player["pending_replies"]) == 2
        fresh = "Torren, the dockhands taught me."
        answer = choose("resume", text=fresh, check=waiting)
        counts, acts = think(monkeypatch, player, view, answer, gate=gate)
        assert [op["text"] for op in acts] == [fresh]
        assert counts["intent_repaired"] == counts["intent_linked_reply"] == 1
        assert not dialogue.pending and player["settled_occurrences"] == ["heard1"]
        assert [q["occurrence"] for q in player["pending_replies"]] == ["heard2"]


@pytest.mark.parametrize("delay", [0, 10])
def test_cut_in_skips_conversational_pause_but_needs_a_receipt(monkeypatch, delay):
    now = 5.0
    turns = FairSpeakingTurns(lambda: now)
    speak(turns)
    player = seat()

    def deciding(ctx):
        nonlocal now
        assert ctx["interrupt_options"] == ["original"]
        assert not read_plan(
            ctx, "Lark", dict(intent_choice="interrupt", respond_to="latest", text="No."), True
        )
        now += delay

    with ThreadPoolExecutor(1) as pool:
        gate = company.WalkingTable(pool, activities=True, turns=turns)
        monkeypatch.setattr(gate.pace, "remaining", Mock(return_value=5))
        pick = choose("interrupt", text=WORDS, check=deciding)
        counts, acts = think(monkeypatch, player, scene(), pick, gate=gate)
        assert [op["text"] for op in acts] == [WORDS]
        assert not counts.get("dialogue_beats")
        assert counts["speech_cut_in_requested"] == counts["speech_committed"] == 1
        assert counts["speech_after_opening" if delay else "speech_cut_in_committed"] == 1
        # Only a successful interruption changes the previous winner's credit.
        assert turns._credit("Torren", PAIR) == (1 if not delay else -1)
        assert not player["pending_replies"]


def test_concurrent_cuts_are_local_and_do_not_shorten_first_voice():
    turns = FairSpeakingTurns(lambda: 10.0)
    long_line = "A long story " * 12
    speak(turns, text=long_line)
    ends = turns.finished["actor:Torren"]
    ready = Barrier(2)

    def cut(name):
        reading = turns.opening(name, 10, "Torren", long_line)
        assert reading
        ready.wait(timeout=2)
        audience = {"actor:" + name, "actor:Torren"}
        with turns.compete(name, audience, 10, Event(), interrupt=reading) as turn:
            if not turn:
                return False
            assert turn.cut_in and not turns.opening(name, 10, "Torren", long_line)
            if name == "Lark":
                speak(turns, "Cinder", {"actor:Cinder", "actor:Serev"}, "Hello.")
            turn.spoken = "Wait!"
            return True

    with ThreadPoolExecutor(2) as pool:
        assert sum(pool.map(cut, ["Lark", "Nera"])) == 2
    assert not turns.pending and turns.finished["actor:Torren"] == ends
    assert not turns.opening("Torren", 10, "Nera", "Wait!")
    assert not turns.opening("Torren", 10, "Lark", "Wait!")
    assert turns.opening("Serev", 10, "Cinder", "Hello.")


def test_cut_cannot_use_an_old_observation_another_turn_or_a_pending_write():
    now = 7.0
    turns = FairSpeakingTurns(lambda: now)
    with turns.compete("Torren", PAIR, now, Event()) as line:
        assert line
        line.spoken = ASK
        assert not turns.opening("Lark", now, "Torren", ASK)
    assert not turns.opening("Lark", 6, "Torren", ASK)
    assert not turns.opening("Lark", now, "Torren", "A different statement.")
    assert not turns.opening("Torren", now, "Torren", ASK)
    first = turns.opening("Lark", now, "Torren", ASK)
    assert first
    now += 10
    speak(turns)  # Same speaker and words, different interval.
    with turns.compete("Lark", PAIR, 7, Event(), interrupt=first) as stale:
        assert stale is None
    with turns.compete("Lark", PAIR, now, Event(), urgent=True) as unchosen:
        assert unchosen is None
    current = turns.opening("Lark", now, "Torren", ASK)
    assert current
    with turns.compete("Lark", PAIR, now, Event(), interrupt=current) as declined:
        assert declined  # No receipt.
    assert turns.opening("Lark", now, "Torren", ASK) is current
    turns.forget("Torren")
    assert not turns.opening("Lark", now, "Torren", ASK)


def test_muffled_or_unidentified_speaker_grants_no_interruption(monkeypatch):
    turns = FairSpeakingTurns(lambda: 2.0)
    speak(turns)
    view = scene()
    view["hearing_window"][0]["speaker"] = None
    with ThreadPoolExecutor(1) as pool:
        gate = company.WalkingTable(pool, activities=True, turns=turns)

        def move(state, name, ctx, opts, default, models):
            assert "interrupt_options" not in ctx and "say" not in opts
            return "MOVE south", ""

        counts, acts = think(monkeypatch, seat(), view, move, gate=gate)
        assert counts["speaker_busy"] == 1 and [op["action"] for op in acts] == [SOUTH]


def test_cut_while_walking_requires_two_receipts_and_keeps_the_original_reply(monkeypatch):
    turns = FairSpeakingTurns(lambda: 2.0)
    speak(turns)
    player = seat()
    with ThreadPoolExecutor(1) as pool:
        gate = company.WalkingTable(pool, activities=True, turns=turns)
        step = choose("interrupt", "MOVE south", WORDS)
        counts, ops = think(monkeypatch, player, scene(), step, gate=gate)
        assert counts["step_speech_queued"] == 1 and len(ops) == 1
        assert ops[0]["action"] == SOUTH and "text" not in ops[0]
        assert player["pending_replies"] and not turns.pending
        counts, ops = think(
            monkeypatch, player, scene(0), Mock(side_effect=AssertionError), gate=gate
        )
        assert counts["step_speech_committed"] == counts["speech_cut_in_committed"] == 1
        assert ops[0]["text"] == WORDS and player["settled_occurrences"] == ["heard1"]


def test_no_offer_spent_while_busy_and_no_private_goal_after_handoff(monkeypatch):
    now = 4.0
    turns = FairSpeakingTurns(lambda: now)
    player = seat()
    with ThreadPoolExecutor(1) as pool:
        gate = company.WalkingTable(pool, activities=True, turns=turns)
        view = dict(scene(), control_ref="old")
        think(monkeypatch, player, view, choose("hold"), gate=gate)
        book = gate.dialogues["Lark"]
        speak(turns)
        for _ in range(5):
            ctx = dict(name="Lark", job={}, likely_clear_at={"Torren": "normal"})
            book.offer(view, player, ctx, {}, turns=turns, observed=now)
            assert "pending_intent" not in ctx and ctx["interrupt_options"] == ["original"]
        assert list(book.pending.values()) == [0]
        now += 10

        def fresh(state, name, ctx, opts, default, models):
            assert "pending_intent" not in ctx and "interrupt_options" not in ctx
            return "WAIT", ""

        counts, ops = think(monkeypatch, player, dict(view, control_ref="new"), fresh, gate=gate)
        assert counts["intent_control"] == 1 and not book.pending and not ops


def test_interrupted_proposal_is_a_thought_without_cut_in_rights(monkeypatch):
    now = 2.0
    turns = FairSpeakingTurns(lambda: now)
    speak(turns)
    player = seat()

    def other_person_gets_there_first(ctx):
        current = turns.opening("Nera", now, "Torren", ASK)
        assert current
        with turns.compete(
            "Nera", {"actor:Nera", "actor:Torren"}, now, Event(), interrupt=current
        ) as winner:
            assert winner and winner.cut_in
            winner.spoken = "Excuse me!"
        # A new controller invalidates the observed voice, unlike a third speaker.
        turns.forget("Torren")

    with ThreadPoolExecutor(1) as pool:
        gate = company.WalkingTable(pool, activities=True, turns=turns)
        pick = choose("interrupt", text=WORDS, check=other_person_gets_there_first)
        counts, ops = think(monkeypatch, player, scene(), pick, gate=gate)
        # Same settlement hook called in the real seat worker's finally clause.
        book = gate.dialogues["Lark"]
        book.settle_turn(counts, queued=False)
        assert counts["speech_yielded"] == counts["intent_interrupted"] == 1
        assert not ops and not book.cut_in and WORDS not in str(book.pending)
        now += 10
        counts, ops = think(monkeypatch, player, scene(), choose("withdraw", "PASS"), gate=gate)
        assert counts["intent_withdrawn"] == 1 and not book.pending and not ops


def test_old_question_is_still_answerable_but_only_latest_copy_can_be_interrupted(monkeypatch):
    turns = FairSpeakingTurns(lambda: 2.0)
    speak(turns)
    with ThreadPoolExecutor(1) as pool:
        gate = company.WalkingTable(pool, activities=True, turns=turns)

        def check(ctx):
            assert ctx["reply_options"]["original"] == ctx["reply_options"]["latest"]
            assert ctx["interrupt_options"] == ["latest"]

        pick = choose("hold", check=check)
        counts, acts = think(monkeypatch, seat(), exchange(last=ASK), pick, gate=gate)
        assert counts["intent_held"] == 1 and not acts
        assert next(iter(gate.dialogues["Lark"].pending)).question == "heard1"


def test_background_walker_can_resume_without_a_new_destination_or_another_line(monkeypatch):
    player = seat(travelling=True, trip_revision=None)
    turns = FairSpeakingTurns(lambda: 5.0)

    def view(y):
        v = road(y)
        v["speech_references"] = {v["scene"]["surroundings"][1]["reference"]: "listener"}
        return v

    def decide(state, name, ctx, opts, default, models):
        assert "position" not in ctx and "job" not in ctx
        resume = "pending_intent" in ctx
        client = client_reply(
            action="say",
            text="Torren, how did you learn that song?" if resume else "",
            intended="Torren",
            speech_act="ask",
            subject="the song",
            intent_choice="resume" if resume else "hold",
        )
        return propose(client, name, ctx, opts, 5)

    with ThreadPoolExecutor(1) as pool:
        gate = company.WalkingTable(pool, activities=True, turns=turns)
        for y in (-2, -1):
            counts, ops = think(monkeypatch, player, view(y), decide, gate=gate)
            assert [op["action"] for op in ops] == [SOUTH]
            gate.drafts["Lark"].future.result(timeout=2)
        assert counts["intent_held"] == counts["intent_offered"] == 1
        counts, ops = think(monkeypatch, player, view(0), decide, gate=gate)
        assert counts["intent_repaired"] == counts["walking_spoken"] == 1
        assert ops[0]["text"] == "Torren, how did you learn that song?"
        assert player["working"]["trip"]["name"] == "Quay"
