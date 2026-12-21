"""A traveller's own receipts, routes and private conversations across fresh views."""

import json
from unittest.mock import Mock

import pytest

from kernel.lantern import company
from kernel.lantern.game import EAST, INN, SITES
from kernel.lantern.recall import focus, for_model, reconsider_return
from kernel.lantern.replay import Ledger
from kernel.lantern.shipment import CULVERT, OPENING, key, plan
from kernel.lantern.transport import Pending
from tests.unit.kernel.test_lantern_conversation import ASK, player_view
from tests.unit.kernel.test_lantern_ledger import scene, speech
from tests.unit.kernel.test_lantern_speech_delivery import turn

pytestmark = pytest.mark.unit


def road(site, *, load=3, reverse="back"):
    view = player_view()
    here = view["scene"]
    x, y = SITES[site]
    here["surroundings"] = [dict(reference="self", position=dict(area="road", x=x, y=y))]
    here["shipment"].update(carrying=load, discovery="Search the shelter.", volunteered=True)
    here["heard_speech"] = [{"speaker": "Unknown", "text": "Go to East Culvert."}]
    here["destinations"] = []
    for token, name in ((reverse, CULVERT), ("post", EAST), ("inn", INN)):
        dx, dy = SITES[name]
        if site == name:
            steps = []
        else:
            steps = ["Try to take one step " + ("west" if dx < x else "east")]
        here["destinations"].append(
            dict(key=token, name=name, x=dx, y=dy, here=name == site, continuing=False, steps=steps)
        )
    view["actions"].append("Try to take one step west")
    return view


def test_long_loop_interrupted_once_then_each_route_remains_a_player_choice(monkeypatch):
    seat = {"recent_work": [key("cart")]}
    plan(road(CULVERT), seat, "Nera", False)
    seat["footprints"] = [[8, -2], [7, -2], [6, -2], [5, -2]]
    view = road(EAST)
    view["scene"]["shipment"]["companions_in_reach"] = ["Vesper"]
    api = Mock()
    api.peer.return_value = view
    first = turn(monkeypatch, api, Mock(return_value=("GO back", "")), seat)
    assert first["oil"]["route_checks"] == 1
    assert [c.args[1]["op"] for c in api.peer.call_args_list] == ["observe"]
    saved = json.loads(json.dumps(first["seats"]["Nera"]))
    assert saved["arrivals"] == [CULVERT, EAST]
    saved.pop("key")
    fresh = road(EAST, reverse="changed")
    ctx, opts, _ = plan(fresh, saved, "Nera", False)
    assert ctx["journey_memory"]["reconsider"] == CULVERT
    assert {"WAIT", "GO changed", "GO inn"} <= set(opts)
    assert not reconsider_return(saved.copy(), ctx, "GO inn")
    assert ctx["suggested_route"] == "GO inn"
    assert ctx["recent_actions"] == [key("cart")]
    assert "discovery" not in for_model(ctx)["job"]
    api.peer.side_effect = [
        fresh,
        dict(accepted=True, turn=fresh["turn"], action="Try to take one step east"),
    ]
    second = turn(monkeypatch, api, Mock(return_value=("GO changed", "")), saved)
    seat = second["seats"]["Nera"]
    assert seat["travelling"] and "route_check" not in seat
    assert api.peer.call_args.args[1]["destination"] == "changed"
    seat["footprints"].extend([[6, -1], [7, -1], [8, -1]])
    again, _, _ = plan(road(CULVERT), seat, "Nera", False)
    assert len(seat["footprints"]) == 8
    assert again["journey_memory"]["revisiting"]
    assert again["journey_memory"]["reached_in_order"] == [CULVERT, EAST, CULVERT]
    assert not reconsider_return(seat, again, "GO post")


def test_individual_steps_reconsider_only_a_reversal_away_from_the_waypoint():
    seat = {}
    plan(road(CULVERT), seat, "Nera", False)
    seat["footprints"] = [[6, -1]]
    ctx, _, _ = plan(road(EAST), seat, "Nera", False)
    assert not reconsider_return(seat, ctx, "MOVE west")
    assert reconsider_return(seat, ctx, "MOVE east")
    assert not reconsider_return(seat, ctx, "MOVE east")
    hearth, _, _ = plan(road(INN), seat, "Nera", False)
    assert reconsider_return(seat, hearth, "GO back")


def test_new_leg_for_cargo_and_no_detour_checks_in_danger_or_after_payment():
    seat = {}
    plan(road(INN, load=0), seat, "Nera", False)
    plan(road(EAST, load=0), seat, "Nera", False)
    loaded, _, _ = plan(road(CULVERT), seat, "Nera", False)
    assert loaded["journey_memory"]["reached_in_order"] == [CULVERT]
    assert not reconsider_return(seat, loaded, "GO inn")
    danger = road(EAST)
    danger["scene"]["travel_interrupted"] = True
    interrupted, _, _ = plan(danger, seat, "Nera", False)
    assert not reconsider_return(seat, interrupted, "GO back")
    paid = road(INN, load=0)
    paid["scene"]["shipment"] = {}
    paid["overheard_lead"] = "Try the culvert."
    end, _, _ = plan(paid, seat, "Nera", True)
    assert end["journey_memory"]["stage"] == "closed"
    assert "overheard_lead" not in for_model(end)
    assert not reconsider_return(seat, end, "GO back")


def test_only_the_confirmed_exchange_follows_the_right_speaker(monkeypatch):
    view = player_view()
    scene = view["scene"]
    scene["surroundings"].append(
        dict(reference="smith", name="Torren", position=dict(x=2, y=2, area="road"))
    )
    scene["heard_speech"] = [
        dict(speaker="Torren", text="Nera, how about the payroll?"),
        dict(speaker="Mira", text=OPENING),
        dict(speaker="Torren", text="Lark, did Nera tell you about the payroll?"),
        dict(speaker="Lark", text=ASK),
        dict(speaker="Torren", text="Wait for me."),
    ]
    api = Mock()
    reply = "Lark, I can look once the rain eases."
    api.peer.side_effect = [view, Pending()]
    rejected = turn(monkeypatch, api, Mock(return_value=("say", reply)))
    assert "answered" not in rejected["seats"]["Nera"]
    api.peer.side_effect = [
        view,
        dict(accepted=True, turn=view["turn"], action=view["speech_actions"][0]),
    ]
    pick = Mock(return_value=("say", reply))
    done = turn(monkeypatch, api, pick)
    ctx = pick.call_args.args[2]
    assert ctx["asked_by"] == "Lark"
    assert "payroll" not in json.dumps(for_model(ctx))
    assert "payroll" in json.dumps(view)
    seat = json.loads(json.dumps(done["seats"]["Nera"]))
    assert not seat["pending_replies"]
    assert seat.pop("act_next")
    for who in ("Torren", "Lark"):
        new = player_view(5)
        new["scene"]["surroundings"] = scene["surroundings"]
        new["scene"]["heard_speech"] = [dict(speaker=who, text="Nera, what did you find?")]
        ctx, _, _ = plan(new, seat.copy(), "Nera", False)
        assert focus(ctx, seat) == "Nera, what did you find?"
        assert (reply in json.dumps(ctx["earlier_exchange"])) == (who == "Lark")


def test_final_words_distinguish_current_location_from_an_intended_destination():
    view = player_view()
    scene = view["scene"]
    scene["identity"]["name"] = "Serev"
    scene["shipment"] = {}
    scene["heard_speech"] = []
    scene["destinations"] = [
        dict(key="inn", name=INN, steps=view["actions"], here=False, continuing=True, x=0, y=0),
        dict(key="steps", name="Tide Stair", steps=[], here=True, continuing=False, x=1, y=3),
    ]
    scene["surroundings"][0]["position"]["y"] = 3
    ctx, opts, _ = plan(view, {}, "Serev", True)
    assert ctx["discussion"] == "supper"
    assert "GO inn" in opts and ctx["destination"] == INN
    final = for_model(ctx)
    assert final["current_location"] == dict(landmarks_here=["Tide Stair"], at_the_hearth=False)
    assert "Tide Stair" in final["goal"] and "away from the hearth" in final["goal"]
    assert not {"current_trip", "destination", "suggested_route", "places"}.intersection(final)
    scene["destinations"][0].update(here=True, continuing=False, steps=[])
    scene["destinations"].pop()
    scene["surroundings"][0]["position"].update(x=0, y=0)
    arrived = for_model(plan(view, {}, "Serev", True)[0])
    assert arrived["current_location"]["at_the_hearth"]
    assert "away from the hearth" not in arrived["goal"]


def test_completed_work_stays_with_its_observed_performer_and_invalidates_an_old_draft():
    view = player_view()
    context = view["scene"]["shipment"]
    context.update(cart_repaired=True, crates_here=0)
    old = json.loads(json.dumps(view))
    context["witnessed_work"] = [dict(worker="Cinder", completed="Braced the cart.")]
    context["witnessed_work"].append(dict(worker="Serev", completed="Refitted the wheel."))
    ctx, _, _ = plan(view, {}, "Nera", False)
    scene = for_model(ctx)
    assert scene["job"]["witnessed_work"] == context["witnessed_work"]
    assert scene["job"]["saw_empty_shelter"]
    assert scene["asked_by"] == "Lark"
    assert scene["recent_actions"] == []
    assert not company.reaffirm(old, dict(view, turn="fresh"), "say")


def test_scoped_search_after_reopen_excludes_old_sessions_other_listeners_and_host_ids(tmp_path):
    path = tmp_path / "host.json"
    table = "a" * 32
    ledger = Ledger(path, table)
    lines = [
        speech(100, "Torren", "Old shelter story."),
        speech(104, "Vesper", "Private shelter story."),
        speech(106, "Lark", "The shelter roof leaks."),
        *[speech(i, "Cinder", "Rain.") for i in range(108, 125)],
    ]
    view = scene(lines)
    view.witnesses = {100: {"Nera"}, 104: {"Torren"}, 106: {"Nera"}}
    ledger.capture(dict(id=table, phase="Shipment"), view)
    reopened = Ledger(path, table)
    assert reopened.memories("Nera", ASK, since=103) == [
        dict(name="Unknown", text="The shelter roof leaks.")
    ]
    assert reopened.memories("Serev", ASK, since=103) == []
