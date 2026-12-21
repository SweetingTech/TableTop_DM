"""Regression cases for parallel independent work and receipt-bound promises."""

import json
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from kernel.api import lantern
from kernel.lantern import company
from kernel.lantern.director import propose
from kernel.lantern.game import CAST
from kernel.lantern.intent import offer_follow_up, reconsider, retain_follow_up
from kernel.lantern.scenes import Interactions, resources
from kernel.lantern.shipment import key, plan
from kernel.lantern.transport import Pending

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("winerror", [5, 32, 33])
def test_external_reader_does_not_replay_a_command(tmp_path, monkeypatch, winerror):
    dest = tmp_path / "host.json"
    lantern.write_private(dest, {"old": True})
    actual = lantern.os.replace
    attempted = []

    def blocked(src, target):
        attempted.append(src)
        if len(attempted) < 3:
            assert json.loads(target.read_bytes()) == {"old": True}
            exc = PermissionError()
            exc.winerror = winerror
            raise exc
        actual(src, target)

    monkeypatch.setattr(lantern.os, "replace", blocked)
    lantern.write_private(dest, {"turn": 5})
    assert len(set(attempted)) == 1
    assert lantern.read_private(dest) == {"turn": 5}
    assert list(tmp_path.iterdir()) == [dest]


@pytest.mark.skipif(sys.platform != "win32", reason="Windows file sharing")
def test_real_windows_file_held_during_replacement(tmp_path, monkeypatch):
    dest = tmp_path / "host.json"
    lantern.write_private(dest, {"old": True})
    actual = lantern.os.replace
    seen = threading.Event()

    def record(src, target):
        try:
            actual(src, target)
        except PermissionError:
            seen.set()
            raise

    monkeypatch.setattr(lantern.os, "replace", record)
    with ThreadPoolExecutor() as pool:
        with dest.open("rb") as reader:
            future = pool.submit(lantern.write_private, dest, {"next": 1})
            assert seen.wait(3)
            assert json.load(reader) == {"old": True}
        future.result(timeout=3)
    assert lantern.read_private(dest) == {"next": 1}


def test_permanent_denial_retains_old_snapshot(tmp_path, monkeypatch):
    dest = tmp_path / "host.json"
    lantern.write_private(dest, {"turn": 1})
    error = PermissionError()
    error.winerror = 5
    denied = Mock(side_effect=error)
    monkeypatch.setattr(lantern.os, "replace", denied)
    monkeypatch.setattr(lantern.time, "sleep", Mock())
    with pytest.raises(PermissionError):
        lantern.write_private(dest, {"turn": 2})
    assert denied.call_count == 7
    assert lantern.read_private(dest) == {"turn": 1}
    assert list(tmp_path.iterdir()) == [dest]


def scene(name="Nera", x=1, area="warehouse"):
    return dict(
        turn="prior",
        actions=["Try to take one step east", key("inspect")],
        speech_actions=["Say greet in a normal voice"],
        scene=dict(
            identity={"name": name},
            shipment=dict(notice="oil"),
            surroundings=[dict(reference="self", position=dict(area=area, x=x, y=2))],
            heard_speech=[],
        ),
    )


def test_only_matching_speech_can_schedule_one_offered_follow_up(monkeypatch):
    state = dict(
        seats={"Nera": {"key": "opaque"}},
        oil={"paid": False},
        models={"Nera": "hosted"},
        id="test",
        errors={},
        turn=1,
    )
    view = scene()
    words = "I'll search the shelter."
    api = Mock()
    monkeypatch.setattr(company, "check_host", Mock())

    def choose(s, n, ctx, opts, default, models):
        assert key("inspect") in ctx["possible_next_actions"]
        ctx["selected_next"] = key("inspect")
        return "say", words

    pick = Mock(side_effect=choose)
    monkeypatch.setattr(company, "choose", pick)

    def step():
        return company.company_turn(
            state, "Nera", api, Mock(), threading.Event(), Mock(), Interactions()
        )

    answer = dict(accepted=True, action=view["speech_actions"][0], turn="prior")
    api.peer.side_effect = [view, {**answer, "turn": "wrong"}]
    with pytest.raises(Pending):
        step()
    assert "follow_up" not in state["seats"]["Nera"]
    api.peer.side_effect = [view, answer]
    step()
    state = json.loads(json.dumps(state))
    new = {**view, "turn": "fresh"}
    api.peer.side_effect = [new, dict(accepted=True, action=key("inspect"), turn="fresh")]
    step()
    assert api.peer.call_args.args[1] == dict(op="act", action=key("inspect"), turn="fresh")
    assert pick.call_count == 2 and "follow_up" not in state["seats"]["Nera"]
    assert state["oil"]["promised"] == state["oil"]["fulfilled"] == 1


@pytest.mark.parametrize("change", ["danger", "gone", "message", "moved", "new_identity", "hurt"])
def test_follow_up_yields_to_changed_circumstances(change):
    before = scene()
    ctx, options, _ = plan(before, {}, "Nera", False)
    offer_follow_up(ctx, options)
    seat = {}
    ctx["selected_next"] = key("inspect")
    retain_follow_up(seat, before, ctx, "I'll check.")
    after = deepcopy(before)
    assert seat["follow_up"]
    match change:
        case "danger":
            after["scene"]["travel_interrupted"] = True
        case "gone":
            after["actions"].remove(key("inspect"))
        case "message":
            after["scene"]["heard_speech"].append(dict(speaker="Lark", text="Wait!"))
        case "moved":
            after["scene"]["surroundings"][0]["position"]["x"] = 2
        case "new_identity":
            after["scene"]["identity"]["name"] = "Lark"
        case "hurt":
            after["scene"]["sheet"] = {"hp": 2}
    assert reconsider(seat, after, {}, options) is None
    assert "follow_up" not in seat


def test_no_prose_or_provider_can_authorize_an_unavailable_follow_up():
    ctx = {"possible_next_actions": [key("inspect")], "name": "Nera"}
    client = Mock(timeout=1, runtime_kind="HOSTED_LLM")
    client._payload.return_value = b"{}"
    client._chat.return_value = (
        json.dumps(dict(action="say", text="I'll ask.", follow_up=key("ask"))),
        {},
    )
    with pytest.raises(ValueError, match="follow-up"):
        propose(client, "Nera", ctx, ["say", "PASS"], 1)
    client._chat.return_value = json.dumps(dict(action="say", text="I'll ask.", follow_up="")), {}
    propose(client, "Nera", ctx, ["say", "PASS"], 2)
    seat = {}
    retain_follow_up(seat, scene(), ctx, "I'll ask.")
    assert not seat


def test_nonverbal_choice_cannot_smuggle_a_second_action():
    ctx = {"possible_next_actions": [key("inspect")], "name": "Nera"}
    client = Mock(timeout=1, runtime_kind="HOSTED_LLM")
    client._payload.return_value = b"{}"
    client._chat.return_value = (
        json.dumps(dict(action="MOVE east", text="", follow_up=key("inspect"))),
        {},
    )
    assert propose(client, "Nera", ctx, ["MOVE east", "say"], 3) == ("MOVE east", "")
    assert "selected_next" not in ctx


def test_stale_speech_gets_one_new_opportunity_without_replaying_words(monkeypatch):
    view = scene()
    view["scene"]["surroundings"].append(
        dict(reference="other", name="Lark", position=dict(area="warehouse", x=2, y=2))
    )
    local = dict(
        seats={"Nera": {"key": "opaque"}},
        oil={"paid": False},
        models={"Nera": "hosted"},
        errors={},
        turn=1,
    )
    responses = iter([("say", "Lark, wait."), ("say", "Lark, did you hear that?"), ("WAIT", "")])
    menus = []

    def pick(s, name, ctx, opts, default, models):
        menus.append(opts)
        return next(responses)

    monkeypatch.setattr(company, "choose", pick)
    monkeypatch.setattr(company, "observe", Mock(return_value=view))
    refused = Mock(return_value=False)
    monkeypatch.setattr(company, "dispatch", refused)
    for _ in range(3):
        company.company_turn(
            local, "Nera", Mock(), Mock(), threading.Event(), Mock(), Interactions()
        )
    assert menus[:2] == [["say", "PASS"]] * 2 and "PASS" not in menus[2]
    assert [call.args[5] for call in refused.call_args_list] == [
        "Lark, wait.",
        "Lark, did you hear that?",
    ]
    assert "recent_lines" not in local["seats"]["Nera"]
    assert "follow_up" not in local["seats"]["Nera"]


def test_competing_resources_serialize_without_stopping_an_unrelated_move():
    gate = Interactions()
    stamp = gate.snapshot()
    first = resources("Nera", scene(), key("brace"))
    second = resources("Torren", scene("Torren"), key("repair"))
    other = resources("Vesper", scene("Vesper", 8, "docks"), "MOVE east")
    entered = threading.Event()

    def submit():
        entered.set()
        with gate.reserve(second, stamp) as changed:
            return changed

    with ThreadPoolExecutor() as pool:
        with gate.reserve(first, stamp):
            blocked = pool.submit(submit)
            assert entered.wait(2)
            with gate.reserve(other, stamp) as changed:
                assert not changed and not blocked.done()
        assert blocked.result(timeout=2)
    for action in ("MOVE east", key("ask"), "Try a basic melee attack"):
        assert resources("Nera", scene(), action) & resources("Lark", scene("Lark"), action)
    assert not resources("Nera", scene(), key("ask")) & other


@pytest.mark.parametrize("slow", ["observe", "choose", "act"])
def test_warehouse_moves_while_docks_are_waiting(monkeypatch, slow):
    stop, started, done = threading.Event(), threading.Event(), threading.Event()
    opening = threading.Barrier(6, timeout=4)
    state = dict(
        oil={},
        turn=0,
        seats={n: {"key": n} for n in CAST},
        models=dict.fromkeys(CAST, "openrouter:model"),
    )

    def sync(name, where):
        if name == "Nera" and slow == where:
            started.set()
            assert done.wait(4)

    def choose(s, n, *args):
        sync(n, "choose")
        return ("MOVE east" if n in ("Nera", "Torren") else "WAIT"), ""

    def peer(n, op):
        if op["op"] == "observe":
            opening.wait()
        sync(n, op["op"])
        if op["op"] == "observe":
            return scene(n, area="docks" if n == "Nera" else "warehouse")
        if n == "Torren":
            assert started.wait(3)
            stop.set()
            done.set()
        return dict(accepted=True, turn=op["turn"], action=op["action"])

    api = Mock()
    api.peer.side_effect = peer
    for name in ("check_host", "refresh", "validate"):
        monkeypatch.setattr(company, name, Mock())
    monkeypatch.setattr(company, "direction", lambda *a: False)
    monkeypatch.setattr(company, "choose", choose)
    world = SimpleNamespace(witnesses={}, shipment=SimpleNamespace(delivered=0, paid=False))
    timeout = threading.Timer(10, stop.set)
    timeout.start()
    try:
        company.play(state, api, lambda: world, Mock(), Mock(), stop, Mock())
    finally:
        timeout.cancel()
    assert done.is_set() and state["oil"]["parallel"] == 6
    assert state["seats"]["Torren"]["footprints"] == [[1, 2]]
