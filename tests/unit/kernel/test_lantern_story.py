"""Unattended play, including stale observations and interrupted DM turns."""

import json
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from unittest.mock import Mock
from uuid import uuid4

import pytest

from cognition.outing import Site, Traveller
from domains.tabletop.quests.contracts import ConfigureQuest
from kernel.api.lantern import Host
from kernel.lantern.company import CueWorker
from kernel.lantern.director import alternate, choose, direct, run, step, turn
from kernel.lantern.game import CAST, FOE, fresh, identity
from kernel.lantern.records import Scene
from kernel.lantern.story import LEADS, pacing, possibilities
from kernel.lantern.transport import HostError, Pending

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


@pytest.mark.parametrize("change", ["elsewhere", "heard", "contact", "purse", "scope", "stop"])
def test_slow_exploration_preserves_player_work_and_rechecks_evidence(play, monkeypatch, change):
    s, scene, api = play
    s["models"]["DM"] = "remote"
    entered, release, stop = Event(), Event(), Event()

    def slow(local, role, context, *args):
        assert role == "DM" and "nearby" not in context
        entered.set()
        assert release.wait(4)
        return "signal", ""

    monkeypatch.setattr("kernel.lantern.company.choose", slow)
    with ThreadPoolExecutor(max_workers=2) as pool:
        worker = CueWorker(pool)
        args = (s, scene, api, lambda: scene, Mock(), Mock(), stop)
        try:
            worker.explore(*args)
            assert entered.wait(2)
            original = worker.pending
            worker.explore(*args)
            assert original is worker.pending and not original.done()
            assert pool.submit(lambda: "player").result(timeout=2) == "player"
            api.command.assert_not_called()
            scene.previous += 1
            if change == "heard":
                scene.heard["Mira"].append("Can you help?")
            elif change == "contact":
                scene.players["Nera"] = Traveller(uuid4(), "Nera", Site("port", 80, 0), 9)
            elif change == "purse":
                scene.purse = 0
            elif change == "scope":
                s["scope"] = {"branch_id": str(uuid4())}
            elif change == "stop":
                stop.set()
        finally:
            release.set()
        original.result(timeout=2)
        worker.explore(*args)
    assert api.command.call_count == (2 if change == "elsewhere" else 0)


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
    # Other characters advancing turns no longer shortens this seat's cooldown.
    restored["turn"] += 72
    until = restored["model_health"]["Nera"][s["models"]["Nera"]]["retry_at"]
    monkeypatch.setattr("kernel.lantern.routing.time.time", lambda: until + 1)
    choose(restored, "Nera", {}, ["WAIT"], ("WAIT", ""), model)
    assert model.call_args.args[0] == s["models"]["Nera"]
    for profile in ("peer", "rules", "env:ollama", str(uuid4())):
        s["models"]["Nera"] = profile
        assert alternate(s, "Nera") is None


@pytest.mark.parametrize("problem", ["manual", "changed", "declined", "offline", "hosted"])
def test_exploration_keeps_rotating_without_playing_for_a_missing_seat(play, monkeypatch, problem):
    s, scene, api = play
    s["scope"] = dict(world_id="world", branch_id="branch", run_id="run")
    s["seats"] = {"Nera": {"entity": "n"}, "Torren": {"key": "torren"}}
    s["models"]["Nera"] = "peer"
    control = dict(driver="A2A", mode="PAUSED", last_error="manual")
    if problem == "changed":
        # The control projection omits driver when there is no A2A grant.
        del control["driver"]
    if problem == "hosted":
        s["models"]["Nera"] = "rules"
        s["seats"]["Nera"]["key"] = "nera"
    auth = api.call.return_value

    def request(method, path):
        assert method == "GET"
        if path == "/auth/session":
            return auth
        if problem == "declined":
            raise HostError("private diagnostic")
        if problem == "offline":
            raise OSError("private diagnostic")
        return {"control": control}

    api.call.side_effect = request
    action = "Try to take one step east"
    view = dict(
        actions=[action],
        speech_actions=[],
        turn="torren-menu",
        scene=dict(
            identity=dict(name="Torren"),
            surroundings=[dict(reference="self", position={"x": 0, "y": 0})],
        ),
    )
    api.peer.side_effect = ([Pending()] if problem == "hosted" else []) + [
        view,
        dict(accepted=True, turn="torren-menu", action=action),
    ]
    monkeypatch.setattr("kernel.lantern.director.direct", Mock())
    decide = Mock(return_value=("MOVE east", ""))
    monkeypatch.setattr("kernel.lantern.director.choose", decide)
    saved = []
    stop = Event()

    def save():
        saved.append(json.loads(json.dumps(s)))
        if len(saved) == 2:
            stop.set()

    run(s, api, lambda: scene, Mock(), save, stop)
    assert [frame["turn"] for frame in saved] == [19, 20]
    assert "Seat unavailable" in saved[0]["errors"]["Nera"]
    assert "private diagnostic" not in json.dumps(saved)
    assert [call.args[1] for call in decide.call_args_list] == ["Torren"]
    assert [(c.args[0], c.args[1]["op"]) for c in api.peer.call_args_list] == (
        ([("nera", "observe")] if problem == "hosted" else [])
        + [("torren", "observe"), ("torren", "act")]
    )
    assert api.peer.call_args.args[1]["turn"] == "torren-menu"
    if problem != "hosted":
        s["turn"] = 24
        api.call.side_effect = None
        api.call.return_value = dict(control=dict(driver="A2A", mode="AUTONOMOUS"))
        step(s, api, lambda: scene, Mock(), Mock(), Event())
        assert "Nera" not in s["errors"] and s["models"]["Nera"] == "peer"
        decide.assert_called_once()


def test_declined_continuation_does_not_retry_or_take_over_peer(play, monkeypatch):
    s, scene, api = play
    s["models"]["Nera"] = "peer"
    s["scope"] = dict(world_id="world", branch_id="branch", run_id="run")
    s["seats"] = {"Nera": {"entity": "n", "user": "visitor"}}
    monkeypatch.setattr("kernel.lantern.director.direct", Mock())
    control = dict(
        driver="A2A",
        mode="PAUSED",
        last_error="step_limit",
        step=10,
        max_steps=10,
        epoch=7,
        next_due="2020-01-01T00:00:00+00:00",
    )
    api.call.side_effect = [{"control": control}, HostError("conflict"), api.call.return_value]
    with pytest.raises(Pending):
        step(s, api, lambda: scene, Mock(), Mock(), Event())
    assert [c.args for c in api.call.call_args_list if c.args[0] == "POST"] == [
        ("POST", "/dm/games/game/ai-players/visitor/continue", {"expected_epoch": 7})
    ]
    assert s["turn"] == 19 and "Nera" in s["errors"]
    api.peer.assert_not_called()


def test_seat_renewal_cannot_hide_rejected_host_or_skip_required_travel(play, monkeypatch):
    s, scene, api = play
    s["models"]["Nera"] = "peer"
    s["scope"] = dict(world_id="world", branch_id="branch", run_id="run")
    s["seats"] = {"Nera": {"entity": "n"}}
    monkeypatch.setattr("kernel.lantern.director.direct", Mock())
    api.call.side_effect = [HostError("seat"), HostError("host")]
    with pytest.raises(HostError, match="host"):
        step(s, api, lambda: scene, Mock(), Mock(), Event())
    s.update(phase="Outward", turn=0)
    api.call.side_effect = HostError("required")
    with pytest.raises(HostError, match="required"):
        step(s, api, lambda: scene, Mock(), Mock(), Event())
    api.peer.assert_not_called()
    assert not s["errors"]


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
