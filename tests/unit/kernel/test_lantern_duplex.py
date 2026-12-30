"""Phrase-level receipts and the six-seat lab's real acoustic grants."""

from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from threading import Event

import pytest

from experiments.conversation_lab import Room, run_conversation_lab
from kernel.lantern import company
from kernel.lantern.director import propose
from kernel.lantern.discourse import LISTEN, Conversation, Purpose, read_plan
from kernel.lantern.duplex import Fragment
from kernel.lantern.game import CAST
from kernel.lantern.speaking import FairSpeakingTurns
from tests.unit.kernel.test_lantern_discourse import scene
from tests.unit.kernel.test_lantern_memory import seat, think
from tests.unit.kernel.test_lantern_navigation import client_reply
from tests.unit.kernel.test_lantern_road_dialogue import ASK

pytestmark = pytest.mark.unit


def offer(book, room, who, seat, oil, turns):
    view = room.view(who)
    ctx = dict(name=who, job={}, likely_clear_at={n: "normal" for n in CAST if n != who})
    book.offer(view, seat, ctx, oil, turns=turns, observed=turns.clock())
    return view, ctx


@pytest.mark.parametrize("choice", ["withdraw", "resume"])
def test_speaker_can_pause_on_a_granted_interruption_then_decide_again(choice):
    room = Room(83)
    clock = 2.0
    turns = FairSpeakingTurns(lambda: clock)
    speaker = Conversation(selectable=True)
    listener = Conversation(selectable=True)
    player, counts = {}, {}
    first = "I saw the river rise so fast the whole street went under."
    original = dict(subject="the flooded street", speech_act="share", intended="Torren")
    v, ctx = offer(speaker, room, "Lark", player, counts, turns)
    assert read_plan(ctx, "Lark", dict(original, text=first, unfinished=True), True)
    assert speaker.choose(v, player, ctx, first, counts)
    pair = {"actor:Lark", "actor:Torren"}
    with turns.compete("Lark", pair, clock, Event()) as line:
        row = room.say("Lark", first)
        assert "Torren" in row["heard"] and "Vesper" not in row["heard"]
        line.spoken = first
        assert not speaker.receipt(counts, first)
    clock += 0.8
    v, ctx = offer(listener, room, "Torren", {}, counts, turns)
    retort = "That street is on a hill!"
    assert read_plan(
        ctx,
        "Torren",
        dict(
            subject="street",
            speech_act="social",
            intended="Lark",
            intent_choice="interrupt",
            respond_to="latest",
            text=retort,
        ),
        True,
    )
    assert listener.choose(v, {}, ctx, retort, counts)
    with turns.compete("Torren", pair, clock, Event(), interrupt=listener.cut_in) as cut:
        assert cut.cut_in
        heard = room.say("Torren", retort)
        assert row["id"] in heard["overlap"]
        cut.spoken = retort
        listener.receipt(counts, retort)
    clock += 0.4
    cue = dict(name="Lark")
    assert speaker.listening(room.view("Lark"), cue, turns, clock)
    other = Purpose("social", "", "some other topic", None, None, None)
    speaker.pending[other] = 0
    assert cue["unfinished_turn"]["since_then"] == [dict(speaker="Torren", text=retort)]
    # Even a backend filling a spare text field cannot speak during this private decision.
    model = client_reply(action="defer", text="UNSPOKEN")
    assert propose(model, "Lark", cue, list(LISTEN), 42) == ("HOLD", "")
    assert speaker.choose(room.view("Lark"), player, cue, "", counts)
    assert "UNSPOKEN" not in str((room.log, speaker.fragments, player))
    assert not speaker.listening(room.view("Lark"), dict(name="Lark"), turns, clock)
    clock += 6
    secret = "The sky is violet."
    assert "Lark" not in room.say("Vesper", secret)["heard"]
    v, ctx = offer(speaker, room, "Lark", player, counts, turns)
    assert ctx["unfinished_turn"] == dict(
        you_said=first,
        paused=True,
        was_response=False,
        since_then=[dict(speaker="Torren", text=retort)],
    )
    assert secret not in str(ctx)
    assert speaker.pending.pop(other) == 0
    assert read_plan(ctx, "Lark", dict(intent_choice="defer"), False)
    assert speaker.choose(v, player, ctx, "", counts)
    assert len(room.log) == 3
    # A provider failure must not choose or forget anything.
    offer(speaker, room, "Lark", player, counts, turns)
    speaker.settle_turn(counts, False)
    v, ctx = offer(speaker, room, "Lark", player, counts, turns)
    assert ctx["unfinished_turn"]["paused"]
    assert ctx["pending_intent"]["subject"] == original["subject"]
    last = "It was the lower road, by the ferry." if choice == "resume" else ""
    result = dict(original, intent_choice=choice, text=last) if last else dict(intent_choice=choice)
    assert read_plan(ctx, "Lark", result, bool(last))
    assert speaker.choose(v, player, ctx, last, counts)
    if last:
        room.say("Lark", last)
        speaker.receipt(counts, last)
    assert len(room.log) == 3 + int(bool(last))
    assert not speaker.fragments and not speaker.pending and room.check()
    assert counts["intent_paused_" + choice] == 1


def test_picking_up_story_in_a_reaction_needs_explicit_choice_and_receipt():
    room = Room(37)
    clock = 8.0
    turns = FairSpeakingTurns(lambda: clock)
    speaker = Conversation(selectable=True)
    player, oil = {}, {}
    view, ctx = offer(speaker, room, "Torren", player, oil, turns)
    first = "I had one last chance to swim for shore."
    assert read_plan(
        ctx,
        "Torren",
        dict(subject="escape", text=first, intended="", speech_act="share", unfinished=True),
        True,
    )
    assert speaker.choose(view, player, ctx, first, oil)
    room.say("Torren", first)
    speaker.receipt(oil, first)
    room.say("Lark", "The current was strong.")
    view, ctx = offer(speaker, room, "Torren", player, oil, turns)
    assert "can_return" not in ctx
    assert read_plan(ctx, "Torren", dict(intent_choice="defer"), False)
    assert speaker.choose(view, player, ctx, "", oil)
    view, ctx = offer(speaker, room, "Torren", player, oil, turns)
    assert ctx["can_return"]
    line = "Lark, that current carried me right into the harbor."
    response = dict(
        intent_choice="new",
        subject="current",
        intended="Lark",
        text=line,
        return_to_story=True,
        respond_to="latest",
        speech_act="social",
    )
    assert read_plan(ctx, "Torren", response, True)
    assert speaker.choose(view, player, ctx, line, oil)
    assert speaker.returning and speaker.fragments and "intent_paused_resume" not in oil
    room.say("Torren", line)
    assert not speaker.receipt(oil, line)
    assert oil["intent_paused_resume"] == oil["intent_linked_reaction"] == 1
    assert not speaker.fragments and not speaker.pending


def test_unfinished_answer_keeps_question_until_final_committed_phrase(monkeypatch):
    clock = 1.0
    turns = FairSpeakingTurns(lambda: clock)
    first = "Torren, the song began a long way from here."
    last = "Torren, my teacher sang it every spring."
    player = seat()
    with ThreadPoolExecutor(1) as pool:
        table = company.WalkingTable(pool, activities=True, turns=turns)

        def decide(state, name, ctx, opts, default, models):
            continuing = "unfinished_turn" in ctx
            assert ctx["reply_options"]["original"]["text"] == ASK
            if continuing:
                assert ctx["unfinished_turn"]["you_said"] == first
            model = client_reply(
                action="say",
                text=last if continuing else first,
                subject="the song",
                intended="Torren",
                speech_act="reply",
                respond_to="original",
                intent_choice="resume" if continuing else "new",
                unfinished=not continuing,
            )
            return propose(model, name, ctx, opts, 19)

        counts, ops = think(monkeypatch, player, scene(), decide, gate=table)
        assert counts["intent_phrase"] == 1 and ops[0]["text"] == first
        assert not player.get("settled_occurrences") and player["pending_replies"]
        clock += 0.5
        view = scene()
        view["scene"]["heard_speech"].append(dict(speaker="Lark", text=first))
        view["hearing_window"].append(dict(speaker="self", occurrence="own", own=True))
        view["scene"]["heard_speech"].append(dict(speaker="Torren", text="A song from home!"))
        view["hearing_window"].append(dict(speaker="listener", occurrence="heard2", own=False))

        def pause(state, name, ctx, opts, default, models):
            assert ctx["unfinished_turn"]["since_then"] == [
                dict(speaker="Torren", text="A song from home!")
            ]
            assert tuple(opts) == LISTEN
            return propose(client_reply(action="defer", text=""), name, ctx, opts, 54)

        counts, ops = think(monkeypatch, player, view, pause, gate=table)
        assert counts["intent_listening_defer"] and not ops
        assert player["pending_replies"] and not player.get("settled_occurrences")
        clock += 10
        table.dialogues["Lark"].wake_at = clock
        counts, ops = think(monkeypatch, player, view, decide, gate=table)
        assert ops[0]["text"] == last and counts["intent_linked_reply"] == 1
        assert player["settled_occurrences"] == ["heard1"]


def test_song_and_shared_listener_do_not_own_other_voices():
    turns = FairSpeakingTurns(lambda: 4.0)
    all_keys = {"actor:" + n for n in CAST}
    with turns.compete("Lark", all_keys, 4, Event(), performance=True) as song:
        with turns.compete("Torren", all_keys, 4, Event(), performance=True) as harmony:
            with turns.compete("Cinder", {"actor:Cinder", "actor:Vesper"}, 4, Event()) as aside:
                assert aside and harmony and song
                aside.spoken = "That sounds familiar."
                harmony.spoken = "Over the sea."
                song.spoken = "Across the deep."
    assert turns.opening("Nera", 4, "Lark", song.spoken)
    assert turns.opening("Serev", 4, "Torren", harmony.spoken)
    with turns.compete("Torren", all_keys, 4, Event(), performance=True) as duplicate:
        assert not duplicate


def test_mismatched_or_duplicate_hearing_rows_never_expose_words():
    room = Room(12)
    first = "Tonight I bring you a story."
    room.say("Lark", first)
    room.say("Torren", "Wait!")
    view = room.view("Lark")
    cue = Fragment(first, None)
    assert cue.context(view)["since_then"]
    for bad in ([], [view["hearing_window"][0]] * 2):
        assert not cue.context(dict(view, hearing_window=bad))["since_then"]
    hidden = deepcopy(view)
    hidden["hearing_window"][1]["speaker"] = None
    assert not cue.context(hidden)["since_then"]
    assert not Fragment(first, "expired").context(view)["since_then"]


def test_trial_without_provider_has_no_simulated_dialogue():
    events = []
    report = run_conversation_lab(
        lambda ref: None, seed=8383, seconds=3, limit=6, emit=events.append
    )
    assert report.canonical_world_unchanged and report.completed == 1
    assert report.metrics["failed"] == 6
    assert not events


def test_an_old_shout_cannot_reveal_a_missed_identical_normal_line():
    clock = 2.0
    turns = FairSpeakingTurns(lambda: clock)
    room = Room(845)
    words = "Does anyone see the boat?"
    book = Conversation(selectable=True)
    with turns.compete("Lark", {"actor:Lark"}, clock, Event()) as line:
        row = room.say("Lark", words, "shout")
        line.spoken = words
        assert "Vesper" in row["heard"]
    assert book.fresh_input(room.view("Vesper"))
    assert not book.fresh_input(room.view("Vesper"))
    clock += 10
    with turns.compete("Lark", {"actor:Lark"}, clock, Event()) as line:
        assert "Vesper" not in room.say("Lark", words)["heard"]
        line.spoken = words
    assert not book.fresh_input(room.view("Vesper"))
    _, ctx = offer(book, room, "Vesper", {}, {}, turns)
    assert ctx["reply_options"]["latest"]["text"] == words
    assert "interrupt_options" not in ctx
    # With receipt IDs the same utterance is interruptible by a genuine witness.
    clock += 10
    with turns.compete("Lark", {"actor:Lark"}, clock, Event()) as line:
        row = room.say("Lark", words)
        line.spoken = words
        line.occurrence = row["id"]
    _, ctx = offer(Conversation(selectable=True), room, "Torren", {}, {}, turns)
    assert ctx["interrupt_options"] == ["latest"]
    assert not turns.opening("Vesper", clock, "Lark", words, "1")


def test_only_fresh_heard_words_reopen_the_speaker_and_handoff_erases_the_cue():
    turns = FairSpeakingTurns(lambda: 1.0)
    room = Room(804)
    book = Conversation(selectable=True)
    v, ctx = offer(book, room, "Lark", {}, {}, turns)
    words = "When I reached the empty inn the lamps were burning."
    assert read_plan(
        ctx,
        "Lark",
        dict(unfinished=True, speech_act="share", subject="the inn", text=words, intended=""),
        True,
    )
    assert book.choose(v, {}, ctx, words, {})
    with turns.compete("Lark", {"actor:Lark"}, 1.0, Event()) as turn:
        room.say("Lark", words)
        turn.spoken = words
        book.receipt({}, words)
    room.say("Vesper", "Where did they go?")
    assert not book.listening(room.view("Lark"), dict(name="Lark"), turns, 1.1)
    room.say("Torren", "Which inn?")
    fresh = room.view("Lark")
    assert not book.listening(fresh, dict(name="Lark"), turns, 20.0)
    assert book.listening(fresh, dict(name="Lark"), turns, 1.2)
    book.close({}, "control")
    assert not book.fragments and not book.pending
    assert not book.listening(fresh, dict(name="Lark"), turns, 1.3)


@pytest.mark.parametrize("action", ["RESUME", "LET GO"])
def test_expired_source_never_becomes_a_new_reply_option_or_erases_a_pause(action):
    room = Room(801)
    turns = FairSpeakingTurns(lambda: 8)
    book = Conversation(selectable=True)
    oil, player = {}, {}
    first = "That bridge used to be made of rope."
    room.say("Torren", "A rope bridge across the harbor!")
    v, ctx = offer(book, room, "Lark", player, oil, turns)
    assert read_plan(
        ctx,
        "Lark",
        dict(
            speech_act="share",
            subject="bridge",
            intended="Torren",
            respond_to="latest",
            text=first,
            unfinished=True,
        ),
        True,
    )
    assert book.choose(v, player, ctx, first, oil)
    room.say("Lark", first)
    book.receipt(oil, first)
    v, ctx = offer(book, room, "Lark", player, oil, turns)
    assert read_plan(ctx, "Lark", dict(intent_choice="defer"), False)
    assert book.choose(v, player, ctx, "", oil)
    for i in range(18):
        room.say("Torren", f"Story number {i}.")
    v, ctx = offer(book, room, "Lark", player, oil, turns)
    assert "across the harbor" not in str(ctx)
    assert not ctx["unfinished_turn"]["was_response"]
    last = "Torren, we replaced it with stone."
    choice, text = propose(
        client_reply(action=action, text=last), "Lark", ctx, ["say", "PASS"], 413
    )
    assert book.choose(v, player, ctx, text, oil)
    if action == "LET GO":
        assert (choice, text) == ("HOLD", "") and oil["intent_paused_withdraw"] == 1
    else:
        assert (choice, text) == ("say", last)
        assert book.active.response == "1" and book.active.target == "Torren"
        assert book.current(v, player, ctx)
        room.say("Lark", text)
        book.receipt(oil, text)
        assert oil["intent_paused_resume"] == 1
    assert not book.fragments and not book.pending
