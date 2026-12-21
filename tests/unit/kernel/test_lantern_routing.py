"""Failures change the next route, never the decision, actor or retained credentials."""

import json
from contextlib import nullcontext
from unittest.mock import Mock
from urllib.error import HTTPError

import pytest

from cognition.openai_compatible import ProviderRequestError
from kernel.api.lantern import Control, Host, public, read_private, write_private
from kernel.api.provider_settings import Providers
from kernel.lantern.company import merge_role, private_state
from kernel.lantern.director import choose
from kernel.lantern.game import CAST, fresh
from kernel.lantern.routing import LOCAL, record
from kernel.lantern.transport import HostError, Pending

pytestmark = pytest.mark.unit
A, B = "openrouter:vendor/one", "openrouter:vendor/two"


@pytest.fixture
def play(tmp_path, monkeypatch):
    monkeypatch.setenv("TTDM_PROVIDER_DIR", str(tmp_path / "private"))
    monkeypatch.setenv("TTDM_OLLAMA_FALLBACK_MODEL", "gemma3:4b")
    monkeypatch.setenv("OPENROUTER_API_KEY", "secret-test")
    host = Host(tmp_path / "state.json", "unused", Providers(tmp_path / "art", tmp_path / "static"))
    state = fresh("u", "a", dict.fromkeys(["DM", *CAST], A))
    state.update(secondary=dict.fromkeys(state["models"], B), session="live", phase="Explore")
    return host, state


def decide(host, state, who="Nera", menu="WAIT"):
    return choose(state, who, {}, [menu], (menu, ""), host.model)


@pytest.mark.parametrize("who", ["DM", "Lark"])
def test_restricted_then_truncated_then_local_then_recovered(play, monkeypatch, who):
    host, s = play
    clock = [12345678.0]
    monkeypatch.setattr("kernel.lantern.routing.time.time", lambda: clock[0])
    sent = []

    def send(req, timeout):
        payload = json.loads(req.data)
        sent.append(
            (
                payload["model"],
                payload["response_format"]["json_schema"]["schema"]["properties"]["action"]["enum"],
            )
        )
        if len(sent) == 1:
            raise HTTPError(req.full_url, 403, "private failure", {}, None)
        if len(sent) == 3:
            assert not req.get_header("Authorization")
            assert "openrouter" not in req.full_url
        response = Mock()
        response.read.return_value = json.dumps(
            dict(
                choices=[
                    dict(
                        message=dict(content=json.dumps(dict(action=sent[-1][1][0], text=""))),
                        finish_reason="length" if len(sent) == 2 else "stop",
                    )
                ]
            )
        ).encode()
        return nullcontext(response)

    monkeypatch.setattr("cognition.openai_compatible.build_opener", lambda _: Mock(open=send))
    for menu in ("MOVE east", "MOVE west"):
        local = private_state(s)
        with pytest.raises(Pending):
            decide(host, local, who, menu)
        merge_role(s, local, who)
        write_private(host.file, s)
        s = read_private(host.file)
        assert "audit" not in s
    assert decide(host, s, who) == ("WAIT", "")
    assert s["audit"][who]["local"] == 1 and s["audit"][who]["fallback"]
    assert sent == [
        ("vendor/one", ["MOVE east"]),
        ("vendor/two", ["MOVE west"]),
        ("gemma3:4b", ["WAIT"]),
    ]
    health = public(s)["model_health"][who]
    assert health[A]["reasons"] == {"Access restricted": 1}
    assert health[B]["reasons"] == {"Output limit reached": 1}
    assert "secret-test" not in json.dumps(s) and "private failure" not in json.dumps(s)
    clock[0] += 301
    assert decide(host, s, who) == ("WAIT", "")
    assert sent[-1][0] == "vendor/one" and not s["audit"][who]["fallback"]
    assert health[A]["attempts"] == 2 and health[A]["failures"] == 1


def test_high_failure_rate_cools_only_this_seat_unless_route_restricted(play, monkeypatch):
    host, s = play
    monkeypatch.setattr("kernel.lantern.routing.time.time", lambda: 1000.0)
    for error in (ValueError(), None, None, ValueError()):
        record(s, "Nera", A, "one", error)
    assert s["model_health"]["Nera"][A]["retry_at"] == 1120
    stub = Mock(return_value=("WAIT", ""))
    monkeypatch.setattr("kernel.lantern.director.propose", stub)
    decide(host, s)
    decide(host, s, "Lark")
    assert [c.args[0].model_version for c in stub.call_args_list] == ["vendor/two", "vendor/one"]
    record(
        s, "Nera", A, "one", ProviderRequestError("provider_unavailable", "test", http_status=429)
    )
    decide(host, s, "Lark")
    assert stub.call_args.args[0].model_version == "vendor/two"


def test_missing_routes_and_saturation_do_not_create_actions(play, monkeypatch):
    host, s = play
    stub = Mock(side_effect=ProviderRequestError("provider_busy", "busy"))
    monkeypatch.setattr("kernel.lantern.director.propose", stub)
    with pytest.raises(Pending):
        decide(host, s)
    assert "model_health" not in s
    monkeypatch.delenv("OPENROUTER_API_KEY")
    monkeypatch.delenv("TTDM_OLLAMA_FALLBACK_MODEL")
    for _ in range(3):
        with pytest.raises(Pending):
            decide(host, s)
    assert all(v["attempts"] == 1 for v in s["model_health"]["Nera"].values())
    assert stub.call_count == 1 and "audit" not in s


@pytest.mark.parametrize(
    ("primary", "secondary"),
    [
        (A, A),
        ("peer", B),
        ("rules", B),
        (LOCAL, B),
        (A, "rules"),
        (A, LOCAL),
        (A, "openrouter:../../unsafe"),
        (A, "peer"),
    ],
)
def test_reject_invalid_chain(play, primary, secondary):
    host, s = play
    s["models"]["Nera"] = primary
    with pytest.raises(HostError):
        host.routes(Control(action="new", models=s["models"], secondary={"Nera": secondary}))


@pytest.mark.parametrize("phase, session", [("Ready", ""), ("Explore", "live")])
def test_paused_changes_preserve_peers_session_and_history(play, monkeypatch, phase, session):
    host, s = play
    s.update(phase=phase, session=session)
    s["errors"] = dict(
        Lark="Changing model on the next fresh observation.", Nera="Seat unavailable"
    )
    s["models"].update(Nera="peer", Torren="rules")
    s["history"].append("meeting")
    write_private(host.file, s)
    edit = Control(
        action="routes",
        table=s["id"],
        session=session,
        models={**s["models"], "DM": LOCAL},
        secondary={"Lark": B},
    )
    result = host.handle(Mock(), edit, "")
    assert result["errors"] == {"Nera": "Seat unavailable"}
    assert result["secondary"] == {"Lark": B} and not result["running"]
    assert read_private(host.file)["history"] == s["history"]
    stub = Mock(return_value=("WAIT", ""))
    monkeypatch.setattr("kernel.lantern.director.propose", stub)
    restored = read_private(host.file)
    decide(host, restored, "DM")
    assert stub.call_args.args[0].runtime_kind == "LOCAL_LLM"
    with pytest.raises(Pending):
        decide(host, restored, "Nera")
    decide(host, restored, "Torren")
    assert stub.call_count == 1
    edit.models["Nera"] = A
    with pytest.raises(HostError):
        host.handle(Mock(), edit, "")
    edit.models["Nera"] = "peer"
    host.worker = Mock()
    with pytest.raises(HostError):
        host.handle(Mock(), edit, "")
    assert read_private(host.file)["models"]["Nera"] == "peer"


def test_no_selected_secondary_goes_to_local_without_borrowing_another_seat(play, monkeypatch):
    host, s = play
    s["secondary"] = {}
    s["models"]["Torren"] = "openrouter:z-ai/glm-5.3-flash"
    stub = Mock(side_effect=[TimeoutError(), ("WAIT", "")])
    monkeypatch.setattr("kernel.lantern.director.propose", stub)
    with pytest.raises(Pending):
        decide(host, s)
    decide(host, s)
    assert stub.call_args.args[0].runtime_kind == "LOCAL_LLM"
