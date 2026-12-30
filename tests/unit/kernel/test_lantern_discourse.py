"""Event-granted conversations and separate physical and spoken receipts."""

import json
from concurrent.futures import ThreadPoolExecutor
from threading import Event

import pytest

from kernel.lantern import company
from kernel.lantern.director import propose
from kernel.lantern.discourse import Conversation, read_plan
from tests.unit.kernel.test_lantern_memory import SOUTH, seat, think
from tests.unit.kernel.test_lantern_navigation import client_reply
from tests.unit.kernel.test_lantern_road_dialogue import ASK, WORDS, asked

pytestmark = pytest.mark.unit


def scene(y=-1):
    v = asked(y)
    v["speech_references"] = {v["scene"]["surroundings"][1]["reference"]: "listener"}
    v["hearing_window"] = [dict(occurrence="heard1", speaker="listener", own=False)]
    return v


def proposal(move, act="reply", who="Torren", text=WORDS):
    def choose(state, name, ctx, opts, default, models):
        assert ctx["conversation_mode"]
        client = client_reply(
            action=move,
            text=text,
            speak_during_step=True,
            intent_choice="new",
            speech_act=act,
            subject="song",
            intended=who,
        )
        result = propose(client, name, ctx, opts, 34)
        payload = json.loads(client._chat.call_args.args[0])
        fields = list(payload["response_format"]["json_schema"]["schema"]["properties"])
        assert fields.index("speech_act") < fields.index("text")
        return result

    return choose


def test_two_receipts_and_one_explicit_answer(monkeypatch):
    with ThreadPoolExecutor(1) as pool:
        gate = company.WalkingTable(pool, activities=True)
        player = seat()
        first, ops = think(monkeypatch, player, scene(), proposal("MOVE south"), gate=gate)
        assert ops[0]["action"] == SOUTH and "text" not in ops[0]
        assert first["intent_admitted"] == first["step_speech_queued"] == 1
        assert player["pending_replies"] and "answered" not in player
        second, ops = think(monkeypatch, player, scene(0), proposal("say"), gate=gate)
        assert len(ops) == 1 and ops[0]["text"] == WORDS
        assert second["intent_linked_reply"] == second["intent_delivered"] == 1
        assert player["settled_occurrences"] == ["heard1"]
        assert not player["pending_replies"]


def test_untargeted_remark_cannot_settle_a_question(monkeypatch):
    player = seat()
    with ThreadPoolExecutor(1) as pool:
        gate = company.WalkingTable(pool, activities=True)
        counts, ops = think(
            monkeypatch,
            player,
            scene(),
            proposal("say", "share", "", "The harbor smells of salt."),
            gate=gate,
        )
    assert ops and counts["intent_delivered"] == 1
    assert not counts.get("reply_committed") and not player.get("answered")
    assert player["pending_replies"][0]["occurrence"] == "heard1"


def test_defer_preserves_the_original_question_and_subject(monkeypatch):
    player = seat()

    def defer(state, name, ctx, opts, default, models):
        assert ctx["pending_intent"]["subject"] == "song"
        assert not read_plan(
            ctx,
            name,
            dict(intent_choice="resume", subject="bridge", speech_act="reply", intended="Torren"),
            True,
        )
        return propose(
            client_reply(action="PASS", text="", intent_choice="defer"), name, ctx, opts, 34
        )

    with ThreadPoolExecutor(1) as pool:
        gate = company.WalkingTable(pool, activities=True)
        think(monkeypatch, player, scene(), proposal("MOVE south"), gate=gate)
        gate.remarks.clear()
        gate.dialogues["Lark"].interrupt({})
        counts, ops = think(monkeypatch, player, scene(0), defer, gate=gate)
        assert not ops and counts["intent_deferred"] == 1
        assert player["pending_replies"][0]["occurrence"] == "heard1"
        assert not player.get("settled_occurrences")


def test_bad_target_does_not_cancel_motion(monkeypatch):
    with ThreadPoolExecutor(1) as pool:
        gate = company.WalkingTable(pool, activities=True)
        counts, ops = think(
            monkeypatch, seat(), scene(), proposal("MOVE south", who="Lark"), gate=gate
        )
        assert ops[0]["action"] == SOUTH and not gate.remarks
        assert counts["intent_malformed"] == 1 and not counts.get("listen_requested")


def context():
    return dict(
        name="Lark",
        likely_clear_at={"Torren": "normal"},
        job={"stage": "crossing"},
        asked_by="Torren",
        question_for_you=ASK,
    )


@pytest.mark.parametrize(
    "outcome", ["resume", "withdraw", "change", "repeat", "separated", "timeout"]
)
def test_interruptions_retain_only_purpose_and_require_the_same_source(outcome):
    book = Conversation()
    view = scene()
    player = dict(
        focused_occurrence="heard1",
        pending_replies=[dict(speaker="Torren", text=ASK, occurrence="heard1", source="listener")],
    )
    ctx = context()
    counts = {}
    book.offer(view, player, ctx, counts)
    plan = dict(intent_choice="new", speech_act="reply", intended="Torren", subject="song")
    assert read_plan(ctx, "Lark", plan, True)
    assert book.choose(view, player, ctx, WORDS, counts)
    assert book.current(view, player, ctx)
    if outcome == "timeout":
        counts["speech_uncertain"] = 1
        book.settle_turn(counts, False)
        assert not book.pending and counts["intent_cancelled"] == 1
        return
    book.interrupt(counts)
    assert WORDS not in str(book.pending)
    if outcome == "change":
        view["speech_references"] = {k: "another" for k in view["speech_references"]}
    if outcome == "repeat":
        player["focused_occurrence"] = "heard2"
    if outcome == "separated":
        ctx["likely_clear_at"] = {}
    fresh = context() if outcome != "separated" else dict(ctx)
    book.offer(view, player, fresh, counts)
    if outcome in {"repeat", "change", "separated"}:
        assert "pending_intent" not in fresh
        book.close(counts, "control")
        assert counts["intent_control"] == 1
        return
    assert fresh["pending_intent"] == dict(purpose="reply", to="Torren", subject="song")
    assert "heard1" not in str(fresh)
    if outcome == "withdraw":
        assert read_plan(fresh, "Lark", dict(intent_choice="withdraw"), False)
        assert book.choose(view, player, fresh, "", counts)
        assert counts["intent_withdrawn"] == 1 and not book.pending
        return
    assert read_plan(fresh, "Lark", dict(plan, intent_choice="resume"), True)
    assert book.choose(view, player, fresh, "Torren, I learned it at home.", counts)
    assert book.receipt(counts)
    assert counts["intent_repaired"] == counts["intent_delivered"] == counts["intent_admitted"] == 1


def test_overlapping_drafts_do_not_take_an_unrelated_floor():
    with ThreadPoolExecutor(1) as pool:
        gate = company.WalkingTable(pool, activities=True)
        with gate.discussion({"Serev", "Nera"}, Event(), mixed=True, coordinated=True):
            with gate.discussion(
                {"Lark", "Nera"}, Event(), optional=True, coordinated=True
            ) as same:
                assert same == "occupied"
            with gate.discussion(
                {"Cinder", "Vesper"}, Event(), optional=True, coordinated=True
            ) as other:
                assert other == "ready"


@pytest.mark.parametrize("words", [WORDS, ""])
def test_busy_floor_does_not_strip_words_or_invent_a_line(monkeypatch, words):
    from tests.unit.kernel.test_lantern_memory import road

    view = road()
    view["speech_references"] = {view["scene"]["surroundings"][1]["reference"]: "listener"}

    def choose(state, name, ctx, opts, default, models):
        assert ctx["step_only_voice"] and "say" not in opts
        client = client_reply(
            action="MOVE south",
            text=words,
            speak_during_step=True,
            intent_choice="new",
            speech_act="social",
            subject="song",
            intended="Torren",
        )
        result = propose(client, name, ctx, opts, 34)
        payload = json.loads(client._chat.call_args.args[0])
        fields = payload["response_format"]["json_schema"]["schema"]["properties"]
        assert "reply" not in fields["speech_act"]["enum"]
        return result

    player = seat()
    with ThreadPoolExecutor(1) as pool:
        gate = company.WalkingTable(pool, activities=True)
        with gate.discussion({"Lark", "Torren"}, Event()):
            counts, ops = think(monkeypatch, player, view, choose, gate=gate)
        assert len(ops) == 1 and ops[0]["action"] == SOUTH and "text" not in ops[0]
        assert counts["intent_admitted"] == 1
        if words:
            assert counts["step_speech_queued"] == 1 and gate.remarks["Lark"].words == words
        else:
            assert counts["listen_after_step"] == 1 and not gate.remarks


def test_comment_about_a_statement_does_not_require_a_question():
    ctx = dict(
        conversation_mode=True,
        heard=[dict(speaker="Torren", text="A fine view.")],
        job={},
        likely_clear_at={"Torren": "normal"},
    )
    client = client_reply(
        action="say",
        text="The harbor is lovely.",
        intent_choice="new",
        speech_act="social",
        subject="view",
        intended="Torren",
    )
    assert propose(client, "Lark", ctx, ["say", "WAIT"], 34) == ("say", "The harbor is lovely.")
    fields = json.loads(client._chat.call_args.args[0])["response_format"]["json_schema"]["schema"][
        "properties"
    ]
    assert "reply" not in fields["speech_act"]["enum"]
    assert not ctx.get("asked_by")
