"""The player's chosen footstep is predictable. An interruption is not."""

import json
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from threading import Event
from unittest.mock import Mock

import pytest

from kernel.lantern import company
from kernel.lantern.director import propose
from kernel.lantern.hearing import add_hearing, step_forecast
from kernel.lantern.speaking import FairSpeakingTurns
from tests.unit.kernel.test_lantern_memory import SOUTH, road, seat, think
from tests.unit.kernel.test_lantern_navigation import client_reply
from tests.unit.kernel.test_lantern_speaking import exchange, pick
from tests.unit.kernel.test_lantern_walk_and_talk import WORDS, moving_choice

pytestmark = pytest.mark.unit
# The shared fixture's question mentions the smith. Use a line unrelated
# to the named bystander so each interruption test checks its own cause.
TO_TORREN = "Torren, how was your morning?"


def crossing():
    before, after = road(-1), road(0)
    for v in (before, after):
        v["scene"]["escort"].update(traveller_here=dict(x=5, y=2), near=v is after)
    return before, after


def bystander(before, after, y=-9):
    for v, ref in ((before, "person-7"), (after, "person-3")):
        v["scene"]["surroundings"].append(
            dict(reference=ref, name="Smith", position=dict(area="road", x=5, y=y))
        )
        v["speech_references"] = {ref: "stable-observed-person"}


def remark(initial, words=TO_TORREN):
    with ThreadPoolExecutor(1) as pool:
        gate = company.WalkingTable(pool)
        assert gate.remember_step("Lark", initial, "GO quay", words)
        return gate.remarks["Lark"]


def test_crossing_known_radius_keeps_the_line_on_a_new_turn_without_a_new_decision(monkeypatch):
    before, after = crossing()
    original = deepcopy(before)
    player = seat()
    with ThreadPoolExecutor(1) as pool:
        gate = company.WalkingTable(pool)
        pick = Mock(side_effect=moving_choice())
        stats, acts = think(monkeypatch, player, before, pick, gate=gate)
        ctx = pick.call_args.args[2]
        assert ctx["after_step_changes"]["south"]["near_traveller"] is True
        assert ctx["places"][0]["first_step"] == "south"
        assert stats["step_speech_queued"] == 1 and "text" not in acts[0]
        stats, acts = think(monkeypatch, player, after, pick, gate=gate)
        assert stats["step_verified_escort"] == stats["step_speech_committed"] == 1
        assert len(acts) == 1 and acts[0]["turn"] == after["turn"] and acts[0]["text"] == WORDS
        pick.assert_called_once()
        assert before == original


def test_forecast_estimates_voice_without_moving_anyone_or_revealing_identity_keys():
    view, after = crossing()
    bystander(view, after)
    view["scene"]["surroundings"][1]["position"].update(x=5, y=-3)
    view["speech_actions"].extend(f"Say {intent} in a loud voice" for intent in ("ask", "greet"))
    original = deepcopy(view)
    ctx = company.travel_context(view)
    ctx.update(job=view["scene"]["escort"])
    add_hearing(view, {}, ctx)
    step_forecast(view, ctx, ["MOVE south", "GO quay"])
    assert ctx["likely_clear_at"]["Torren"] == "normal"
    assert ctx["after_step_changes"]["south"]["Torren"] == "loud"
    assert ctx["voice_options"] == ["normal", "loud"]
    assert "stable-observed-person" not in str(ctx)
    assert view == original


def test_a_step_past_a_still_visible_bystander_is_distinct_from_losing_the_listener():
    before, after = crossing()
    bystander(before, after)
    stats = {}
    assert company.speech_change(before, after, after_step=True) == "audience"
    assert remark(before).changed(after, stats) is None
    assert stats == {"step_verified_audience": 1}
    after["scene"]["surroundings"].pop()
    assert remark(before).changed(after) == "audience"


@pytest.mark.parametrize("words", ["Smith, wait!", "Hold up, SMITH.", "Are you with us, Smith?"])
def test_keep_the_last_named_listener_even_outside_the_company(words):
    before, after = crossing()
    bystander(before, after)
    assert remark(before, words).changed(after) == "audience"


@pytest.mark.parametrize(
    "reason",
    [
        "warning",
        "injury",
        "newcomer",
        "swap",
        "moved",
        "missing_ref",
        "new_work",
        "hold",
        "stage",
        "speaker",
        "guest",
        "voice",
        "danger",
        "approach",
        "range",
        "target",
    ],
)
def test_geometric_prediction_never_excuses_another_change(reason):
    before, after = crossing()
    bystander(before, after, 8 if reason == "approach" else -9)
    scene = after["scene"]
    extra = scene["surroundings"][-1]
    words = TO_TORREN
    match reason:
        case "warning":
            after["speech_revision"] = "another warning"
        case "injury":
            extra["status"] = "DEFEATED"
        case "newcomer":
            scene["surroundings"].append(dict(scene["surroundings"][1], reference="new"))
        case "swap":
            after["speech_references"]["person-3"] = "different-person"
        case "moved":
            extra["position"]["y"] -= 1
        case "missing_ref":
            before.pop("speech_references")
        case "new_work":
            scene["escort"]["witnessed_work"] = [dict(worker="Torren", completed="Rallied")]
        case "hold":
            scene["escort"]["waiting"] = True
        case "stage":
            scene["escort"]["stage"] = "standoff"
        case "speaker":
            scene["identity"]["name"] = "Nera"
        case "guest":
            scene["escort"]["traveller_here"]["x"] -= 1
        case "voice":
            after["speech_actions"] = []
        case "danger":
            scene["travel_interrupted"] = True
        case "range":
            for v in (before, after):
                v["scene"]["surroundings"][1]["position"].update(x=5, y=-3)
        case "target":
            for v in (before, after):
                v["scene"]["surroundings"][-1]["name"] = "Nera"
            words = "Nera, how did you meet Torren?"
    assert remark(before, words).changed(after)


def approaching():
    old = road()
    old["scene"]["escort"].update(stage="crossing", traveller_here={"x": 5, "y": 1})
    old["scene"]["heard_speech"] = []
    old["speech_references"] = {"friend": "stable"}
    friend = old["scene"]["surroundings"][1]
    friend["position"].update(x=6, y=-1)
    now = deepcopy(old)
    now["turn"] = "fresh"
    now["scene"]["surroundings"][1]["position"]["y"] = 0
    return old, now


@pytest.mark.parametrize(
    "change",
    [
        "alongside",
        "guard_left",
        "warning",
        "new_controller",
        "replacement",
        "unavailable",
        "new_stage",
        "injury",
        "blocked",
        "handoff",
        "attack",
        "hold",
    ],
)
def test_only_safe_progress_survives_fresh_guard_arrival(change):
    old, now = approaching()
    scene = now["scene"]
    peer = scene["surroundings"][1]
    if change == "guard_left":
        old, now = now, old
    elif change == "warning":
        scene["heard_speech"].append(dict(speaker="Torren", text="Stop!"))
    elif change == "new_controller":
        now["control_ref"] = "other"
    elif change == "replacement":
        now["speech_references"]["friend"] = "substitute"
    elif change == "unavailable":
        now["actions"].remove(SOUTH)
    elif change == "new_stage":
        scene["escort"]["stage"] = "standoff"
    elif change == "injury":
        peer.update(health=1, max_health=7)
    elif change == "blocked":
        peer["position"]["x"] = 5
    elif change == "handoff":
        peer["guarded"] = True
    elif change == "attack":
        now["actions"].append("Take a defensive guard")
    elif change == "hold":
        scene["escort"]["waiting"] = True
    original = deepcopy((old, now))
    assert (company.review_choice(old, now, "MOVE south", travelling=True)[0] == "MOVE south") == (
        change == "alongside"
    )
    assert old == original[0] and now == original[1]
    if change == "alongside":
        assert company.review_choice(old, now, "MOVE south") == (None, "coverage")
        assert company.review_choice(old, now, "say", "I am alone.", travelling=True)[0] is None


def test_shift_rechecks_real_step_and_never_sends_conditional_words(monkeypatch):
    old, now = approaching()
    execute = Mock(return_value=True)
    monkeypatch.setattr(company, "execute", execute)
    s = {"phase": "Escort", "oil": {"step_line_selected": 1}}
    with ThreadPoolExecutor(1) as pool:
        gate = company.WalkingTable(pool, activities=True, turns=FairSpeakingTurns())
        with gate.reserve({"actor:Lark"}, 0):
            pass
        monkeypatch.setattr(company, "observe", Mock(return_value=now))
        assert company.submit_choice(
            s, Mock(), "Lark", old, "MOVE south", "", Event(), gate, 0, None
        )
    assert execute.call_args.args[3] is now
    assert execute.call_args.args[4] == ("MOVE south", "")
    assert s["oil"]["rechecked_paired_companion"] == 1


@pytest.mark.parametrize("listen", [True, False])
def test_busy_listener_makes_an_independent_choice_without_reserving_a_line(monkeypatch, listen):
    turns = FairSpeakingTurns()
    player = seat()

    def move(state, name, ctx, opts, default, models):
        assert "say" not in opts and ctx["listen_on_move"]
        client = client_reply(action="MOVE south", text="", listen_after_step=listen)
        result = propose(client, name, ctx, opts, 17)
        schema = json.loads(client._chat.call_args.args[0])["response_format"]["json_schema"][
            "schema"
        ]
        assert "listen_after_step" in schema["required"]
        assert "speak_during_step" not in schema["properties"]
        return result

    with ThreadPoolExecutor(1) as pool, turns.claim({"actor:Torren"}, turns.clock()):
        gate = company.WalkingTable(pool, activities=True, turns=turns)
        counts, acts = think(monkeypatch, player, exchange(), move, gate=gate)
        assert ("Lark" in gate.listening) == listen
        assert not gate.remarks and not turns.thinking
        assert counts.get("listen_while_busy", 0) == int(listen)
        assert len(acts) == 1 and acts[0]["action"] == SOUTH and "text" not in acts[0]
        assert player["pending_replies"]


def test_selected_question_survives_a_real_step_and_settles_only_after_hearing(monkeypatch):
    player = seat()
    with ThreadPoolExecutor(1) as pool:
        gate = company.WalkingTable(pool, activities=True, turns=FairSpeakingTurns())
        first, acts = think(
            monkeypatch, player, exchange(), pick("original", "reply", "MOVE south"), gate=gate
        )
        assert first["step_speech_queued"] == 1 and "text" not in acts[0]
        assert player["pending_replies"]
        later, acts = think(
            monkeypatch, player, exchange(0), Mock(side_effect=AssertionError), gate=gate
        )
        assert later["walking_spoken"] == later["step_speech_committed"] == 1
        assert acts[0]["text"] == "Torren, I hear you."
        assert not player.get("pending_replies")
