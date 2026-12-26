"""Portable host controls, role isolation and the receipt-gated ending."""

import json
import os
from datetime import UTC, datetime
from threading import Event
from unittest.mock import Mock
from urllib.error import HTTPError
from uuid import uuid4

import pytest

from cognition.outing import Record, Site, Traveller
from kernel.api.lantern import API, Control, Host, valid_models, write_private
from kernel.api.provider_settings import Providers
from kernel.lantern.director import check_host, choose, options_for, propose, step, turn
from kernel.lantern.game import CAST, INN, SITES, fresh
from kernel.lantern.intent import commitment, player_operation, remember
from kernel.lantern.records import Scene
from kernel.lantern.transport import HostError, Pending
from tests.unit.kernel.test_hosted_access import account, configure_table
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


def explore(table):
    east = "Try to take one step east"
    table.update(
        phase="Explore",
        seats={"Nera": {"key": "grant"}, "Torren": {"recent_lines": ["unseen"]}},
        feed=[{"text": "secret host view"}],
    )
    table["models"]["Nera"] = "hosted"
    view = dict(
        turn="first",
        actions=[east],
        speech_actions=["Say greet in a normal voice"],
        scene=dict(
            identity=dict(name="Nera", motives=["Find the crew"]),
            surroundings=[dict(reference="self", position=dict(area="one", x=0, y=0))],
            destinations=[
                dict(
                    key="route-1",
                    name="East Causeway",
                    x=5,
                    y=-1,
                    steps=[east],
                    continuing=False,
                    here=False,
                )
            ],
            heard_speech=[dict(speaker="Cinder", text="I'll visit the East Causeway.")],
        ),
    )
    api = Mock()
    api.call.return_value = dict(
        user=dict(
            user_id=table["owner"],
            actor_id=table["actor"],
            is_admin=True,
            password_change_required=False,
        )
    )
    api.peer.side_effect = lambda _, op: (
        view
        if op["op"] == "observe"
        else dict(turn=view["turn"], action=op["action"], accepted=True)
    )
    return view, api


@pytest.mark.parametrize("action", ["say", "GO East Causeway"])
def test_spoken_trip_uses_fresh_key_after_restart(table, action):
    view, api = explore(table)
    client = Mock(timeout=1, model_version="test", runtime_kind="HOSTED_LLM")
    client._payload.return_value = b"{}"
    client._chat.return_value = (
        json.dumps(dict(action=action, text="I’ll check the East Causeway.")),
        None,
    )
    recall = Mock(return_value=[{"text": "crew"}])
    assert turn(table, api, "Nera", lambda _: client, Event(), recall)
    proposal = api.peer.call_args.args[1]
    assert proposal["action"] == view["speech_actions"][0]
    assert proposal["destination"] == "route-1" and proposal["text"].startswith("I’ll")
    assert recall.call_args.args[0] == "Nera"
    assert "Find the crew" in recall.call_args.args[1]
    prompt = client._payload.call_args.args[1]
    assert "secret host view" not in prompt and "unseen" not in prompt
    assert json.loads(prompt)["scene"]["older_memories"] == [{"text": "crew"}]
    view["turn"] = "next"
    view["scene"]["destinations"][0].update(key="route-4", continuing=True)
    restored = json.loads(json.dumps(table))
    assert turn(restored, api, "Nera", lambda _: client, Event(), recall)
    assert api.peer.call_args.args[1] == dict(
        op="act", turn="next", destination="route-4", action=view["actions"][0]
    )
    assert client._chat.call_count == recall.call_count == 1
    assert not restored["seats"]["Nera"].get("act_next")


def test_speech_needs_action_but_threat_or_missing_route_can_wait(table, monkeypatch):
    view, api = explore(table)
    decide = Mock(return_value=("say", "We can ask a warden."))
    monkeypatch.setattr("kernel.lantern.director.choose", decide)
    assert turn(table, api, "Nera", Mock(), Event())
    assert "destination" not in api.peer.call_args.args[1]  # Cinder's promise belongs to Cinder.
    decide.return_value = ("WAIT", "")
    view["scene"]["destinations"][0]["continuing"] = True
    view["scene"]["travel_interrupted"] = True
    assert not turn(table, api, "Nera", Mock(), Event())
    assert "say" not in decide.call_args.args[3] and "WAIT" in decide.call_args.args[3]
    assert decide.call_args.args[2]["your_last_lines"] == ["We can ask a warden."]
    view["scene"].update(travel_interrupted=False, destinations=[])
    assert not turn(table, api, "Nera", Mock(), Event())
    assert decide.call_args.args[3] == ["MOVE east", "WAIT"]
    assert api.peer.call_args.args[1] == {"op": "observe"}


def test_repeated_promises_blocked_without_assuming_ambiguous_destinations(table):
    view, _ = explore(table)
    seat = table["seats"]["Nera"]
    remember(seat, {"text": "I'll visit the East Causeway!"})
    remember(seat, {"action": "Try to take one step east"})
    assert (
        player_operation(view, seat, "say", "I will visit the east causeway.", exploring=True)
        is None
    )
    assert seat["act_next"]
    assert (
        player_operation(view, seat, "GO route-1", "I'll visit the East Causeway!", exploring=True)[
            "action"
        ]
        == view["actions"][0]
    )
    for line in (
        "Check the East Causeway.",
        "I won't check the East Causeway.",
        "I’ll visit the East Causeway?",
        "I’ll visit the East Causeway if he agrees.",
        "I’m going to an unknown place.",
        "Lark says I’ll visit the East Causeway.",
    ):
        assert commitment(view, line) is None
    assert commitment(view, "I’m heading to the East Causeway.") == "GO route-1"
    # Asking for passage is a travel plan, never proof of admission.
    assert commitment(view, "I’ll seek passage at East Causeway") == "GO route-1"
    assert commitment(view, "I’ll seek passage at East Causeway if it opens") is None
    view["scene"]["destinations"] *= 2
    assert commitment(view, "I’m heading to the East Causeway.") is None


def test_fresh_go_ignores_ambiguous_text_and_does_not_parrot_a_heard_line(table):
    view, _ = explore(table)
    seat = table["seats"]["Nera"]
    view["scene"]["heard_speech"].append(dict(speaker="Serev", text="I'll visit East Causeway."))
    # A short echo from the live outing. Honor GO but drop the redundant speech.
    assert player_operation(
        view, seat, "GO route-1", "I’ll visit East Causeway.", exploring=True
    ) == dict(op="act", turn=view["turn"], destination="route-1", action=view["actions"][0])
    words = "Has anyone seen the crew around here?"
    view["scene"]["heard_speech"].append(dict(speaker="Vesper", text=words))
    assert player_operation(view, seat, "say", words, exploring=True) is None
    seat.clear()
    for line in ("I’ll check the Market Arch.", "I’m going to wait.", words, ""):
        payload = player_operation(view, seat, "GO route-1", line, exploring=True)
        assert payload == dict(
            op="act", turn=view["turn"], destination="route-1", action=view["actions"][0]
        )


@pytest.mark.parametrize(
    "turn_id,action", [("other", "Say greet in a normal voice"), ("first", "other")]
)
def test_stale_receipt_never_becomes_a_spoken_memory(table, monkeypatch, turn_id, action):
    view, api = explore(table)
    monkeypatch.setattr("kernel.lantern.director.choose", Mock(return_value=("say", "Hello.")))
    api.peer.side_effect = [view, dict(accepted=True, turn=turn_id, action=action)]
    with pytest.raises(Pending):
        turn(table, api, "Nera", Mock(), Event())
    assert "recent_lines" not in table["seats"]["Nera"]


def home_scene():
    inn = Site("harbor", *SITES[INN])
    players = {n: Traveller(uuid4(), n, inn, 9) for n in CAST}
    moves = [
        Record(i, player.entity, "tabletop.spatial.move", inn)
        for i, player in enumerate(players.values(), 11)
    ]
    return Scene(players, moves, [], {}, 20, None, "LIVE", "LIVE", False)


@pytest.mark.parametrize("freeze", [False, True])
def test_continue_never_overwrites_or_forks_a_finished_session(monkeypatch, tmp_path, freeze):
    app, admin, world = configure_table(monkeypatch, tmp_path)
    _, dm = account(app, admin, world, ["DM"])
    _, stranger = account(app, admin, world, ["DM"])
    if freeze:
        instant = datetime.now(UTC)

        class StillClock(datetime):
            @classmethod
            def now(cls, tz=None):
                return instant.astimezone(tz)

        monkeypatch.setattr("domains.tabletop.portal.datetime", StillClock)
    game = dm.post(
        "/api/v2/dm/games", json={"world_id": world, "name": "Test", "status": "LIVE"}
    ).get_json()
    root = f"/api/v2/dm/games/{game['game_id']}/sessions"
    first = dm.post(root, json={"title": "Night", "status": "LIVE"}).get_json()
    path = root + "/" + first["session_id"]
    assert dm.post(path + "/continue", json={}).status_code >= 400
    notes = {"public_notes": "Six returned", "dm_notes": "Private"}
    finished = dm.post(path + "/finish", json=notes).get_json()
    assert stranger.post(path + "/continue", json={}).status_code == 403
    second = dm.post(path + "/continue", json={}).get_json()
    assert second["status"] == "LIVE" and not second["dm_notes"]
    assert second["session_id"] != first["session_id"]
    assert dm.post(path + "/continue", json={}).get_json() == second
    assert dm.post(path + "/finish", json=notes).get_json() == finished
    sessions = dm.get("/api/v2/games/" + game["game_id"] + "/sessions").get_json()["items"]
    assert len(sessions) == 2 and second in sessions and finished in sessions
    other = root + "/" + second["session_id"]
    assert dm.post(other + "/finish", json={}).status_code == 200
    assert dm.post(path + "/continue", json={}).status_code >= 400
    third = dm.post(other + "/continue", json={}).get_json()
    assert third["status"] == "LIVE"
    if freeze:
        assert first["started_at"] == second["started_at"] == third["started_at"]
        latest = root + "/" + third["session_id"]
        assert dm.post(latest + "/finish", json={}).status_code == 200
        fourth = dm.post(latest + "/continue", json={}).get_json()
        assert fourth["status"] == "LIVE"
        latest = root + "/" + fourth["session_id"]
        assert dm.post(latest + "/finish", json={}).status_code == 200
        unrelated = dm.post(root, json={"title": "Other", "status": "LIVE"}).get_json()
        assert unrelated["started_at"] == fourth["started_at"]
        other = root + "/" + unrelated["session_id"]
        assert dm.patch(other, json={"status": "COMPLETED"}).status_code == 200
        assert dm.post(latest + "/continue", json={}).status_code >= 400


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


def test_continuation_keeps_party_and_never_reissues_the_invitation(table):
    table.update(chapter=2, phase="Company", markers={"0": "Nera"})
    api = Mock()
    step(table, api, home_scene, Mock(), Mock(), Event())
    assert table["phase"] == "Challenge"
    assert table["markers"] == {}
    api.peer.assert_not_called()
    api.command.assert_not_called()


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


@pytest.fixture
def routes(tmp_path, monkeypatch):
    monkeypatch.setenv("TTDM_PROVIDER_DIR", str(tmp_path / "profiles"))
    monkeypatch.setenv("TTDM_OPENROUTER_DM_MODEL", "meta/muse-spark-1.3")
    monkeypatch.setenv("TTDM_OPENROUTER_BASE_MODEL", "meta/muse-ember-1.1:free")
    monkeypatch.setenv("OPENROUTER_API_KEY", "private-test-only")
    monkeypatch.setenv("TTDM_OLLAMA_FALLBACK_MODEL", "local")
    return Providers(tmp_path / "out", tmp_path / "static")


@pytest.mark.parametrize(
    "model", ["nvidia/nemotron-3.5-lightning", "deepseek/deepseek-v4-flash", "tencent/hy4.1-flash"]
)
def test_leave_room_for_a_move_without_rewriting_saved_routes(routes, model):
    client = routes.lantern("openrouter:" + model)
    assert client.model_version == model
    payload = json.loads(client._payload("guide", "scene", 1))
    assert payload["reasoning"] == {"effort": "none", "exclude": True}
    assert payload["max_tokens"] == 960
    previous = routes.lantern("openrouter:nvidia/nemotron-3-nano-30b-a3b")
    assert previous.model_version == "nvidia/nemotron-3-nano-30b-a3b"
    assert previous.reasoning_effort == "low"
    assert routes.lantern("env:ollama").reasoning_effort is None


def test_defaults_and_six_model_overrides_do_not_copy_the_key(routes, monkeypatch, table):
    refs = {n: "openrouter:vendor/" + n.lower() for n in CAST}
    config = routes.lantern_options()
    assert config == dict(
        dm="openrouter:meta/muse-spark-1.3",
        player="openrouter:meta/muse-ember-1.1:free",
        local="local",
        router=True,
    )
    table["models"] = {**refs, "DM": config["dm"]}
    assert valid_models(table["models"], set(), router=True)
    assert not valid_models(table["models"], set())
    clients = [routes.lantern(v) for v in refs.values()]
    assert len({c.model_version for c in clients}) == 6
    assert all(
        c.base_url == "https://openrouter.ai/api/v1" and c.api_key == "private-test-only"
        for c in clients
    )
    assert "private-test-only" not in json.dumps([config, table])
    assert routes.store.list_profiles() == []
    assert not routes.lantern("env:ollama").api_key
    monkeypatch.delenv("OPENROUTER_API_KEY")
    assert routes.lantern_options()["dm"] == "env:ollama"
    # The resolver never substitutes local behind the director's back.
    assert routes.lantern(config["player"]) is None
    monkeypatch.delenv("TTDM_OLLAMA_FALLBACK_MODEL")
    assert routes.lantern_options() == dict(dm="rules", player="rules", local="", router=False)
    assert routes.lantern(config["player"]) is None


@pytest.mark.parametrize(
    "value",
    [
        "https://example.org",
        "vendor/../../model",
        "vendor/foo?key=x",
        "vendor/",
        "vendor/" + ("x" * 121),
        "sk-key/test",
        "foo/bar\n",
    ],
)
def test_installation_key_only_accepts_model_identifiers(value):
    assert not Providers.router_ref("openrouter:" + value)


@pytest.mark.parametrize("status", [401, 402, 403, 404, 429, 503])
def test_openrouter_outage_requires_fresh_decision_without_key_leak(
    routes, monkeypatch, table, status
):
    sent = []

    class Transport:
        def open(self, request, timeout):
            sent.append(request.full_url)
            if request.full_url.startswith("https://openrouter.ai/"):
                assert request.get_header("Authorization") == "Bearer private-test-only"
                raise HTTPError(request.full_url, status, "failure", {}, None)
            assert not request.get_header("Authorization")
            response = Mock()
            response.read.return_value = json.dumps(
                dict(
                    choices=[
                        dict(message=dict(content=json.dumps(dict(action="say", text="Welcome."))))
                    ]
                )
            ).encode()
            from contextlib import nullcontext

            return nullcontext(response)

    monkeypatch.setattr("cognition.openai_compatible.build_opener", lambda _: Transport())
    table["models"]["DM"] = routes.lantern_options()["dm"]

    def decide():
        return choose(table, "DM", {}, ["say"], ("say", "default"), routes.lantern)

    with pytest.raises(Pending):
        decide()
    assert "audit" not in table and len(sent) == 1
    assert routes.lantern("openrouter:vendor/other").runtime_kind == "HOSTED_LLM"
    assert decide() == ("say", "Welcome.")
    assert table["audit"]["DM"]["local"] == 1
    assert "private-test-only" not in json.dumps(table)
    assert table["model_health"]["DM"][table["models"]["DM"]]["failures"] == 1


def test_bad_reply_preserves_control_and_local_errors_remain_bounded(routes, table, monkeypatch):
    table["models"]["Nera"] = "openrouter:vendor/hosted"
    monkeypatch.setattr(
        "cognition.openai_compatible.OpenAICompatibleChat._chat",
        lambda *args: ('{"action":"impossible"}', None),
    )
    with pytest.raises(Pending):
        choose(table, "Nera", {}, ["say"], ("say", ""), routes.lantern)
    with pytest.raises(Pending):
        choose(table, "Nera", {}, ["say"], ("say", ""), routes.lantern)
    assert "audit" not in table
    assert table["model_health"]["Nera"]["env:ollama"]["reason"] == "Invalid decision"


@pytest.mark.parametrize(
    ("kind", "expected"), [("combat.attack", "exchange"), ("dialogue.speak", "settled")]
)
def test_recover_committed_verdict_before_asking_again(table, kind, expected):
    table.update(phase="Verdict", outcome="settled")
    scene = home_scene()
    scene.beats["verdict"] = (10, "tabletop." + kind)
    api, model = Mock(), Mock()
    step(table, api, lambda: scene, model, Mock(), Event())
    assert table["phase"] == "Return" and table["outcome"] == expected and table["resolved"] == 10
    api.command.assert_not_called()
    model.assert_not_called()
