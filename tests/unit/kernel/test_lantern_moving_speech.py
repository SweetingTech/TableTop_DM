"""The player's chosen footstep is predictable. An interruption is not."""

from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from unittest.mock import Mock

import pytest

from kernel.lantern import company
from kernel.lantern.hearing import add_hearing, step_forecast
from tests.unit.kernel.test_lantern_memory import road, seat, think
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
