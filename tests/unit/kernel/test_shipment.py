"""Contract and navigation regression tests for The Missing Shipment."""

import json
import threading
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest

from domains.tabletop.receipts import present_command_result
from domains.tabletop.shipment import ACT, OPEN, act, current, menu, post
from kernel.contracts import BranchKind, CommandProposal
from kernel.lantern import company
from kernel.lantern.company import measure, private_state, reaffirm
from kernel.lantern.game import CAST
from kernel.lantern.replay import SPEECH, Ledger
from kernel.lantern.shipment import CULVERT, key, plan
from kernel.lantern.transport import ObservationPending, Pending, Table
from kernel.state import BranchState

pytestmark = pytest.mark.unit


@pytest.fixture
def harbor():
    a, b, mira, rusk, culvert, other, run = (uuid4() for _ in range(7))
    state = BranchState(uuid4(), uuid4(), BranchKind.CANONICAL)
    entities = state.projections["tabletop.entities"] = {}
    positions = state.projections["tabletop.spatial.positions"] = {}
    for person, x in [(a, 8), (b, 8), (mira, 0), (rusk, 5), (culvert, 8), (other, 8)]:
        entities[str(person)] = {"name": str(person)[:5], "hp": 10, "gold": 1}
        positions[str(person)] = {"zone_id": "world", "x": x, "y": 0, "z": 0}
    proposal = CommandProposal(
        command_type=OPEN,
        world_id=state.world_id,
        branch_id=state.branch_id,
        run_id=run,
        actor_id=uuid4(),
        idempotency_key="offer",
        parameters=dict(mira=mira, rusk=rusk, culvert=culvert, company=[a, b]),
    )
    result = post(proposal, state)
    for d in result.deltas:
        state.apply(d)
    assert entities[str(mira)]["gold"] == 0
    with pytest.raises(ValueError):
        post(proposal, state)

    def take(person, step):
        proposal_for_actor = proposal.model_copy(
            update=dict(command_type=ACT, embodied_entity_id=person, parameters=dict(step=step))
        )
        receipt = act(proposal_for_actor, state)
        assert not present_command_result(receipt, include_private=False)["deltas"]
        for d in receipt.deltas:
            state.apply(d)
        return current(state, run)

    return state, a, b, other, run, positions, take


def test_repair_and_load_are_joint_and_payment_is_local_once(harbor):
    state, a, b, other, run, positions, take = harbor
    assert menu(state, run, other) == ({}, ())
    assert menu(state, uuid4(), a) == ({}, ())
    with pytest.raises(ValueError):
        take(other, "inspect")
    take(a, "inspect")
    assert "discovery" not in menu(state, run, b)[0]
    take(a, "divert")
    take(a, "brace")
    with pytest.raises(ValueError):
        take(a, "repair")
    take(b, "inspect")
    positions[str(a)]["z"] = 1
    with pytest.raises(ValueError):
        take(b, "repair")
    positions[str(a)]["z"] = 0
    assert take(b, "repair").repaired
    job = take(a, "cart")
    assert job.remaining == 0 and job.loads == {a: 3}
    with pytest.raises(ValueError):
        take(b, "carry")
    with pytest.raises(ValueError):
        take(a, "deliver")
    positions[str(a)]["x"] = 0
    paid = take(a, "deliver")
    assert paid.lit and paid.paid_to == a and paid.delivered == 3
    assert set(paid.provisions_for) == set(paid.supper_for) == {a, b}
    with pytest.raises(ValueError):
        take(a, "deliver")
    assert state.projections["tabletop.entities"][str(a)]["gold"] == 2


def test_partial_recovery_requires_delivery_and_never_strands_a_carrier(harbor):
    _, a, b, _, _, positions, take = harbor
    take(a, "inspect")
    take(a, "guard")
    take(a, "carry")
    take(b, "inspect")
    take(b, "carry")
    positions[str(a)]["x"] = 0
    assert not take(a, "deliver").paid
    with pytest.raises(ValueError):
        take(a, "settle")
    positions[str(b)]["x"] = 0
    assert not take(b, "deliver").paid
    result = take(a, "settle")
    assert result.lit and result.delivered == 2 and result.remaining == 1
    assert not result.provisions_for and len(result.supper_for) == 2


def test_shipping_knowledge_is_individual_and_requires_contact(harbor):
    state, a, b, _, run, positions, take = harbor
    with pytest.raises(ValueError):
        take(a, "ask")
    positions[str(a)]["x"] = 5
    take(a, "ask")
    assert "witness" in menu(state, run, a)[0] and "witness" not in menu(state, run, b)[0]
    with pytest.raises(ValueError):
        take(a, "inspect")


def test_unseen_inn_uses_visible_causeway_and_stale_keys_cannot_reroute():
    step = "Try to take one step west"
    route = dict(
        key="c", name="East Causeway", steps=[step], here=False, continuing=False, x=5, y=-1
    )
    view = dict(
        turn="a",
        actions=[step, "Accept quest Anything"],
        speech_actions=[],
        scene=dict(
            identity=dict(name="Nera"),
            shipment=dict(carrying=1),
            destinations=[route],
            surroundings=[dict(reference="self", position=dict(x=8, y=-2, area="east"))],
        ),
    )
    ctx, options, fallback = plan(view, {}, "Nera", False)
    assert ctx["suggested_route"] == fallback[0] == "GO c"
    assert len(ctx["places"]) == 1 and "Accept quest Anything" not in options
    new = deepcopy(view)
    new["turn"] = "b"
    new["scene"]["destinations"][0]["key"] = "f"
    assert reaffirm(view, new, "GO c") == "GO f"
    new["scene"]["travel_interrupted"] = True
    assert reaffirm(view, new, "GO c") is None
    new["scene"]["travel_interrupted"] = False
    new["scene"]["shipment"]["carrying"] = 0
    assert reaffirm(view, new, "GO c") is None


def discussion_view():
    return dict(
        turn="one",
        actions=[key("ask")],
        speech_actions=["Say greet in a normal voice", "Say ask in a normal voice"],
        scene=dict(
            identity=dict(name="Lark"),
            shipment=dict(notice="Missing oil", volunteered=True),
            heard_speech=[dict(speaker="Torren", text="Lark, can you help?")],
            surroundings=[
                dict(reference="self", position=dict(x=5, y=-1, area="road")),
                dict(reference="friend", name="Torren", position=dict(x=6, y=-1, area="road")),
            ],
        ),
    )


def test_speech_rebinds_only_to_the_same_conversation():
    view = discussion_view()
    fresh = deepcopy(view)
    fresh["turn"] = "two"
    fresh["actions"].append("Try to take one step south")
    assert reaffirm(view, fresh, "say") == "say"
    assert reaffirm(view, {**fresh, "actions": []}, "say") is None
    unknown = deepcopy(fresh)
    unknown["scene"]["surroundings"].append(dict(reference="stranger"))
    assert reaffirm(view, unknown, "say") is None
    for change in (
        dict(identity=dict(name="Nera")),
        dict(travel_interrupted=True),
        dict(shipment={}),
        dict(heard_speech=[]),
        dict(surroundings=view["scene"]["surroundings"][:1]),
    ):
        assert reaffirm(view, {**fresh, "scene": {**fresh["scene"], **change}}, "say") is None
    assert reaffirm(view, {**fresh, "speech_actions": []}, "say") is None


@pytest.mark.parametrize("new_words", [False, True])
def test_waiting_for_projection_rechecks_speech_without_replaying_a_changed_exchange(new_words):
    api = Table("local")
    before = discussion_view()
    fresh = deepcopy(before)
    fresh["turn"] = "two"
    if new_words:
        fresh["scene"]["heard_speech"].append(dict(speaker="Torren", text="Never mind."))
    state = dict(oil={}, owner="admin", actor="host", seats={"Lark": {"key": "opaque"}})
    submitted = []

    def call(method, path, body=None, *, bearer=""):
        if path == "/auth/session":
            return dict(
                user=dict(
                    is_admin=True, password_change_required=False, user_id="admin", actor_id="host"
                )
            )
        operation = json.loads(body["params"]["message"]["parts"][0]["text"])
        if operation["op"] == "act":
            submitted.append(operation)
            if len(submitted) == 1:
                return dict(error=dict(code=-32002))
            reply = dict(accepted=True, turn=operation["turn"], action=operation["action"])
        else:
            reply = fresh
        return dict(result=dict(message=dict(parts=[dict(text=json.dumps(reply))])))

    api.call = call
    assert (
        company.dispatch(
            state, api, "Lark", before, "say", "Torren, I'll help.", True, threading.Event()
        )
        is not new_words
    )
    assert [r["turn"] for r in submitted] == (["one"] if new_words else ["one", "two"])
    assert state["oil"]["projection_rechecks"] == 1
    assert state["oil"]["speech_stale" if new_words else "speech_rebound"] == 1


@pytest.mark.parametrize("error", [Pending(), OSError(), ObservationPending()])
def test_only_explicit_observation_lag_allows_a_single_recheck(error, monkeypatch):
    monkeypatch.setattr(company, "renew", Mock())
    api = Mock()
    api.peer.side_effect = error
    state = dict(oil={}, seats={"Lark": {"key": "opaque"}})
    with pytest.raises(type(error)):
        company.dispatch(
            state, api, "Lark", discussion_view(), "say", "I'll help.", False, threading.Event()
        )
    assert api.peer.call_count == (2 if isinstance(error, ObservationPending) else 1)


def test_discussion_is_bounded_and_requires_someone_to_talk_to():
    view = discussion_view()
    seat = {}
    ctx, options, _ = plan(view, seat, "Lark", False)
    assert ctx["discussion"] == "plans" and ctx["companions_nearby"] == ["Torren"]
    assert "say" in options and "WAIT" in options and key("ask") in options
    seat["exchanges"] = ["plans"]
    ctx = plan(view, seat, "Lark", False)[0]
    assert ctx["discussion"] == "reply-plans" and "Lark" in ctx["question_for_you"]
    seat["exchanges"].append("reply-plans")
    assert "discussion" not in plan(view, seat, "Lark", False)[0]
    assert "discussion" not in plan(view, {"act_next": True}, "Lark", False)[0]
    view["scene"]["surroundings"][1]["position"]["x"] = 20
    assert "discussion" not in plan(view, {}, "Lark", False)[0]


def test_only_a_listener_can_recall_the_lead_and_it_never_counts_as_an_interview(tmp_path):
    ledger = Ledger(tmp_path / "host.json", "c" * 32)
    lead = "I saw a cart heading to East Culvert."
    with ledger.connect(create=True) as db:
        for i, words in enumerate([lead, "East Culvert?", *["Hello"] * 20], 1):
            frame = dict(n=i, id=100 + i, name="Torren", text=words, kind=SPEECH)
            db.execute("INSERT INTO history VALUES (?,?,?)", (i, 100 + i, json.dumps(frame)))
            db.executemany("INSERT INTO heard VALUES (?,?)", [(n, i) for n in ("Lark", "Torren")])
    assert not ledger.heard_lead("Torren", 100, CULVERT)
    assert not ledger.heard_lead("Vesper", 100, CULVERT)
    assert not ledger.heard_lead("Lark", 102, CULVERT)
    view = discussion_view()
    assert plan(view, {}, "Lark", False)[0]["destination"] == "East Causeway"
    view["overheard_lead"] = ledger.heard_lead("Lark", 100, CULVERT)
    ctx, opts, _ = plan(view, {}, "Lark", False)
    assert ctx["overheard_lead"] == lead and ctx["destination"] == CULVERT
    assert "witness" not in ctx["job"] and "discovery" not in ctx["job"]
    assert key("ask") in opts and key("deliver") not in opts


def test_worker_state_has_no_seat_keys_and_metrics_are_bounded():
    s = dict(seats={"Nera": {"key": "hidden"}}, feed=["unheard"], audit={"Nera": {"count": 1}})
    local = private_state(s)
    assert "seats" not in local and "feed" not in local
    local["audit"]["Nera"]["count"] = 3
    assert s["audit"]["Nera"]["count"] == 1
    for _ in range(200):
        measure(s, "observe", 0.2)
    row = s["timing"]["observe"]
    assert row["count"] == 200 and len(row["recent_ms"]) == 128 and row["total_ms"] == 40000


def test_two_seats_can_decide_at_once_and_pause_discards_both(monkeypatch):
    stop = threading.Event()
    barrier = threading.Barrier(2, timeout=5)
    arrived = []

    def deliberate(local, name, ctx, options, default, models):
        arrived.append(name)
        barrier.wait()
        stop.set()
        return "say", "Let us try the road."

    for fn in ("refresh", "check_host", "validate"):
        monkeypatch.setattr(company, fn, Mock())
    monkeypatch.setattr(company, "choose", deliberate)
    monkeypatch.setattr(company, "direction", lambda *args: False)
    monkeypatch.setattr(company, "plan", lambda *_: ({"here": []}, ["say", "WAIT"], ("WAIT", "")))
    monkeypatch.setattr(company, "observe", lambda *_: {"scene": {}, "actions": []})
    commit = Mock()
    monkeypatch.setattr(company, "execute", commit)
    state = dict(oil={}, turn=0, seats={n: {} for n in CAST}, models=dict.fromkeys(CAST, "hosted"))
    scene = SimpleNamespace(shipment=SimpleNamespace(delivered=0, paid=False), witnesses={})
    company.play(state, Mock(), lambda: scene, Mock(), Mock(), stop, Mock())
    assert len(set(arrived)) == 2 and state["oil"]["parallel"] == 2
    commit.assert_not_called()


def test_same_head_skips_duplicate_observe_but_still_submits_through_peer(monkeypatch):
    stop = threading.Event()
    api = Mock()
    calls = []

    def peer(key, op):
        calls.append(op)
        if op["op"] == "observe":
            view = discussion_view()
            view["scene"]["identity"]["name"] = key
            return view
        stop.set()
        return dict(accepted=True, turn=op["turn"], action=op["action"])

    api.peer.side_effect = peer
    for fn in ("refresh", "check_host", "validate"):
        monkeypatch.setattr(company, fn, Mock())
    monkeypatch.setattr(company, "direction", lambda *args: False)
    state = dict(
        oil={}, turn=0, seats={n: {"key": n} for n in CAST}, models=dict.fromkeys(CAST, "rules")
    )
    scene = SimpleNamespace(
        high=10, shipment=SimpleNamespace(delivered=0, paid=False), witnesses={}
    )
    company.play(state, api, lambda: scene, Mock(), Mock(), stop, Mock())
    assert calls[-1] == dict(op="act", turn="one", action=key("ask"))
    assert state["oil"]["saved_observations"] == 1
    assert state["timing"]["observe"]["count"] == state["turn"]


def test_payment_and_thanks_must_precede_natural_close():
    scene = SimpleNamespace(
        shipment=SimpleNamespace(delivered=1, paid=True), shipment_steps={"welcome": 1, "thanks": 2}
    )
    state = {"oil": {}}
    stop = threading.Event()

    def tick(t):
        company.direction(state, scene, t, Mock(), Mock(), stop, Mock(), Mock(), True)

    tick(10)
    tick(609)
    assert not stop.is_set()
    tick(610)
    assert stop.is_set() and state["oil"]["finished"]


def test_opening_uses_only_the_original_company_and_installed_sites(harbor):
    state, a, b, _, run, positions, _ = harbor
    old = current(state, run)
    campaign = uuid4()
    state.projections["tabletop.campaign.definition"] = {
        "singleton": {
            "campaign_id": str(campaign),
            "placements": [dict(entity_id=str(p), x=i, y=0) for i, p in enumerate((a, b))],
        }
    }
    state.projections["tabletop.spatial.zones"] = {"world": {}}
    state.projections["tabletop.entities"][str(old.mira)]["gold"] = 1
    offer = CommandProposal(
        command_type=OPEN,
        world_id=state.world_id,
        branch_id=state.branch_id,
        run_id=uuid4(),
        actor_id=uuid4(),
        idempotency_key="second",
        input_origin="OPERATOR",
        parameters=dict(
            mira=old.mira,
            rusk=old.rusk,
            culvert=old.culvert,
            company=[a, b],
            opening_campaign=campaign,
        ),
    )
    with pytest.raises(ValueError):
        post(offer.model_copy(update={"input_origin": "HUMAN_INPUT"}), state)
    with pytest.raises(ValueError):
        post(offer.model_copy(update={"parameters": {**offer.parameters, "company": [a]}}), state)
    for delta in post(offer, state).deltas:
        state.apply(delta)
    assert [positions[str(p)]["x"] for p in (a, b)] == [0, 1]
    assert current(state, run) == old
