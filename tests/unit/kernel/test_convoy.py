from uuid import uuid4

import pytest

from domains.tabletop.convoy import ACT, GUIDE, OPEN, act, current, guide, menu, open_contract
from domains.tabletop.receipts import present_command_result
from kernel.contracts import BranchKind, CommandProposal
from kernel.state import BranchState

pytestmark = pytest.mark.unit


@pytest.fixture
def road():
    a, b, t, c, inn, gate, pier, run = [uuid4() for _ in range(8)]
    state = BranchState(uuid4(), uuid4(), BranchKind.CANONICAL)
    bodies = state.projections["tabletop.entities"] = {}
    points = state.projections["tabletop.spatial.positions"] = {}
    for person, x in ((a, 0), (b, 0), (t, 0), (c, 2), (inn, 0), (gate, 2), (pier, 4)):
        kind = "LANDMARK" if person in (inn, gate, pier) else "NPC"
        bodies[str(person)] = dict(name=str(person)[:6], hp=10, entity_type=kind)
        points[str(person)] = dict(zone_id="world", x=x, y=0, z=0)
    p = CommandProposal(
        command_type=OPEN,
        world_id=state.world_id,
        branch_id=state.branch_id,
        run_id=run,
        actor_id=uuid4(),
        idempotency_key="offer",
        parameters=dict(
            start=inn, checkpoint=gate, destination=pier, company=[a, b], traveller=t, challenger=c
        ),
    )
    for d in open_contract(p, state).deltas:
        state.apply(d)
    with pytest.raises(ValueError):
        open_contract(p, state)

    def take(person, step="walk", seed=5, revision=None):
        walking = step == "walk"
        if revision is None:
            revision = current(state, run).revision
        op = p.model_copy(
            update=dict(
                command_type=GUIDE if walking else ACT,
                seed=seed,
                embodied_entity_id=person,
                parameters=dict(revision=revision) if walking else dict(step=step),
            )
        )
        receipt = (guide if walking else act)(op, state)
        assert not present_command_result(receipt, include_private=False)["deltas"]
        for d in receipt.deltas:
            state.apply(d)
        return receipt.result["summary"]

    return a, b, t, state, run, points, take


def test_only_present_helpers_change_a_roll_and_departure_is_voluntary(road):
    a, b, t, state, run, points, take = road
    with pytest.raises(ValueError):
        take(t)
    take(a, "join")
    take(b, "join")
    take(a, "guard")
    take(b, "scout")
    assert "scouted" not in menu(state, run, a)[0]
    assert "scouted" in menu(state, run, b)[0]
    take(t)
    with pytest.raises(ValueError):
        take(t, revision=4)
    take(t)
    take(a, "assist")
    summary = take(b, "negotiate")
    assert "[20, 9]" in summary and "vs 8" in summary
    assert current(state, run).stage == "crossing"
    assert menu(state, run, b)[0]["mustering"]
    assert "scouted" not in menu(state, run, b)[0]
    with pytest.raises(ValueError):
        take(t)
    take(b, "rally")
    take(t)
    info, choices = menu(state, run, a)
    assert not info["mustering"]
    assert all(choice.parameters.get("step") != "rally" for choice in choices)
    with pytest.raises(ValueError):
        take(t)
    points[str(a)]["x"] = 3
    take(t)
    assert current(state, run).stage == "safe" and points[str(t)]["x"] == 4
    assert not menu(state, run, b)[1]


@pytest.mark.parametrize(("vote", "stage"), [("withdraw", "returning"), ("yield", "surrendered")])
def test_retreat_and_surrender_require_a_majority(road, vote, stage):
    a, b, t, state, run, _, take = road
    take(a, "join")
    take(b, "join")
    take(t)
    take(t)
    take(a, vote)
    with pytest.raises(ValueError):
        take(a, vote)
    assert current(state, run).stage == "standoff"
    take(b, vote)
    assert current(state, run).stage == stage
    if vote == "withdraw":
        take(t)
        take(t)
        assert current(state, run).stage == "withdrawn"


def test_personal_deeds_distance_holds_and_real_failure(road):
    a, b, t, state, run, points, take = road
    take(a, "join")
    take(b, "join")
    take(a, "hold")
    with pytest.raises(ValueError):
        take(t)
    state.projections["tabletop.clock"] = {"singleton": {"seconds": 12}}
    take(t)
    take(t)
    take(b, "assist")
    points[str(b)]["x"] = 25
    assert "stage" not in menu(state, run, b)[0]
    assert menu(state, run, uuid4()) == ({}, ())
    for method in ("negotiate", "divert", "slip"):
        result = take(a, method, seed=2)
        assert "[2]" in result and "vs 12" in result
    assert current(state, run).stage == "lost"
    assert not menu(state, run, a)[1]
