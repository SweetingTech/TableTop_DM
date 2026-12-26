"""Use actual player menus and receipts, with no role-specific choices in the host."""

import json
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from threading import Event
from unittest.mock import Mock

import pytest

from kernel.api.lantern import public
from kernel.lantern import company
from kernel.lantern.coordination import escort_plan
from kernel.lantern.director import propose
from kernel.lantern.game import CAST, concept
from kernel.lantern.recall import conversation_context
from tests.unit.kernel.test_lantern_memory import road, seat, think
from tests.unit.kernel.test_lantern_navigation import client_reply
from tests.unit.kernel.test_lantern_road_dialogue import ASK, WORDS, asked

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("name", sorted(CAST))
def test_actor_owns_their_voice_and_can_pass(name):
    card = concept(name)
    friend = "Cinder" if name != "Cinder" else "Vesper"
    ctx = dict(
        name=name,
        card=dict(
            name=name, backstory=card["backstory"], bonds=[card["bond"]], motives=[card["motive"]]
        ),
        likely_clear_at={
            name: "normal",
            friend: "normal",
            "Serev": "shout",
            "Unidentified": "normal",
        },
        job=dict(
            traveller="Traveller",
            stage="outbound",
            witnessed_work=[dict(worker=friend, completed="Offered assistance", other="excluded")],
        ),
        discussion="outbound",
    )
    actor = dict(
        answered=[dict(speaker=friend, asked="Old request", you_said="That was kind.")],
        key="not part of a prompt",
    )
    conversation_context(ctx, actor)
    before = deepcopy(ctx)
    client = client_reply(action="PASS", text="")
    assert propose(client, name, ctx, ["say", "PASS"], 5) == ("PASS", "")
    guide, prompt, _ = client._payload.call_args.args
    shown = json.loads(prompt)["scene"]
    assert ctx == before and shown["card"]["backstory"] == card["backstory"]
    assert "stay quiet" in guide
    assert f"You are {name}." in guide
    assert shown["conversation"]["can_talk_with"] == [friend]
    assert shown["conversation"]["you_saw"] == dict(worker=friend, completed="Offered assistance")
    assert shown["conversation"]["past_reply"] == dict(to=friend, you_said="That was kind.")
    assert ("in_your_bonds" in shown["conversation"]) == (name == "Vesper")
    assert "Old request" not in prompt and actor["key"] not in prompt


@pytest.mark.parametrize("change", ["distant", "danger", "other_job", "empty"])
def test_no_invented_topic_or_private_memory_without_context(change):
    ctx = dict(
        name="Vesper",
        card=dict(bonds=["Cinder"]),
        likely_clear_at={"Cinder": "normal"},
        job=dict(traveller="Elara"),
    )
    if change == "danger":
        ctx["danger"] = True
    if change == "distant":
        ctx["likely_clear_at"]["Cinder"] = "loud"
    if change == "other_job":
        ctx["job"].clear()
    if change == "empty":
        ctx["card"].clear()
    conversation_context(ctx, {})
    assert "conversation" not in ctx


@pytest.mark.parametrize("action", ["say", "PASS", "MOVE south"])
def test_new_question_can_interrupt_quiet_turn_without_directing_the_answer(monkeypatch, action):
    player = seat(act_next=True)
    chooser = Mock(return_value=(action, WORDS if action == "say" else ""))
    with ThreadPoolExecutor(1) as pool:
        gate = company.WalkingTable(pool)
        stats, ops = think(monkeypatch, player, asked(0), chooser, gate=gate)
    assert stats["reply_reopened"] == stats["direct_question_offered"] == 1
    ctx, opts = chooser.call_args.args[2:4]
    assert ctx["question_for_you"] == ASK
    assert {"say", "PASS", "MOVE south"} <= set(opts)
    assert bool(stats.get("reply_committed")) == (action == "say")
    assert bool(player["pending_replies"]) == (action == "MOVE south")
    assert bool(ops) == (action != "PASS")
    assert len(ops) <= 1


@pytest.mark.parametrize(
    "change",
    [
        "already_seen",
        "pending",
        "distant",
        "other",
        "report",
        "unknown",
        "standoff",
        "previously_answered",
    ],
)
def test_no_reopened_question_for_other_context(change):
    player = seat(act_next=True)
    view = asked(0)
    row = view["scene"]["heard_speech"][0]
    if change == "already_seen":
        player["seen_questions"] = [row]
    if change == "pending":
        player["pending_replies"] = [row]
    if change == "previously_answered":
        player["last_question"] = ASK
    if change == "other":
        row["text"] = "Nera, is Lark here?"
    if change == "report":
        row["text"] = "Lark, I found a road."
    if change == "unknown":
        row["speaker"] = "Unknown"
    if change == "distant":
        view["scene"]["surroundings"][1]["position"]["x"] = 16
    if change == "standoff":
        view["scene"]["escort"]["stage"] = "standoff"
        player["escort_stage"] = "standoff"
    ctx, opts, _ = escort_plan(view, player, "Lark", False)
    assert "incoming_question" not in ctx and "say" not in opts


@pytest.mark.parametrize(
    "change",
    ["leaves", "new", "replaced", "injury", "warning", "listener", "no_identity", "tactical"],
)
def test_named_personal_line_may_lose_only_a_visible_incidental_companion(change):
    old = road(0)
    old["scene"]["surroundings"].append(
        dict(
            reference="other",
            name="Cinder",
            position=dict(old["scene"]["surroundings"][1]["position"], x=12),
        )
    )
    old["speech_references"] = {"other": "cinder-body"}
    new = deepcopy(old)
    new["turn"] = "second"
    row = new["scene"]["surroundings"][-1]
    row["position"]["x"] = 14
    line = WORDS
    if change == "new":
        old, new = new, old
    if change == "replaced":
        new["speech_references"]["other"] = "replacement"
    if change == "injury":
        row["status"] = "DEFEATED"
    if change == "warning":
        new["speech_revision"] = "warning"
    if change == "listener":
        new["scene"]["surroundings"][1]["position"]["x"] = 14
    if change == "no_identity":
        new.pop("speech_references")
    if change == "tactical":
        line = "Torren, cover my flank."
    choice, _ = company.review_choice(old, new, "say", line, personal_to="Torren")
    assert bool(choice) == (change == "leaves")
    assert not company.review_choice(old, new, "say", line)[0]


@pytest.mark.parametrize("mode", ["direct", "group", "distant", "danger", "ordinary"])
def test_only_deliberation_can_split_an_audience(mode):
    audience = {"Torren", "Lark", "Cinder", "Vesper", "Elara"}
    ctx = dict(
        likely_clear_at=dict(Torren="normal", Cinder="normal", Vesper="loud"),
        asked_by="Torren",
        question_for_you=ASK,
    )
    if mode == "group":
        ctx["group_call"] = True
    if mode == "danger":
        ctx["danger"] = True
    if mode == "distant":
        ctx["asked_by"] = "Vesper"
    if mode == "ordinary":
        del ctx["question_for_you"]
    original = audience.copy()
    draft = company.discussion_partners("Lark", audience, ctx)
    assert audience == original
    assert draft == ({"Lark", "Torren", "Cinder"} if mode in {"direct", "ordinary"} else original)


@pytest.mark.parametrize("kind", ["retry", "gathering", "mustering", "standoff", "safe"])
def test_contested_conversation_respects_every_listener_but_other_work_can_proceed(kind):
    audience = {"Lark", "Torren", "Vesper"}
    job = dict(at_gathering=kind == "gathering", mustering=kind == "mustering", stage=kind)
    ctx = dict(likely_clear_at=dict(Torren="normal", Vesper="loud"), job=job)
    assert (
        company.discussion_partners("Lark", audience, ctx, recovering=kind == "retry") == audience
    )


def test_interrupted_speaker_can_think_without_another_local_draft(monkeypatch):
    with ThreadPoolExecutor(1) as pool:
        gate = company.WalkingTable(pool)
        view = road(0)
        view["scene"]["surroundings"].append(
            dict(
                view["scene"]["surroundings"][1],
                name="Vesper",
                reference="other",
                position=dict(view["scene"]["surroundings"][1]["position"], x=11),
            )
        )

        def pick(state, name, ctx, opts, default, models):
            assert "say" in opts
            with gate.discussion(
                {"Vesper"}, Event(), optional=True, mixed=True, limit=2
            ) as competing:
                assert competing == "occupied"
            with gate.discussion({"Serev", "Nera"}, Event(), optional=True) as distant:
                assert distant == "ready"
            with gate.reserve({"actor:Torren"}, gate.snapshot()) as changed:
                assert not changed
            return "say", WORDS

        counts, ops = think(monkeypatch, seat(revisit_exchange="Torren"), view, pick, gate=gate)
        assert counts["speech_committed"] == len(ops) == 1
        assert not gate.talking


@pytest.mark.parametrize("flag,again", [(True, False), (False, False), (True, True)])
def test_player_can_choose_to_listen_after_an_uncrowded_step(flag, again):
    ctx = dict(
        name="Lark",
        moving_companions=["Torren"],
        after_listening=again,
        conversation=dict(can_talk_with=["Torren"]),
        job=dict(traveller="Elara"),
    )
    assert propose(
        client_reply(action="MOVE south", text="", speak_during_step=flag),
        "Lark",
        ctx,
        ["say", "MOVE south"],
        5,
    ) == ("MOVE south", "")
    assert bool(ctx.get("listen_after_step")) == (flag and not again)
    assert "step_line" not in ctx


def test_addressing_another_person_cannot_consume_an_open_question(monkeypatch):
    player = seat()
    view = asked(0)
    view["scene"]["surroundings"].append(
        dict(view["scene"]["surroundings"][1], name="Cinder", reference="other")
    )
    chooser = Mock(return_value=("say", "Cinder, did you grow up near the river?"))
    with ThreadPoolExecutor(1) as pool:
        stats, ops = think(monkeypatch, player, view, chooser, gate=company.WalkingTable(pool))
    assert len(ops) == 1 and stats["speech_committed"] == 1
    assert player["pending_replies"] == [dict(speaker="Torren", text=ASK)]
    assert "answered" not in player and "reply_committed" not in stats


def test_paired_aside_does_not_count_as_a_walking_answer(monkeypatch):
    player = seat()

    def scene(y):
        view = asked(y)
        rows = view["scene"]["surroundings"]
        rows.append(dict(rows[1], name="Cinder", reference="other"))
        return view

    line = "Cinder, did you grow up near the river?"

    def choose(state, name, ctx, opts, default, models):
        return propose(
            client_reply(action="MOVE south", text=line, speak_during_step=True), name, ctx, opts, 5
        )

    with ThreadPoolExecutor(1) as pool:
        gate = company.WalkingTable(pool)
        first, _ = think(monkeypatch, player, scene(-1), choose, gate=gate)
        assert first["exchange_step_queued"] == 1
        second, ops = think(
            monkeypatch, player, scene(0), Mock(side_effect=AssertionError), gate=gate
        )
    assert ops[0]["text"] == line and second["walking_spoken"] == 1
    assert "reply_committed" not in second and "walking_reply_committed" not in second
    assert player["pending_replies"] == [dict(speaker="Torren", text=ASK)]


@pytest.mark.parametrize("traveller", ["Princess Elara", "Captain Red Willow"])
@pytest.mark.parametrize("stage", ["quiet", "pending", "heard", "comment"])
def test_mentioned_teammate_is_not_the_addressee(traveller, stage):
    view = asked(0)
    view["scene"]["escort"]["traveller"] = traveller
    line = view["scene"]["heard_speech"][0]
    line["text"] = f"{traveller}, shall we pause a moment to let Lark catch up?"
    if stage == "comment":
        line["text"] = f"{traveller}, Lark is coming."
    player = seat(act_next=stage == "quiet")
    if stage == "pending":
        player["pending_replies"] = [line]
    ctx, opts, _ = escort_plan(view, player, "Lark", False)
    assert line in ctx["heard"]
    assert "incoming_question" not in ctx and "question_for_you" not in ctx
    assert not ctx.get("said_to_you") and not player.get("pending_replies")
    assert ("say" in opts) == (stage != "quiet")


def test_mentioning_the_traveller_does_not_suppress_a_question_for_a_companion():
    view = asked(0)
    view["scene"]["escort"]["traveller"] = "Captain Red Willow"
    question = "Lark, can you see Captain Red Willow?"
    view["scene"]["heard_speech"][0]["text"] = question
    ctx, opts, _ = escort_plan(view, seat(act_next=True), "Lark", False)
    assert "say" in opts and ctx["question_for_you"] == question and ctx["incoming_question"]


@pytest.mark.parametrize("label", ["normal", "LOUD", " Shout "])
def test_volume_is_neither_dialogue_nor_a_listen_request(label):
    ctx = dict(
        name="Lark", job=dict(traveller="Elara"), moving_companions=["Torren"], step_only_voice=True
    )
    opts = ["MOVE south", "say", "WAIT"]
    with pytest.raises(ValueError, match="invalid spoken"):
        propose(client_reply(action="say", text=label), "Lark", ctx, opts, 5)
    assert propose(
        client_reply(action="MOVE south", text=label, speak_during_step=True), "Lark", ctx, opts, 6
    ) == ("MOVE south", "")
    assert "step_line" not in ctx and "listen_after_step" not in ctx


def test_diagnostics_record_no_words_and_do_not_reach_the_public_scene():
    table = dict(phase="Escort", seats={})
    for name in ["Lark", "Torren", "Torren"]:
        oil = (
            {"speech_chosen": 1, "speech_stale": 1, "stale_conversation": 1}
            if name == "Lark"
            else {"speech_chosen": 1, "speech_committed": 1}
        )
        local = dict(oil=oil, seats={name: dict(recent_lines=["unpublished"])})
        company.collect(table, name, company.Result(local, 0))
    assert table["conversation_counts"]["Torren"]["speech_committed"] == 2
    assert table["conversation_counts"]["Lark"]["stale_conversation"] == 1
    assert "unpublished" not in json.dumps(table["conversation_counts"])
    assert "conversation_counts" not in public(table)
