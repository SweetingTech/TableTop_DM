"""A failure before a choice cannot answer a question on anyone's behalf."""

import json
import os
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest

from cognition.openai_compatible import OpenAICompatibleChat, ProviderRequestError
from cognition.outing import Site, Traveller
from kernel.lantern import company, director
from kernel.lantern.game import CAST, FOE, fresh
from kernel.lantern.records import Scene
from kernel.lantern.scenes import Interactions
from kernel.lantern.transport import Pending

pytestmark = pytest.mark.unit
PRIMARY = "openrouter:vendor/first"
SECOND = "openrouter:vendor/second"
ASK = "Nera, can you check the shelter?"
DM_ASK = "Mira, who last saw the wagon?"


def model(ref):
    return OpenAICompatibleChat(
        base_url="http://localhost/v1",
        model_version=ref,
        runtime_kind="LOCAL_LLM" if ref == "env:ollama" else "HOSTED_LLM",
    )


@pytest.fixture
def table(monkeypatch):
    monkeypatch.setattr(company, "check_host", Mock())
    s = fresh("host", "actor", dict.fromkeys([*CAST, "DM"], PRIMARY))
    s.update(
        secondary=dict.fromkeys(s["models"], SECOND),
        oil=dict(paid=False),
        seats={"Nera": {"key": "test", "exchanges": ["plans"]}},
    )
    return s


def player_view(turn=1):
    return dict(
        turn=str(turn),
        actions=["Try to take one step east"],
        speech_actions=["Say greet in a normal voice", "Say ask in a normal voice"],
        scene=dict(
            identity={"name": "Nera"},
            shipment=dict(notice="oil"),
            surroundings=[
                dict(reference="self", position=dict(x=1, y=2, area="road")),
                dict(reference="friend", name="Lark", position=dict(x=2, y=2, area="road")),
            ],
            heard_speech=[dict(speaker="Lark", text=ASK)],
        ),
    )


def player_tick(s, api):
    return company.company_turn(s, "Nera", api, model, Event(), Mock(), Interactions())


def failure_then(finish):
    return Mock(
        side_effect=[
            ProviderRequestError("provider_invalid_response", "truncated", finish="length"),
            TimeoutError(),
            finish,
        ]
    )


@pytest.mark.parametrize("action", ["say", "PASS"])
def test_player_local_gets_same_question_on_fresh_menu(table, monkeypatch, action):
    api = Mock()
    views = [player_view(i) for i in range(3)]
    views[-1]["scene"]["heard_speech"].append(dict(speaker="Lark", text="Mind the glass."))
    api.peer.side_effect = [
        *views,
        dict(accepted=True, turn="2", action=views[-1]["speech_actions"][0]),
    ]
    pick = failure_then((action, "I'll take a look." if action == "say" else ""))
    monkeypatch.setattr("kernel.lantern.director.propose", pick)
    for _ in range(2):
        player_tick(table, api)
        table = json.loads(json.dumps(table))
        assert table["seats"]["Nera"]["exchanges"] == ["plans"]
        assert "last_question" not in table["seats"]["Nera"]
    player_tick(table, api)
    assert [c.args[0].model_version for c in pick.call_args_list] == [PRIMARY, SECOND, "env:ollama"]
    for call in pick.call_args_list:
        assert call.args[2]["question_for_you"] == ASK
        assert call.args[3] == ["say", "PASS"]
    assert pick.call_args.args[2]["heard"][-1]["text"] == "Mind the glass."
    assert table["seats"]["Nera"]["last_question"] == ASK
    assert table["oil"]["speech_provider_failures"] == 2
    assert table["oil"].get("speech_stale", 0) == 0
    assert table["oil"].get("speech_passed", 0) == int(action == "PASS")
    assert api.peer.call_count == 3 + int(action == "say")


def witness_scene():
    players = {n: Traveller(uuid4(), n, Site("port", 0, 0), 9) for n in [*CAST, FOE, "Mira"]}
    players[FOE] = replace(players[FOE], position=Site("port", 30, 0))
    return Scene(
        players,
        [],
        [],
        {"Mira": [DM_ASK], FOE: []},
        0,
        None,
        "LIVE",
        "LIVE",
        False,
        shipment=SimpleNamespace(delivered=0, paid=False, interviewed=()),
        shipment_steps={"welcome": (1, "tabletop.dialogue.speak")},
    )


def tick(s, scene, api, elapsed, worker=True, stop=None):
    return company.direction(
        s, scene, elapsed, model, api, stop or Event(), lambda: scene, Mock(), worker
    )


@pytest.mark.parametrize("threaded", [True, False])
@pytest.mark.parametrize("answer", ["lead", "WAIT"])
def test_dm_uses_both_fallbacks_and_finishes_only_on_receipt_or_decline(
    table, monkeypatch, threaded, answer
):
    scene, api = witness_scene(), Mock()
    choose = failure_then((answer, ""))
    monkeypatch.setattr("kernel.lantern.director.propose", choose)
    with ThreadPoolExecutor(max_workers=1) as pool:
        worker = company.CueWorker(pool) if threaded else True
        for elapsed in (10, 11, 12):
            tick(table, scene, api, elapsed, worker)
            if threaded:
                assert worker.pending is not None
                worker.pending.result(timeout=3)
                tick(table, scene, api, elapsed, worker)
            assert not table["oil"].get("answered")
            if elapsed == 10:
                scene.heard["Mira"].append("The rain is back.")
            if elapsed < 12:
                assert "cue_due" not in table["oil"]
            table = json.loads(json.dumps(table))
    assert [c.args[0].model_version for c in choose.call_args_list] == [
        PRIMARY,
        SECOND,
        "env:ollama",
    ]
    assert choose.call_args.args[2]["heard"][-1] == "The rain is back."
    assert choose.call_args.args[2]["question_for_you"] == DM_ASK
    assert table["oil"]["dm_provider_failures"] == 2
    if answer == "lead":
        api.command.side_effect = [Pending(), None]
        with pytest.raises(Pending):
            tick(table, scene, api, 13)
        assert "answered" not in table["oil"]
        tick(table, scene, api, 14)
        assert api.command.call_args_list[0] == api.command.call_args_list[1]
        assert table["oil"]["answered"]["Mira"] == DM_ASK
    else:
        assert table["oil"]["dm_wait"] == 1
        api.command.assert_not_called()
    tick(table, scene, api, 15)
    assert choose.call_count == 3


def test_secondary_timeout_does_not_let_primary_skip_local(table, monkeypatch):
    now = [3000.0]
    monkeypatch.setattr("kernel.lantern.routing.time.time", lambda: now[0])
    sent = []

    def pick(client, role, ctx, options, seed):
        sent.append(client.model_version)
        if len(sent) == 1:
            raise ProviderRequestError("provider_invalid_response", "truncated", finish="length")
        if len(sent) == 2:
            now[0] += 30
            raise ProviderRequestError("provider_deadline", "too slow")
        return "PASS", ""

    monkeypatch.setattr("kernel.lantern.director.propose", pick)
    api = Mock()
    api.peer.side_effect = [player_view(i) for i in range(3)]
    for _ in range(3):
        player_tick(table, api)
        now[0] += 1
    assert sent == [PRIMARY, SECOND, "env:ollama"]
    assert table["oil"]["speech_passed"] == 1


def test_stale_direct_replies_survive_noise_but_not_departure(table, monkeypatch):
    api = Mock()
    views = [player_view(i) for i in range(4)]
    for view in views[1:]:
        view["scene"]["heard_speech"] = [dict(speaker="Torren", text="Rain.")] * 8
    views[-1]["scene"]["surroundings"][1]["name"] = "Torren"
    api.peer.side_effect = views
    pick = Mock(side_effect=[("say", "One."), ("say", "Two."), ("say", "Three."), ("WAIT", "")])
    monkeypatch.setattr("kernel.lantern.director.propose", pick)
    monkeypatch.setattr(company, "dispatch", Mock(return_value=False))
    for _ in range(4):
        player_tick(table, api)
    assert [c.args[2].get("question_for_you") for c in pick.call_args_list] == [ASK, ASK, ASK, None]
    assert "last_question" not in table["seats"]["Nera"]
    assert not table["seats"]["Nera"]["pending_replies"]


def test_witness_drops_stale_draft_and_reconsiders_same_question(table, monkeypatch):
    scene, api = witness_scene(), Mock()
    choose = Mock(side_effect=[("lead", ""), ("meet", "")])
    monkeypatch.setattr("kernel.lantern.director.propose", choose)
    with ThreadPoolExecutor(max_workers=1) as pool:
        worker = company.CueWorker(pool)
        tick(table, scene, api, 10, worker)
        worker.pending.result(timeout=2)
        scene.heard["Mira"].extend(["Steady."] * 6)
        tick(table, scene, api, 11, worker)
    assert table["oil"]["dm_stale"] == 1
    assert "answered" not in table["oil"] and "cue_due" not in table["oil"]
    tick(table, scene, api, 12)
    assert choose.call_args.args[2]["question_for_you"] == DM_ASK
    tick(table, scene, api, 13)
    assert api.command.call_args.args[2] == "oil-meet"
    assert table["oil"]["answered"]["Mira"] == DM_ASK


def test_asker_leaves_before_delivery_even_though_someone_else_is_nearby(table, monkeypatch):
    scene, api = witness_scene(), Mock()
    scene.lines = [dict(id=50, kind="tabletop.dialogue.speak", name="Nera", text=DM_ASK)]
    scene.witnesses = {50: {"Mira"}}
    choose = Mock(return_value=("lead", ""))
    monkeypatch.setattr("kernel.lantern.director.propose", choose)
    assert tick(table, scene, api, 10)
    scene.players["Nera"] = replace(scene.players["Nera"], position=Site("port", -20, 0))
    for elapsed in [11, 12]:
        tick(table, scene, api, elapsed)
    assert "answered" not in table["oil"]
    assert table["oil"]["dm_stale"] == 1
    assert choose.call_count == 1
    api.command.assert_not_called()


def test_interview_retry_and_restart_after_commit_do_not_repeat_the_line(table, monkeypatch):
    scene, api = witness_scene(), Mock()
    scene.heard["Mira"] = []
    scene.players[FOE] = replace(scene.players[FOE], position=Site("port", 2, 0))
    scene.shipment.interviewed = (scene.players["Nera"].entity,)
    choose = Mock(side_effect=[TimeoutError(), ("wheel", "")])
    monkeypatch.setattr("kernel.lantern.director.propose", choose)
    tick(table, scene, api, 10)
    assert "interview_offered" not in table["oil"]
    assert tick(table, scene, api, 11)
    assert choose.call_args.args[2]["asked_about_the_cart"]
    restored = json.loads(json.dumps(table))
    scene.shipment_steps["wheel"] = (42, "tabletop.dialogue.speak")
    tick(restored, scene, api, 12)
    assert restored["oil"]["interview_offered"]
    assert "cue" not in restored["oil"]
    api.command.assert_not_called()


def test_player_retains_first_question_when_another_speaker_asks(table, monkeypatch):
    api = Mock()
    views = [player_view(i) for i in range(4)]
    for view in views[1:]:
        view["scene"]["surroundings"].append(
            dict(reference="other", name="Torren", position=dict(x=1, y=1, area="road"))
        )
        view["scene"]["heard_speech"].append(dict(speaker="Torren", text=ASK))
    api.peer.side_effect = views
    pick = Mock(side_effect=[TimeoutError(), ("PASS", ""), ("PASS", ""), ("WAIT", "")])
    monkeypatch.setattr("kernel.lantern.director.propose", pick)
    for _ in views:
        player_tick(table, api)
    assert [c.args[2].get("asked_by") for c in pick.call_args_list] == [
        "Lark",
        "Lark",
        "Torren",
        None,
    ]


def test_question_lapses_when_no_listener_remains(table, monkeypatch):
    api = Mock()
    views = [player_view(i) for i in range(3)]
    views[1]["scene"]["surroundings"].pop()
    api.peer.side_effect = views
    pick = Mock(side_effect=[TimeoutError(), ("WAIT", ""), ("WAIT", "")])
    monkeypatch.setattr("kernel.lantern.director.propose", pick)
    for _ in views:
        player_tick(table, api)
    assert not table["seats"]["Nera"]["pending_replies"]
    assert [c.args[2].get("question_for_you") for c in pick.call_args_list] == [ASK, None, None]


def test_witness_preserves_new_question_during_failed_worker_call(table, monkeypatch):
    scene, api = witness_scene(), Mock()
    scene.lines = [dict(id=50, kind="tabletop.dialogue.speak", name="Nera", text=DM_ASK)]
    scene.witnesses = {50: {"Mira"}}
    later = "Mira, where should we meet?"
    choose = Mock(side_effect=[TimeoutError(), ("WAIT", ""), ("meet", "")])
    monkeypatch.setattr("kernel.lantern.director.propose", choose)
    with ThreadPoolExecutor(max_workers=1) as pool:
        worker = company.CueWorker(pool)
        tick(table, scene, api, 10, worker)
        worker.pending.result(timeout=2)
        scene.heard["Mira"].append(later)
        scene.lines = [dict(id=51, kind="tabletop.dialogue.speak", name="Lark", text=later)]
        scene.witnesses = {51: {"Mira"}}
        tick(table, scene, api, 11, worker)
    scene.lines, scene.witnesses = [], {}
    scene.heard["Mira"] = ["Steady."] * 6
    for elapsed in (12, 13, 14):
        tick(table, scene, api, elapsed)
    assert [c.args[2].get("question_for_you") for c in choose.call_args_list] == [
        DM_ASK,
        DM_ASK,
        later,
    ]
    assert table["oil"]["answered"]["Mira"] == later
    assert table["oil"]["declined"]["Mira"] == DM_ASK
    api.command.assert_called_once()


def test_final_outstanding_seat_updates_unconfirmed_speech(table):
    table["phase"] = "Shipment"
    local = company.seat_copy(table, "Nera", False)
    local["oil"]["speech_chosen"] = 1
    company.collect(table, "Nera", company.Result(local, 0))
    assert table["oil"]["speech_unconfirmed"] == 1


@pytest.mark.skipif(not os.getenv("TTDM_TEST_OLLAMA_MODEL"), reason="Opt in to local inference")
@pytest.mark.parametrize("who", ["Nera", "DM"])
def test_real_local_reply_after_two_controlled_hosted_failures(table, monkeypatch, who):
    local = OpenAICompatibleChat(
        base_url="http://127.0.0.1:11434/v1",
        model_version=os.environ["TTDM_TEST_OLLAMA_MODEL"],
        runtime_kind="LOCAL_LLM",
        timeout=30,
        max_tokens=480,
        token_parameter="max_tokens",
    )
    original = director.propose
    attempted = []

    def route(ref):
        attempted.append(ref)
        return local if ref == "env:ollama" else model(ref)

    def check(client, role, ctx, options, seed):
        assert ctx["question_for_you"] == (ASK if who == "Nera" else DM_ASK)
        if client.model_version == PRIMARY:
            raise ProviderRequestError("provider_invalid_response", "truncated", finish="length")
        if client.model_version == SECOND:
            raise TimeoutError()
        assert client is local and "Rain" in str(ctx["heard"])
        return original(client, role, ctx, options, seed)

    api, scene, view = Mock(), witness_scene(), player_view()

    def peer(key, op):
        if op["op"] == "observe":
            return view
        return dict(accepted=True, turn=view["turn"], action=op["action"])

    api.peer.side_effect = peer
    monkeypatch.setattr(director, "propose", check)
    for n in range(3):
        if n == 2:
            view["scene"]["heard_speech"].append(dict(speaker="Lark", text="Rain is coming."))
            scene.heard["Mira"].append("Rain is coming.")
        view["turn"] = str(n + 1)
        if who == "Nera":
            ledger = Mock()
            ledger.memories.return_value = []
            company.company_turn(table, who, api, route, Event(), ledger, Interactions())
        else:
            company.direction(
                table, scene, 10 + n, route, api, Event(), lambda: scene, Mock(), True
            )
    assert attempted == [PRIMARY, SECOND, "env:ollama"]
    assert table["audit"][who]["profile"] == "env:ollama"
    if who == "DM":
        company.direction(table, scene, 13, route, api, Event(), lambda: scene, Mock(), True)
        assert table["oil"].get("answered") or table["oil"].get("declined")
    else:
        assert not table["seats"][who]["pending_replies"]
