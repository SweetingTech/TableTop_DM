"""Contract and navigation regression tests for The Missing Shipment."""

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
from kernel.lantern.shipment import plan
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
