"""A remark can invite a journey. It cannot silently select an unrelated route."""

import json
from copy import deepcopy
from unittest.mock import Mock

import pytest

from kernel.lantern.coordination import escort_plan
from kernel.lantern.director import propose
from kernel.lantern.intent import offer_follow_up, player_operation, reconsider, retain_follow_up
from kernel.lantern.memory import accepted_trip, observe_memory, reconsider_detour
from kernel.lantern.navigation import bearing, named_menu, recheck_heading
from kernel.lantern.recall import reconsider_return
from tests.unit.kernel.test_lantern_decisions import quay, seat, think

pytestmark = pytest.mark.unit


def crossing():
    v = quay(route="route-7", y=0)
    scene = v["scene"]
    scene["escort"].update(
        stage="outbound",
        route=["Hearth", "East Causeway", "South Port"],
        traveller_here=dict(x=5, y=-1),
        own=[],
    )
    scene["destinations"][1]["name"] = "Harbor Forge"
    scene["heard_speech"] = []
    return v


def test_repeated_crossing_survives_separation_and_rekey_but_stays_optional():
    player = {}
    view = crossing()
    scene = view["scene"]
    here, forge = scene["destinations"]
    here.update(name="East Causeway", y=0, here=True)
    escort_plan(view, player, "Lark", False)
    scene["escort"].pop("stage")
    scene["escort"].pop("traveller_here")
    scene["surroundings"][0]["position"].update(x=forge["x"], y=forge["y"])
    forge.update(here=True, steps=[])
    here.update(here=False, steps=["Try to take one step north"])
    escort_plan(view, player, "Lark", False)
    back = crossing()
    back["scene"]["destinations"][0].update(name="East Causeway", y=0, here=True)
    back["scene"]["destinations"][1]["key"] = "new"
    back["scene"]["escort"]["stage"] = "crossing"
    ctx, opts, _ = escort_plan(back, player, "Lark", False)
    assert ctx["journey_memory"]["recent_stops"] == [
        "East Causeway",
        "Harbor Forge",
        "East Causeway",
    ]
    assert "GO new" in opts and reconsider_return(player, ctx, "GO new")
    ctx, opts, _ = escort_plan(back, player, "Lark", False)
    assert "GO new" in opts and not reconsider_return(player, ctx, "GO new")
    back["scene"]["escort"]["route"][-1] = "Harbor Forge"
    ctx, _, _ = escort_plan(back, player, "Lark", False)
    assert "recent_stops" not in ctx["journey_memory"]


def client_reply(**reply):
    client = Mock(timeout=1)
    client._payload.return_value = b"{}"
    client._chat.return_value = json.dumps(reply), {}
    return client


def test_model_menu_names_each_trip_and_binds_it_once():
    v = crossing()
    ctx, opts, _ = escort_plan(v, {}, "Lark", False)
    offer_follow_up(ctx, opts)
    ctx["available_promise"] = "GO route-7"
    ctx["heard"] = [dict(speaker="Vesper", text="GO route-7")]
    before = deepcopy(ctx)
    client = client_reply(action="GO Harbor Forge", text="")
    assert propose(client, "Lark", ctx, opts, 7) == ("GO route-7", "")
    payload = json.loads(client._payload.call_args.args[1])
    assert "GO Harbor Forge" in payload["actions"]
    assert "GO route-7" not in payload["actions"]
    assert payload["scene"]["available_promise"] == "GO Harbor Forge"
    assert "GO Harbor Forge" in payload["scene"]["possible_next_actions"]
    assert payload["scene"]["heard"] == before["heard"]
    assert ctx == before
    with pytest.raises(ValueError, match="choice unavailable"):
        propose(client_reply(action="GO route-7", text=""), "Lark", ctx, opts, 8)
    client = client_reply(
        action="say", text="I'll head to Harbor Forge.", follow_up="GO Harbor Forge"
    )
    assert propose(client, "Lark", ctx, ["say", "PASS"], 9)[0] == "say"
    assert ctx["selected_next"] == "GO route-7"


def test_same_named_routes_have_distinct_choices_without_granting_automatic_travel():
    v = crossing()
    rows = v["scene"]["destinations"]
    rows.extend([dict(rows[-1], key="other", x=4), dict(rows[-1], key="twin")])
    ctx, opts, _ = escort_plan(v, {}, "Lark", False)
    offer_follow_up(ctx, opts)
    shown, actions, keys = named_menu(ctx, opts)
    assert len(keys) == 3 and set(keys.values()) == {"GO route-7", "GO other", "GO twin"}
    assert len(set(actions)) == len(actions)
    assert all(p["action"] in keys for p in shown["places"])
    ctx["selected_next"] = "GO other"
    player = {}
    retain_follow_up(player, v, ctx, "I'll head to Harbor Forge.")
    assert "follow_up" not in player


@pytest.mark.parametrize(
    "words",
    [
        "We’ll meet at the East Causeway.",
        "I'll head to East Causeway.",
        "Can we meet at Harbor Forge?",
        "Torren said he'd go to Harbor Forge.",
        "If it clears, I'll head to Harbor Forge.",
        "I'm not going to Harbor Forge.",
        "I'll meet at the quay after checking the forge.",
    ],
)
def test_talking_never_silently_selects_the_wrong_city(words):
    view = crossing()
    for name in ("Lark", "Serev"):
        player = dict(travelling=True)
        view["scene"]["identity"]["name"] = name
        ctx, opts, _ = escort_plan(view, player, name, False)
        offer_follow_up(ctx, opts)
        ctx["selected_next"] = "GO route-7"
        retain_follow_up(player, view, ctx, words)
        assert "follow_up" not in player and "travelling" not in player
        player = json.loads(json.dumps(player))
        observe_memory(player, view, ctx, opts, closing=False)
        assert ctx["unconfirmed_trip"] == words
        assert reconsider(player, view, ctx, opts) is None
        assert "GO route-7" in opts and "WAIT" in opts


def test_legacy_mismatch_does_not_wake_as_a_forge_trip():
    view = crossing()
    player = {}
    ctx, opts, _ = escort_plan(view, player, "Lark", False)
    offer_follow_up(ctx, opts)
    ctx["selected_next"] = "GO route-7"
    retain_follow_up(player, view, ctx, "I'll head to Harbor Forge.")
    plan = player["follow_up"]
    plan["words"] = "We’ll meet at the East Causeway."
    view["scene"]["destinations"][1]["key"] = "changed"
    state = {"oil": {}, "turn": 2}
    assert reconsider(player, view, ctx, ["GO changed"], outing=state) is None
    assert state["oil"]["promise_unconfirmed_destination"] == 1
    assert "available_promise" not in ctx and "reviewing" not in player
    assert ctx["unconfirmed_trip"] == plan["words"]


def test_accepted_speech_gives_next_choice_back_to_player(monkeypatch):
    view = crossing()
    player = seat()
    player["escort_stage"] = "outbound"
    words = "We’ll meet at the East Causeway."

    def announce(_, name, ctx, opts, *rest):
        assert "GO route-7" in ctx["possible_next_actions"]
        ctx["selected_next"] = "GO route-7"
        return "say", words

    oil, acts = think(monkeypatch, player, view, announce)
    assert len(acts) == 1 and acts[0]["text"] == words and "destination" not in acts[0]
    assert oil["trip_confirmation_needed"] == 1 and "promised" not in oil
    pick = Mock(return_value=("MOVE north", ""))
    oil, acts = think(monkeypatch, player, view, pick)
    assert pick.call_args.args[2]["unconfirmed_trip"] == words
    assert len(acts) == 1 and "destination" not in acts[0]
    assert "unconfirmed_trip" not in player["working"]


def test_exploration_does_not_attach_a_route_when_the_typed_choice_differs():
    op = player_operation(
        crossing(),
        {},
        "say",
        "I'll head to Harbor Forge.",
        exploring=True,
        selected_next="GO other",
    )
    assert op and "destination" not in op


def test_unfamiliar_stop_can_use_contact_but_not_invent_coordinates():
    view = crossing()
    player = {}

    def observe():
        ctx, opts, _ = escort_plan(view, player, "Lark", False)
        observe_memory(player, view, ctx, opts, closing=False)
        return ctx

    ctx = observe()
    assert ctx["unknown_destination"] == "East Causeway"
    assert "wayfinding" not in ctx and "responsibility" not in ctx
    assert ctx["contact_bearing"]["steps_toward_last_sighting"] == ["MOVE north"]
    job = view["scene"]["escort"]
    del job["traveller_here"], job["stage"]
    ctx = observe()
    assert ctx["contact_bearing"]["visible"] is False
    view["actions"] = []
    assert observe()["contact_bearing"]["steps_toward_last_sighting"] == []
    view["scene"]["surroundings"][0]["position"]["area"] = "other city"
    assert "contact_bearing" not in observe()
    assert "East Causeway" not in {p["name"] for p in player["long_term"]["places"]}


def test_recorded_wrong_bearing_gives_speaker_a_fresh_choice(monkeypatch):
    view = quay(y=0)
    scene = view["scene"]
    scene["destinations"][0]["name"] = "Wardens' Quay"
    scene["destinations"][0]["steps"] = ["Try to take one step south"]
    scene["escort"]["route"][-1] = "Wardens' Quay"
    view["actions"].append("Try to take one step south")
    player = seat()
    line = "I’ll head north to Wardens’ Quay."
    oil, acts = think(monkeypatch, player, view, Mock(return_value=("say", line)))
    assert not acts and oil["speech_heading"] == 1
    assert "recent_lines" not in player and "follow_up" not in player
    assert "trip" not in player["working"]
    player = json.loads(json.dumps(player))
    pick = Mock(return_value=("GO home", ""))
    oil, acts = think(monkeypatch, player, view, pick)
    ctx = pick.call_args.args[2]
    assert ctx["heading_check"]["actual"] == ["south"]
    display, _, _ = named_menu(ctx, pick.call_args.args[3])
    assert display["places"][0]["bearing"] == ["south"]
    assert acts[0]["action"].endswith("south") and acts[0]["destination"] == "home"
    assert "heading_check" not in player["working"]


@pytest.mark.parametrize(
    ("dx", "dy", "axes"),
    [(0, -1, ["north"]), (2, 0, ["east"]), (-2, 1, ["south", "west"]), (0, 0, [])],
)
def test_map_axes_are_relative_to_the_speaker(dx, dy, axes):
    assert bearing(dict(x=9, y=2), dict(x=9 + dx, y=2 + dy)) == axes


def test_personal_arrival_gets_one_check_before_passing_the_stop():
    v = crossing()
    scene, player = v["scene"], {}
    origin = scene["surroundings"][0]["position"]
    origin.update(x=4, y=-1)
    scene["escort"].update(stage="safe", traveller_here=dict(x=5, y=4))
    scene["destinations"][0].update(name="South Port", x=5, y=4)
    goal = scene["destinations"][1]
    goal.update(name="East Causeway", x=5, y=-1)
    accepted_trip(player, v, "GO route-7")
    player["working"]["last_step_from"] = dict(origin)
    origin["x"] = 5
    goal.update(here=True, continuing=False, steps=[])

    def read():
        ctx, opts, _ = escort_plan(v, player, "Lark", False)
        observe_memory(player, v, ctx, opts + ["MOVE south", "MOVE east"], closing=False)
        return ctx

    ctx = read()
    assert ctx["just_reached"]["step"] == "MOVE east"
    assert "personal_destination" not in ctx
    assert not reconsider_detour(player, ctx, "MOVE south")
    assert not reconsider_detour(player, dict(ctx, danger=True), "MOVE east")
    assert reconsider_detour(player, ctx, "MOVE east")
    assert not reconsider_detour(player, read(), "MOVE east")
    origin["x"] = 6
    goal.update(here=False, steps=["Try to take one step west"])
    assert "just_reached" not in read()


def test_recheck_short_name_past_an_observed_stop_without_selecting_a_trip():
    view, player = crossing(), {}
    scene = view["scene"]
    scene["surroundings"][0]["position"].update(x=6, y=-1)
    scene["destinations"][1].update(name="East Causeway", x=5, y=-1)
    words = "The Quay's quiet now—good work, everyone. I’ll keep moving east to the Causeway."
    assert recheck_heading(view, player, words)
    assert player["working"]["heading_check"]["actual"] == ["west"]
    assert "trip" not in player["working"] and not recheck_heading(view, player, words)
    assert not recheck_heading(view, {}, "If you agree. I’ll keep moving east to the Causeway.")
    scene["destinations"].append(dict(scene["destinations"][1], name="West Causeway", x=3))
    assert not recheck_heading(view, {}, words)


def test_heading_check_is_scoped_and_a_speaker_can_choose_a_detour_or_bluff():
    view = crossing()
    view["scene"]["destinations"][1].update(x=2, y=0)
    player = {}
    for line in (
        "I'll head west to Harbor Forge.",
        "I'll head east to the forge via Market Arch.",
        "I'll head east to a hidden location.",
        "Serev said he'll head east to Harbor Forge.",
        "Should I head east to Harbor Forge?",
    ):
        assert not recheck_heading(view, player, line)
    line = "I'll go east to Harbor Forge."
    assert recheck_heading(view, player, line)
    assert not recheck_heading(view, player, line)
    view["scene"]["destinations"].clear()
    ctx, choices, _ = escort_plan(view, player, "Lark", False)
    observe_memory(player, view, ctx, choices, closing=False)
    assert "heading_check" not in ctx and "heading_check" not in player["working"]
