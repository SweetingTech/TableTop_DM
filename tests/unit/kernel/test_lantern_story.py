"""Unattended play, including stale observations and interrupted DM turns."""

import json
from threading import Event
from unittest.mock import Mock
from uuid import uuid4

import pytest

from cognition.outing import Site, Traveller
from domains.tabletop.quests.contracts import ConfigureQuest
from kernel.api.lantern import Host
from kernel.lantern.director import alternate, choose, direct, turn
from kernel.lantern.game import CAST, FOE, fresh, identity
from kernel.lantern.records import Scene
from kernel.lantern.story import LEADS, pacing, possibilities
from kernel.lantern.transport import Pending

pytestmark = pytest.mark.unit


@pytest.fixture
def play():
    s = fresh(str(uuid4()), str(uuid4()), dict.fromkeys(["DM", *CAST], "rules"))
    s.update(phase="Explore", game="game", zone="port", session="one", turn=18)
    s["feed"] = [
        dict(id=i, name="Nera", kind="tabletop.spatial.move", position=dict(x=i % 2, y=0))
        for i in range(1, 15)
    ]
    players = {n: Traveller(uuid4(), n, Site("port", 0, 0), 9) for n in [*CAST, "Mira", FOE]}
    scene = Scene(
        players,
        [],
        [],
        {"Mira": [], FOE: []},
        100,
        None,
        "LIVE",
        "LIVE",
        False,
        previous=14,
        purse=6,
    )
    api = Mock()
    api.call.return_value = dict(
        user=dict(
            is_admin=True, password_change_required=False, user_id=s["owner"], actor_id=s["actor"]
        )
    )
    return s, scene, api


def test_pacing_distinguishes_retracing_progress_and_quiet(play):
    s, scene, _ = play
    assert pacing(s, scene) == "circling"
    for i, e in enumerate(s["feed"]):
        e["position"]["x"] = i
    assert not pacing(s, scene)
    s["feed"].clear()
    assert pacing(s, scene) == "stalled"
    s["direction"] = dict(turn=17, tasks={})
    scene.quests["work"] = "READY"
    assert not pacing(s, scene)
    s["turn"] += 6
    assert pacing(s, scene) == "task changed"


def test_dm_can_offer_but_never_move_accept_or_resolve_for_anyone(play, monkeypatch):
    s, scene, api = play
    decide = Mock(return_value=("ledger", ""))
    monkeypatch.setattr("kernel.lantern.director.choose", decide)
    direct(s, scene, api, lambda: scene, Mock(), Mock(), Event())
    assert decide.call_args.args[1] == "DM"
    assert {"signal", "ledger", "WAIT", "say"} <= set(decide.call_args.args[3])
    assert "Nera" not in str(decide.call_args.args[2])
    assert [c.args[1] for c in api.command.call_args_list] == ["quest.configure", "dialogue.speak"]
    q = ConfigureQuest.model_validate(api.command.call_args_list[0].args[3])
    assert q.title == LEADS["ledger"].title and q.alternate_approaches
    assert str(q.alternate_giver_ids[0]) == identity(s, FOE)
    assert s["turn"] == 18 and s["phase"] == "Explore"
    direct(s, scene, api, lambda: scene, Mock(), Mock(), Event())
    decide.assert_called_once()
    for status in ("OFFERED", "ACTIVE", "READY", "CANCELLED", "CLAIMED"):
        scene.quests[q.title] = status
        assert ("wages" in possibilities(scene)) == (status == "CLAIMED")
        assert "ledger" not in possibilities(scene)
    scene.purse = 0
    assert not possibilities(scene)


@pytest.mark.parametrize("mode", ["wait", "stop", "changed"])
def test_quiet_or_invalidated_decision_cannot_mutate_world(play, monkeypatch, mode):
    s, scene, api = play
    stop = Event()

    def decide(*args):
        if mode == "stop":
            stop.set()
        return ("WAIT" if mode == "wait" else "signal"), ""

    monkeypatch.setattr("kernel.lantern.director.choose", decide)
    newer = Scene(**{**vars(scene), "previous": 40 if mode == "changed" else 14})
    if mode == "stop":
        with pytest.raises(Pending):
            direct(s, scene, api, lambda: newer, Mock(), Mock(), stop)
    else:
        direct(s, scene, api, lambda: newer, Mock(), Mock(), stop)
    api.command.assert_not_called()


def test_mid_cue_restart_reuses_offer_and_exact_speech(play):
    s, scene, api = play
    journal = []
    api.command.side_effect = [None, OSError()]
    with pytest.raises(OSError):
        direct(s, scene, api, lambda: scene, Mock(), lambda: journal.append(json.dumps(s)), Event())
    restored = json.loads(journal[-1])
    scene.quests[LEADS["signal"].title] = "OFFERED"
    original = api.command.call_args.args[1:]
    api.command.reset_mock(side_effect=True)
    direct(restored, scene, api, lambda: scene, Mock(), Mock(), Event())
    api.command.assert_called_once()
    assert api.command.call_args.args[1:] == original
    assert "pending_cue" not in restored


def test_model_backup_requires_fresh_menu_and_recovers_primary(play, monkeypatch):
    s, scene, api = play
    s["models"].update(
        Nera="openrouter:vendor/first", Lark="openrouter:qwen/qwen3-30b-a3b-instruct-2507"
    )
    s["seats"] = {"Nera": {"key": "test"}}
    view = dict(
        actions=["Try to take one step east"],
        speech_actions=[],
        turn="first",
        scene=dict(
            identity=dict(name="Nera"),
            surroundings=[dict(reference="self", position={"x": 0, "y": 0})],
        ),
    )
    api.peer.side_effect = [
        view,
        {**view, "turn": "fresh"},
        dict(accepted=True, turn="fresh", action=view["actions"][0]),
    ]
    model = Mock(side_effect=lambda ref: Mock(model_version=ref, runtime_kind="HOSTED_LLM"))
    monkeypatch.setattr(
        "kernel.lantern.director.propose",
        Mock(side_effect=[ValueError(), ("MOVE east", ""), ("WAIT", "")]),
    )
    with pytest.raises(Pending):
        turn(s, api, "Nera", model, Event())
    assert api.peer.call_count == 1
    restored = json.loads(json.dumps(s))
    assert turn(restored, api, "Nera", model, Event())
    assert api.peer.call_args.args[1]["turn"] == "fresh"
    assert restored["audit"]["Nera"]["fallback"]
    assert model.call_args.args[0] == s["models"]["Lark"]
    restored["turn"] += 72
    choose(restored, "Nera", {}, ["WAIT"], ("WAIT", ""), model)
    assert model.call_args.args[0] == s["models"]["Nera"]
    for profile in ("peer", "rules", "env:ollama", str(uuid4())):
        s["models"]["Nera"] = profile
        assert alternate(s, "Nera") is None


def test_timer_is_server_owned_pauses_game_and_can_resume(play, tmp_path, monkeypatch):
    s, scene, api = play
    host = Host(tmp_path / "host.json", "test", Mock())
    monkeypatch.setattr("kernel.api.lantern.Table", lambda _: api)
    monkeypatch.setattr("kernel.api.lantern.read_scene", lambda *a, **k: scene)
    monkeypatch.setattr("kernel.api.lantern.HOUR", 0.02)

    def watch(state, api, read, models, save, stop, ledger):
        assert state["pause_at"] and stop.wait(2)

    monkeypatch.setattr("kernel.api.lantern.run", watch)
    host.work(s, "cookie", "hour")
    api.call.assert_called_once_with("PATCH", "/dm/games/game", {"status": "PAUSED"})
    assert s["phase"] == "Explore" and "pause_at" not in s
    assert "One hour" in s["status"]
    host.cancel.clear()
    monkeypatch.setattr("kernel.api.lantern.run", Mock())
    host.work(s, "cookie", "start")
    assert not host.cancel.is_set()
