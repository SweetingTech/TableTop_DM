"""Last Lantern's private index, rolling notes and event-time recall."""

import json
from dataclasses import replace
from unittest.mock import Mock
from uuid import UUID, uuid4

import pytest
from flask import Flask

from cognition.outing import Record, Site, Traveller
from domains.tabletop.combat import AttackResult
from kernel.api.lantern import API, Control, Host, public, register_lantern, write_private
from kernel.lantern.director import refresh
from kernel.lantern.game import CAST, FOE, fresh
from kernel.lantern.records import Scene
from kernel.lantern.replay import MOVE, PAGE, RECENT, SPEECH, Ledger
from kernel.lantern.transport import HostError

pytestmark = pytest.mark.unit


@pytest.fixture
def table(tmp_path):
    state = fresh(str(uuid4()), str(uuid4()), dict.fromkeys(["DM", *CAST], "rules"))
    state.update(phase="Explore", seats={"Nera": {"key": "private-seat-grant"}})
    path = tmp_path / "lantern"
    path.mkdir()
    file = path / (UUID(state["owner"]).hex + ".json")
    return state, file, Ledger(file, state["id"])


def speech(seq, name, text):
    return dict(id=seq, at="2026-12-15T12:00:00+00:00", name=name, kind=SPEECH, text=text)


def scene(lines, previous=0):
    players = {
        name: Traveller(uuid4(), name, Site("harbor", *spec[-1]), 10) for name, spec in CAST.items()
    }
    return Scene(
        players,
        [],
        lines,
        {FOE: [], "Mira": []},
        60,
        None,
        "LIVE",
        "LIVE",
        False,
        previous=previous,
    )


def test_chat_map_preserves_direct_grants_at_speech_time(table):
    state, _, ledger = table
    first = scene([speech(11, "Nera", "North?"), speech(19, "Nera", "Wait.")])
    first.witnesses = {11: {"Nera", "Lark", "Cinder"}, 19: {"Nera"}}
    refresh(state, first, ledger)
    first.witnesses[11] = {"Serev"}
    refresh(state, first, ledger)
    assert [e["heardBy"] for e in ledger.page(1)["events"]] == [["Cinder", "Lark"], []]
    assert not ledger.recall("Serev", "North")


def test_search_and_scoped_recall_survive_feed_rollover(table):
    state, _, ledger = table
    lines = [speech(7, "Mira", "A sapphire at the quay.")]
    lines += [speech(i * 10, "Lark", f"Harbor bell {i}") for i in range(2, 258)]
    lines.append(speech(2580, "Lark", "The sapphire is missing."))
    view = scene(lines)
    view.witnesses = {7: {FOE}, 2580: {FOE}}
    refresh(state, view, ledger)

    assert state["feed"] == lines[-250:]
    assert state["entries"] == len(lines)
    assert state["through"] == 2580
    memory = state["memory"]
    assert memory["recent"] == RECENT + len(lines) % RECENT
    assert len(memory["notes"]) == 3
    note = memory["notes"][0]
    assert note["last"] == lines[-memory["recent"] - 1]["id"]
    assert note["first"] == lines[-memory["recent"] - RECENT]["id"]
    assert "spoken lines" in note["counts"]
    assert f"#{note['last']} Lark said" in note["highlights"][-1]
    assert state["feed"][-1]["text"] == lines[-1]["text"]

    first = ledger.search('MIRA "sapp"*', 0)
    assert [row["id"] for row in first["items"]] == [7]
    assert not first["more"] and "roster" not in first["items"][0]
    assert ledger.search("()*", 0) == {"items": [], "more": False}
    assert ledger.search("Mira OR Lark", 0)["items"] == []
    # Only the actual witness and the speaker can recall the old utterance.
    # The newest speech is already in the current window and should not be repeated.
    expected = [dict(id=7, name="Mira", text=lines[0]["text"])]
    assert ledger.recall(FOE, "Who has the sapphire?") == [{**expected[0], "name": "Unknown"}]
    assert ledger.recall(FOE, "Mira") == []
    assert ledger.recall("Mira", "sapphire") == expected
    assert ledger.recall("Lark", "sapphire") == []
    assert ledger.recall("Nera", "sapphire") == []
    assert len(ledger.recall("Lark", "harbor")) == 3
    assert ledger.recall(FOE, "harbor") == []

    cursor = 0
    ids = []
    while True:
        page = ledger.search("", cursor)
        assert 0 < len(page["items"]) <= PAGE
        ids.extend(row["id"] for row in page["items"])
        if not page["more"]:
            break
        new_cursor = page["items"][-1]["n"]
        assert new_cursor < (cursor or len(lines) + 1)
        cursor = new_cursor
    assert ids == [row["id"] for row in reversed(lines)]
    for position in (0, 130, len(lines)):
        replay = ledger.page(position)
        assert replay["total"] == len(lines)
        events = replay["events"]
        assert len(events) <= PAGE
        assert max(1, position) in [row["n"] for row in events]
        assert all(row["id"] == lines[row["n"] - 1]["id"] for row in events)


def test_rolling_model_notes_are_personal_and_never_replace_current_context(table):
    state, _, ledger = table
    lines = [
        speech(2, "Mira", "The sapphire is safe."),
        dict(
            id=3,
            name="Nera",
            kind=MOVE,
            text="Moved to (0, 0) · Last Lantern Hearth",
            position={"x": 0, "y": 0},
        ),
        speech(4, "Lark", "Private conversation at the forge."),
        *[speech(i, "Cinder", "Fresh observations") for i in range(5, 17)],
    ]
    view = scene(lines)
    view.witnesses = {2: {"Nera"}}
    refresh(state, view, ledger)
    memories = ledger.memories("Nera", "sapphire Hearth private")
    assert memories[0]["visited"] == ["Last Lantern Hearth"]
    assert memories[0]["recalled_speech"] == [dict(name="Unknown", said="The sapphire is safe.")]
    assert ledger.memories("Torren", "Hearth sapphire") == []
    assert all("id" not in m and "roster" not in m for m in memories)
    assert "Private conversation" not in json.dumps(memories)
    assert "Fresh observations" not in json.dumps(memories)
    assert state["feed"][-1]["text"] == "Fresh observations"


def test_replay_tracks_committed_motion_and_damage_not_promises(table):
    state, _, ledger = table
    kind = "tabletop.combat.attack"
    lines = [
        speech(1, "Nera", "Moved to (5, -1) · East Causeway"),
        dict(id=3, name="Nera", kind=MOVE, text="Moved to (0, -1)", position={"x": 0, "y": -1}),
        dict(id=8, name=FOE, kind=kind, text="2 damage", target="Nera", hp=8),
        speech(9, "Nera", "I made it."),
    ]
    view = scene(lines)
    nera = view.players["Nera"]
    view.players["Nera"] = replace(nera, position=Site("harbor", 0, -1), hp=8)
    hit = AttackResult(
        attacker_id=uuid4(),
        target_id=nera.entity,
        attack_roll=16,
        hit=True,
        damage=2,
        hp_before=10,
        hp_after=8,
    )
    view.records = [Record(8, hit.attacker_id, kind, attack=hit)]
    refresh(state, view, ledger)
    replay = ledger.page(0)
    assert replay["opening"] == replay["events"][0]["roster"]
    heroes = [next(p for p in e["roster"] if p["name"] == "Nera") for e in replay["events"]]
    assert [(p["x"], p["y"], p["hp"]) for p in heroes] == [
        (-1, -1, 10),
        (0, -1, 10),
        (0, -1, 8),
        (0, -1, 8),
    ]
    assert replay["events"][-1]["roster"] == view.roster()
    assert state["had_attack"]


def test_incremental_refresh_after_interrupted_host_save(table):
    state, file, ledger = table
    first = scene([speech(i, "Mira", f"Bell {i}") for i in range(1, 13)])
    first.heard[FOE] = [line["text"] for line in first.lines]
    refresh(state, first, ledger)
    assert state["recent_heard"][FOE] == first.heard[FOE][-6:]
    write_private(file, state)
    tail = scene([speech(i, "Nera", f"Chime {i}") for i in range(13, 25)], previous=12)
    refresh(state, tail, ledger)
    # Simulate a crash after the index commit but before the checkpoint replacement.
    restored = json.loads(file.read_text())
    reopened = Ledger(file, restored["id"])
    refresh(restored, tail, reopened)
    assert restored["feed"] == first.lines + tail.lines
    assert restored["memory"] == state["memory"]
    assert restored["memory"]["notes"][0]["last"] == 12
    assert reopened.page(24)["total"] == 24
    assert len(reopened.search("chime", 0)["items"]) == 12
    empty = scene([], previous=24)
    assert empty.high == 24
    refresh(restored, empty, reopened)
    assert restored["through"] == 24 and restored["feed"] == state["feed"]
    other = Ledger(file, uuid4().hex)
    with pytest.raises(HostError):
        other.capture(restored, tail)


def test_new_table_archives_only_the_same_hosts_public_replay(table, monkeypatch):
    state, file, ledger = table
    refresh(state, scene([speech(11, "Mira", "Amber glass")]), ledger)
    state.update(phase="Completed", recent_heard={FOE: ["private-hearing"]})
    write_private(file, state)
    providers = Mock()
    providers.store.list_profiles.return_value = []
    providers.lantern_options.return_value = {"local": False, "router": False}
    host = Host(file, "unused", providers)
    user = Mock(user_id=state["owner"], actor_id=state["actor"])
    monkeypatch.setattr("kernel.api.lantern.threading", Mock())
    view = host.handle(user, Control(action="new", table=state["id"], models=state["models"]), "")
    assert view["id"] != state["id"]
    assert view["archives"] == [{k: state[k] for k in ("id", "created", "entries", "phase")}]
    restarted = Host(file, "unused", providers)
    old = restarted.transcript(state["id"])
    assert old["events"][0]["text"] == "Amber glass"
    assert restarted.transcript(state["id"], search="amber")["items"][0]["id"] == 11
    for response in (public(state), view, old):
        assert "private-seat-grant" not in json.dumps(response)
        assert "private-hearing" not in json.dumps(response)
    with pytest.raises(HostError):
        restarted.transcript(uuid4().hex)
    with pytest.raises(HostError):
        Host(file.with_name("other.json"), "unused", providers).transcript(state["id"])


def test_parked_table_needs_private_save_and_a_paused_host(table, monkeypatch):
    state, file, ledger = table
    refresh(state, scene([speech(5, "Mira", "Amber")]), ledger)
    state.update(phase="Completed", session=str(uuid4()))
    host = Host(file, "unused", Mock())
    saved = host.park(state)
    assert saved[0]["saved"] and "private-seat-grant" not in json.dumps(saved)
    active = dict(state, id=uuid4().hex, session=str(uuid4()), phase="Explore", archives=saved)
    write_private(file, active)
    user = Mock(user_id=active["owner"], actor_id=active["actor"])
    action = Control(action="restore", table=active["id"], target=state["id"])
    read = Mock(return_value=scene([]))
    monkeypatch.setattr("kernel.api.lantern.read_scene", read)
    monkeypatch.setattr("kernel.api.lantern.check_host", Mock())
    with pytest.raises(HostError, match="Pause"):
        host.handle(user, action, "cookie")
    with pytest.raises(HostError, match="no playable"):
        host.handle(user, action.model_copy(update={"target": "../missing"}), "cookie")
    parked = ledger.file.with_suffix(".save")
    write_private(parked, dict(state, owner=str(uuid4())))
    read.return_value.game_status = "PAUSED"
    with pytest.raises(HostError, match="belong"):
        host.handle(user, action, "cookie")
    assert json.loads(file.read_text()) == active
    write_private(parked, state)
    read.side_effect = [
        read.return_value,
        replace(scene([]), game_status="LOBBY", session_status="COMPLETED"),
    ]
    view = Host(file, "unused", Mock()).handle(user, action, "cookie")
    assert view["id"] == state["id"] and not view["running"] and not parked.exists()
    assert view["archives"][0]["id"] == active["id"] and view["archives"][0]["saved"]
    assert "private-seat-grant" not in json.dumps(view)
    assert json.loads(file.read_text())["seats"] == state["seats"]


def test_transcript_endpoint_is_scoped_and_bounds_checked(table, tmp_path, monkeypatch):
    state, file, ledger = table
    refresh(state, scene([speech(2, "Mira", "Amber")]), ledger)
    write_private(file, state)
    user = Mock(user_id=UUID(state["owner"]), is_admin=True)
    app = Flask(__name__)
    app.testing = True
    monkeypatch.setenv("TTDM_LANTERN_ENABLED", "1")
    monkeypatch.setenv("TTDM_PROVIDER_DIR", str(tmp_path))
    automation = Mock(return_value=False)
    register_lantern(app, "unused", "loopback", Mock(), lambda: user, automation)
    client = app.test_client()
    url = f"{API}?replay={state['id']}"
    result = client.get(url)
    assert result.status_code == 200 and result.headers["Cache-Control"] == "no-store"
    assert result.json["total"] == 1
    search = API + "/search"
    body = dict(table=state["id"], query="amber")
    assert client.post(search, json=body).json["items"][0]["name"] == "Mira"
    assert client.post(search, json={**body, "extra": True}).status_code == 400
    for bad in ({"before": -1}, {"before": 2**63}, {"query": "a" * 161}):
        assert client.post(search, json={**body, **bad}).status_code == 409
    assert client.get(url + "&cursor=abc").status_code == 400
    for suffix in ("&cursor=-1", "&cursor=2"):
        assert client.get(url + suffix).status_code == 409
    user.user_id = uuid4()
    assert client.get(url).status_code == 409
    assert client.post(search, json=body).status_code == 409
    user.is_admin = False
    with pytest.raises(PermissionError):
        client.get(url)
    user.is_admin = True
    automation.return_value = True
    with pytest.raises(PermissionError):
        client.post(search, json=body)
    with pytest.raises(HostError):
        Ledger(file, "../unknown")
