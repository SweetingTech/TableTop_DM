"""Portable host controls, role isolation and the receipt-gated ending."""

import json
import os
from threading import Event
from unittest.mock import Mock
from uuid import uuid4

import pytest

from cognition.outing import Record, Site, Traveller
from kernel.api.lantern import API, Control, Host, valid_models, write_private
from kernel.lantern.director import check_host, options_for, propose, step
from kernel.lantern.game import CAST, INN, SITES, fresh
from kernel.lantern.records import Scene
from kernel.lantern.transport import HostError
from tests.unit.kernel.test_hosted_access import account
from tests.unit.kernel.test_provider_settings_api import signed_in

pytestmark = pytest.mark.unit


@pytest.fixture
def table():
    models = dict.fromkeys(["DM", *CAST], "rules")
    state = fresh(str(uuid4()), str(uuid4()), models)
    state.update(
        scope={"branch_id": str(uuid4()), "run_id": str(uuid4()), "world_id": str(uuid4())},
        zone="harbor",
        session=str(uuid4()),
        game=str(uuid4()),
        start=0,
        resolved=10,
        outcome="settled",
        phase="Return",
    )
    return state


def test_lantern_requires_admin_session_and_opt_in(monkeypatch, tmp_path):
    monkeypatch.delenv("TTDM_LANTERN_ENABLED", raising=False)
    app, admin = signed_in(monkeypatch, tmp_path)
    _, dm = account(app, admin, str(app.extensions["demo_ids"]["world_id"]), ["DM", "PLAYER"])
    automation = app.test_client()
    automation.environ_base["HTTP_X_TTDM_OPERATOR_TOKEN"] = os.environ["TTDM_OPERATOR_TOKEN"]
    for client, status in ((app.test_client(), 401), (dm, 403), (automation, 403)):
        assert client.get(API).status_code == status
        assert client.post(API, json={"action": "new"}).status_code == status
    assert admin.get(API).get_json() == {"enabled": False}
    assert admin.post(API, json={"action": "new"}).status_code == 405


def test_controllers_require_six_seats_and_a_host(table):
    models = table["models"]
    assert len(CAST) == 6
    assert valid_models(models, set())
    assert valid_models({**models, "DM": "saved", "Vesper": "peer"}, {"saved"})
    assert not valid_models({**models, "DM": "peer"}, set())
    assert not valid_models({**models, "Nera": "missing"}, set())
    assert not valid_models({**models, "extra": "rules"}, set())
    models.pop("Cinder")
    assert not valid_models(models, set())


def test_external_credential_is_one_time_and_table_scoped(tmp_path, table):
    table["models"]["Cinder"] = "peer"
    table.update(phase="Ready", seats={"Cinder": {"key": "private-grant"}})
    file = tmp_path / "host.json"
    write_private(file, table)
    host = Host(file, "unused", Mock())
    user = Mock()
    view = host.handle(user, None, "cookie")
    assert view["pending"] == ["Cinder"]
    assert "private-grant" not in json.dumps(view)
    with pytest.raises(HostError):
        host.handle(user, Control(action="start", table=table["id"]), "cookie")
    with pytest.raises(HostError):
        host.handle(user, Control(action="claim", table="old", seat="Cinder"), "cookie")
    claim = Control(action="claim", table=table["id"], seat="Cinder")
    assert host.handle(user, claim, "cookie") == {"token": "private-grant"}
    restarted = Host(file, "unused", Mock())
    assert restarted.handle(user, None, "cookie")["pending"] == []
    assert "private-grant" not in file.read_text()
    with pytest.raises(HostError):
        restarted.handle(user, claim, "cookie")


@pytest.mark.parametrize(
    "proposal",
    [
        {"action": "CONTEST"},
        {"action": "say", "text": ""},
        {"action": "say", "text": "two\nlines"},
        {"action": "say", "text": "x" * 221},
    ],
)
def test_provider_cannot_invent_an_action_or_send_invalid_speech(proposal):
    client = Mock(timeout=1)
    client._payload.return_value = b"{}"
    client._chat.return_value = json.dumps(proposal), {}
    with pytest.raises(ValueError):
        propose(client, "Mira", {}, ["say"], 31)


def test_authority_must_still_match_the_host(table):
    api = Mock()
    user = dict(
        is_admin=True,
        password_change_required=False,
        user_id=table["owner"],
        actor_id=table["actor"],
    )
    api.call.return_value = {"user": user}
    check_host(api, table)
    for key, value in (
        ("is_admin", False),
        ("password_change_required", True),
        ("user_id", "other"),
        ("actor_id", "other"),
    ):
        api.call.return_value = {"user": {**user, key: value}}
        with pytest.raises(HostError):
            check_host(api, table)


def test_schema_bounds_decision_and_requires_a_real_farewell():
    client = Mock(timeout=1)
    client._payload.return_value = b"{}"
    client._chat.return_value = '{"action":"STAND_DOWN","text":"Keep your copper."}', None
    assert propose(client, "Rusk", {}, ["STAND_DOWN"], 12) == ("STAND_DOWN", "Keep your copper.")
    payload = json.loads(client._chat.call_args.args[0])
    fields = payload["response_format"]["json_schema"]["schema"]["properties"]
    assert fields["action"]["enum"] == ["STAND_DOWN"]
    assert fields["text"]["minLength"] == 1
    client._chat.return_value = '{"action":"STAND_DOWN","text":""}', None
    with pytest.raises(ValueError):
        propose(client, "Rusk", {}, ["STAND_DOWN"], 12)


def test_manager_enables_only_local_lantern_on_the_published_port(monkeypatch, tmp_path):
    from scripts import manage

    environment = tmp_path / ".env"
    environment.write_text("PORT=8137\n")
    monkeypatch.setattr(manage, "ENV_FILE", environment)
    monkeypatch.setattr(manage, "ensure_env", Mock())
    monkeypatch.setattr(manage, "compose", Mock())
    monkeypatch.setattr(manage, "wait_ready", Mock(return_value={"ready": True}))
    for key in ("PORT", "TTDM_A2A_PUBLIC_URL", "TTDM_LANTERN_ENABLED"):
        monkeypatch.setenv(key, "")
    manage.start(Mock(lantern=True, reset=False, no_build=False, timeout=45))
    assert os.environ["TTDM_LANTERN_ENABLED"] == "1"
    assert os.environ["TTDM_A2A_PUBLIC_URL"] == "http://127.0.0.1:8137"
    manage.wait_ready.assert_called_once_with("http://127.0.0.1:8137/readyz", 45)
    assert "--build" in manage.compose.call_args.args
    assert "down" not in str(manage.compose.call_args_list)


def test_out_of_sight_meeting_uses_currently_offered_steps():
    east = "Try to take one step east"
    scene = {"surroundings": [{"reference": "self", "position": {"x": -2, "y": 0}}]}
    view = {"scene": scene, "actions": [east], "speech_actions": []}
    assert options_for(view, "Outward", "Lark")[0] == ["MOVE east", "WAIT"]
    scene["destinations"] = [{"key": "route-a", "name": INN, "x": 0, "y": 0, "steps": [east]}]
    assert options_for(view, "Outward", "Lark")[0] == ["GO route-a", "WAIT"]
    view["actions"] = []
    assert options_for(view, "Outward", "Lark")[0] == ["WAIT"]


def home_scene():
    inn = Site("harbor", *SITES[INN])
    players = {n: Traveller(uuid4(), n, inn, 9) for n in CAST}
    moves = [
        Record(i, player.entity, "tabletop.spatial.move", inn)
        for i, player in enumerate(players.values(), 11)
    ]
    return Scene(players, moves, [], {}, 20, None, "LIVE", "LIVE", False)


def test_all_six_fresh_moves_required_before_finish(table):
    scene = home_scene()
    api = Mock()
    api.call.return_value = {"status": "COMPLETED"}
    first = scene.records.pop(0)
    scene.records.insert(0, Record(10, first.actor, first.command, first.position))
    with pytest.raises(ValueError, match="not everyone has returned"):
        step(table, api, lambda: scene, Mock(), Mock(), Event())
    api.call.assert_not_called()
    scene.records[0] = first
    step(table, api, lambda: scene, Mock(), Mock(), Event())
    assert table["phase"] == "Completed"
    method, path, body = api.call.call_args.args
    assert method == "POST" and path.endswith(f"/sessions/{table['session']}/finish")
    assert "All 6 travellers returned" in body["public_notes"]
    assert all(name in body["dm_notes"] for name in CAST)


def test_director_never_plays_for_disconnected_peer(table):
    table.update(phase="Introductions", turn=0)
    table["models"]["Nera"] = "peer"
    api, model = Mock(), Mock()
    step(table, api, home_scene, model, Mock(), Event())
    api.peer.assert_not_called()
    model.assert_not_called()
    assert table["phase"] == "Introductions"


def test_paused_session_cannot_finish_even_when_everyone_is_home(table):
    scene = home_scene()
    scene.game_status = "PAUSED"
    api = Mock()
    with pytest.raises(HostError):
        step(table, api, lambda: scene, Mock(), Mock(), Event())
    api.call.assert_not_called()
    assert table["phase"] == "Return"
