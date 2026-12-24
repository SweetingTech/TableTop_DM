"""Speaker-side estimates, overlapping drafts and voluntary rally departures."""

from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from threading import Event
from unittest.mock import Mock

import pytest

from kernel.lantern.company import WalkingTable, review_choice
from kernel.lantern.director import propose
from kernel.lantern.hearing import add_hearing, missed_address, reach
from kernel.lantern.memory import retire
from kernel.lantern.scenes import resources
from tests.unit.kernel.test_lantern_memory import SOUTH, road, seat, think
from tests.unit.kernel.test_lantern_navigation import client_reply

pytestmark = pytest.mark.unit
ASK = "Torren, where did you leave your hammer?"


def companion(steps):
    view = road(0)
    view["scene"]["surroundings"][1]["position"]["x"] = 5 + steps
    view["speech_actions"].extend(
        f"Say {intent} in a {volume} voice"
        for intent in ("ask", "greet")
        for volume in ("loud", "shout")
    )
    return view


@pytest.mark.parametrize(
    "steps,volume",
    [(2, "normal"), (3, "loud"), (5, "loud"), (6, "shout"), (16, "shout"), (17, "uncertain")],
)
def test_quiet_level_ground_is_an_estimate_not_an_acl(steps, volume):
    view = companion(steps)
    assert reach(view) == {"Torren": volume}
    assert missed_address(view, "I wonder if Torren has a hammer.", "normal") is None
    assert bool(missed_address(view, ASK, "normal")) == (steps > 2)
    assert bool(missed_address(view, ASK, "shout")) == (steps > 16)


def test_ambiguous_hidden_or_different_level_do_not_imply_delivery():
    view = companion(1)
    rows = view["scene"]["surroundings"]
    rows.append(dict(rows[1], reference="stranger"))
    assert not reach(view)
    rows.pop()
    rows[1]["position"]["z"] = 2
    assert not reach(view)
    rows[1].pop("name")
    assert not reach(view)
    assert missed_address(view, ASK, "shout") == "Torren"


def speak(voice, *, moving=False):
    def pick(state, name, ctx, options, default, models):
        assert ctx["likely_clear_at"]["Torren"] == "loud"
        assert ctx["voice_options"] == ["normal", "loud", "shout"]
        client = client_reply(
            action="MOVE south" if moving else "say",
            text=ASK,
            voice=voice,
            speak_during_step=moving,
        )
        return propose(client, name, ctx, options, 2)

    return pick


def test_hosted_voice_requires_choice_and_matching_receipt(monkeypatch):
    player, view = seat(), companion(4)
    oil, acts = think(monkeypatch, player, view, speak("loud"))
    assert acts[0]["action"] == "Say ask in a loud voice"
    assert oil["speech_loud"] == oil["speech_committed"] == 1
    assert "uncertain_call" not in player["working"]
    assert "actor:Torren" not in resources("Lark", companion(12), "say")
    assert "actor:Torren" in resources("Lark", companion(12), "say", "loud")
    assert "actor:Torren" in resources("Lark", companion(24), "say", "shout")


def test_soft_call_is_never_auto_promoted_and_distance_warning_is_bounded(monkeypatch):
    player, view = seat(), companion(4)
    oil, acts = think(monkeypatch, player, view, speak("normal"))
    assert acts[0]["action"] == "Say ask in a normal voice"
    assert oil["speech_maybe_missed"] == 1
    assert player["working"]["uncertain_call"]["to"] == "Torren"
    pick = Mock(return_value=("WAIT", ""))
    for i in range(3):
        _, acts = think(monkeypatch, player, companion(1), pick)
        assert not acts
        assert ("possibly_missed" in pick.call_args.args[2]) == (i < 2)
    retire(player)
    assert "working" not in player


def test_direct_address_rechecked_on_range_change_even_inside_audience(monkeypatch):
    old, new = companion(2), companion(3)
    new["turn"] = "next"
    assert review_choice(old, new, "say", ASK) == (None, "range")
    assert review_choice(old, new, "say", ASK, "loud") == ("say", "rebound")
    player = seat()
    oil, _ = think(monkeypatch, player, old, Mock(return_value=("say", ASK)), reject=new)
    assert oil["speech_stale"] == 1 and player["revisit_exchange"]
    assert "uncertain_call" not in player["working"] and "recent_lines" not in player
    pick = Mock(return_value=("WAIT", ""))
    _, acts = think(monkeypatch, player, new, pick)
    ctx = pick.call_args.args[2]
    assert ctx["wanted_to_address"] == "Torren" and ctx["likely_clear_at"]["Torren"] == "loud"
    assert not acts and ASK not in str(ctx)


def test_unoffered_volume_cannot_be_sent():
    view = companion(3)
    view["speech_actions"].remove("Say ask in a loud voice")
    ctx = {}
    add_hearing(view, seat(), ctx)
    assert ctx["voice_options"] == ["normal", "shout"]
    with pytest.raises(ValueError, match="voice unavailable"):
        propose(client_reply(action="say", voice="loud", text=ASK), "Lark", ctx, ["say"], 1)


def test_step_keeps_selected_volume_and_requires_two_independent_receipts(monkeypatch):
    player, view = seat(), companion(4)
    with ThreadPoolExecutor(1) as pool:
        gate = WalkingTable(pool)
        _, acts = think(monkeypatch, player, view, speak("loud", moving=True), gate=gate)
        assert acts[0]["action"] == SOUTH and "text" not in acts[0]
        after = deepcopy(view)
        after["scene"]["surroundings"][0]["position"]["y"] += 1
        after["turn"] = "next"
        oil, acts = think(monkeypatch, player, after, Mock(side_effect=AssertionError), gate=gate)
        assert oil["walking_spoken"] == oil["speech_loud"] == 1
        assert acts[0]["action"] == "Say ask in a loud voice" and acts[0]["text"] == ASK


def test_live_mixed_draft_protects_only_the_overlapping_conversation(monkeypatch):
    with ThreadPoolExecutor(1) as pool:
        gate = WalkingTable(pool)

        def decide(state, name, ctx, opts, default, models):
            assert "say" in opts and "MOVE south" in opts
            mixed = dict(optional=True, mixed=True, limit=2)
            with gate.discussion({"Lark", "Nera"}, Event(), **mixed) as neighbour:
                assert neighbour == "ready"
                with gate.discussion({"Lark", "Cinder"}, Event(), **mixed) as crowded:
                    assert crowded == "occupied"
                with gate.discussion({"Lark"}, Event(), optional=True, limit=2) as reply:
                    assert reply == "ready"
            with gate.discussion({"Serev", "Cinder"}, Event(), optional=True) as other:
                assert other == "ready"
            with gate.reserve({"actor:Torren"}, gate.snapshot()) as changed:
                assert not changed
            return "WAIT", ""

        think(monkeypatch, seat(), companion(1), decide, gate=gate)
        assert not gate.talking


def rally():
    view = companion(1)
    scene = view["scene"]
    scene["escort"].update(
        stage="crossing", mustering=True, traveller_here=dict(x=5, y=0), own=["join", "rally"]
    )
    scene["destinations"].extend(
        [
            dict(name="Crossing", key="here", here=True, x=5, y=0, continuing=False, steps=[]),
            dict(
                name="Brook",
                key="side",
                here=False,
                x=5,
                y=-3,
                continuing=False,
                steps=["Try to take one step north"],
            ),
        ]
    )
    player = seat()
    player.update(escort_stage="muster", exchanges=["muster"])
    return view, player


def test_first_time_detour_prompts_once_and_player_can_still_go(monkeypatch):
    view, player = rally()
    pick = Mock(return_value=("GO side", ""))
    oil, acts = think(monkeypatch, player, view, pick)
    assert not acts and oil["rally_checks"] == 1
    assert pick.call_args.args[2]["rally"]["already_rallied"]
    view["scene"]["destinations"][-1]["key"] = "new"
    pick.return_value = ("GO new", "")
    oil, acts = think(monkeypatch, player, view, pick)
    assert pick.call_args.args[2]["rally"]["considering_departure"]["name"] == "Brook"
    assert oil["rally_reconsidered"] == 1 and acts[0]["destination"] == "new"


@pytest.mark.parametrize("choice", ["MOVE south", "GO quay", "WAIT"])
def test_waiting_or_onward_travel_is_not_a_rally_detour(monkeypatch, choice):
    view, player = rally()
    oil, acts = think(monkeypatch, player, view, Mock(return_value=(choice, "")))
    assert "rally_checks" not in oil and bool(acts) == (choice != "WAIT")


@pytest.mark.parametrize("choice", ["GO side", "GO quay", "MOVE north"])
def test_early_arrival_notices_departure_without_promoting_a_promise(monkeypatch, choice):
    view, player = rally()
    view["scene"]["escort"].update(stage="outbound", mustering=False, own=[])
    view["actions"].append("Escort · Join the escort")
    player.update(
        escort_stage="outbound",
        exchanges=["outbound"],
        recent_lines=["I will join your escort."],
    )
    pick = Mock(return_value=(choice, ""))
    oil, acts = think(monkeypatch, player, view, pick)
    ctx = pick.call_args.args[2]
    assert not acts and oil["rally_checks"] == 1
    assert ctx["rally"]["before_crossing"] and "responsibility" not in ctx
    assert "You have not joined" in ctx["goal"]
    pick.return_value = ("WAIT", "")
    _, acts = think(monkeypatch, player, view, pick)
    assert not acts and "rally_check" not in player
    assert not view["scene"]["escort"]["own"]


def test_same_identified_listener_can_cross_inspection_distance_but_not_be_replaced():
    old, new = companion(2), companion(3)
    old["speech_references"] = new["speech_references"] = {"friend": "known"}
    old["scene"]["surroundings"][1]["status"] = "ACTIVE"
    new["turn"] = "later"
    assert review_choice(old, new, "say", ASK, "loud") == ("say", "rebound")
    assert review_choice(old, new, "say", ASK) == (None, "range")
    new["speech_references"] = {"friend": "other"}
    assert review_choice(old, new, "say", ASK, "loud") == (None, "audience")


def test_group_question_cannot_count_a_bystander_as_a_companion(monkeypatch):
    view, player = companion(4), seat()
    view["scene"]["surroundings"].append(
        dict(reference="innkeeper", name="Mira", position=dict(x=5, y=0, area="road"))
    )
    line = "I'm on my way, anyone with me?"
    pick = Mock(return_value=("say", line))
    oil, _ = think(monkeypatch, player, view, pick)
    assert "group_call" in pick.call_args.args[2]
    assert missed_address(view, line, "loud") is None
    assert oil["speech_maybe_missed"] == 1
    assert player["working"]["uncertain_call"]["to"] == "companions"
    view["scene"]["escort"]["traveller"] = "Princess Elara"
    assert missed_address(view, "Princess Elara, wait!", "loud") == "Princess Elara"


def test_confirmed_onward_trip_does_not_suggest_return_to_the_muster(monkeypatch):
    view, player = rally()
    view["scene"]["surroundings"][0]["position"]["y"] = 1
    crossing = view["scene"]["destinations"][1]
    crossing.update(here=False, steps=["Try to take one step north"])
    player["working"] = dict(trip=dict(name="Quay", area="road", z=0, x=5, y=4))
    pick = Mock(return_value=("WAIT", ""))
    _, acts = think(monkeypatch, player, view, pick)
    ctx = pick.call_args.args[2]
    assert not acts and ctx["destination"] == ctx["personal_destination"] == "Quay"
    assert ctx["suggested_route"] is None and ctx["rally"]["meeting"] == "Crossing"
    assert "GO here" in pick.call_args.args[3]


def test_return_over_a_tile_is_visible_despite_a_change_of_leg(monkeypatch):
    view, player = rally()
    pick = Mock(return_value=("WAIT", ""))
    for y in (0, -1, 0):
        view["scene"]["surroundings"][0]["position"]["y"] = y
        player.pop("leg", None)
        think(monkeypatch, player, view, pick)
    ctx, opts = pick.call_args.args[2:4]
    assert "MOVE north" in opts and "WAIT" in opts
    assert ctx["recent_return"]["would_repeat"] == ["MOVE north"]
    assert ctx["recent_return"]["visits"] == 2
    retire(player)
    assert "working" not in player
