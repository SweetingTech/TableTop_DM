"""Regression coverage for event-time perception, incomplete rulings and time bounds."""

from copy import deepcopy
from uuid import uuid4

import pytest
from pydantic import ValidationError

from domains.tabletop import activities
from domains.tabletop.checks import Record
from domains.tabletop.spatial.perception import GridSpatialPerceptionResolver
from domains.tabletop.world_time import ConfigureRequest
from kernel.contracts import CommandProposal
from kernel.perception_contracts import EventEmission, SensoryModality
from tests.unit.tabletop.test_spatial_epistemics import _world

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("outcome", ["SUGGEST", "CLARIFY"])
def test_incomplete_ruling_is_invalid_before_personal_projection(outcome):
    with pytest.raises(ValidationError, match=outcome + " requires"):
        Record(
            run_id=uuid4(),
            attempt_id=uuid4(),
            participant_id=uuid4(),
            origin=("world", 0, 0, 0),
            goal="Get inside",
            method="Knock",
            ask_dm=True,
            outcome=outcome,
        )


def test_clock_must_allow_first_tick_in_utc():
    for wall_time in ("9999-12-31T23:59:59Z", "9999-12-31T23:00:00-02:00"):
        with pytest.raises(ValidationError, match="UTC clock tick"):
            ConfigureRequest(expected_epoch=0, executor_actor_id=uuid4(), wall_time=wall_time)
    ConfigureRequest(
        expected_epoch=0, executor_actor_id=uuid4(), wall_time="9999-12-31T23:59:59+01:00"
    )


def test_first_second_arrival_does_not_enumerate_remaining_ticks(monkeypatch):
    def steps(start, end):
        yield start
        pytest.fail("advanced or materialized the schedule beyond arrival")

    monkeypatch.setattr(activities, "range", steps, raising=False)
    checks = iter([False, True])
    state = _world()["state"]
    state.projections["tabletop.clock"] = {"singleton": {"seconds": 0, "run_id": str(uuid4())}}
    result = activities.advance_activities(state, 60, stop_when=lambda _: next(checks))
    assert result[0] == 1


@pytest.mark.parametrize("change", ["awake", "removed", "unplaced", "deafened"])
def test_waking_listener_requires_post_event_body_position_and_senses(change):
    f = _world()
    who = str(f["listener"])
    before = f["state"]
    before.projections["tabletop.entities"][who]["asleep"] = True
    after = deepcopy(before)
    bodies = after.projections["tabletop.entities"]
    bodies[who]["asleep"] = False
    if change == "removed":
        del bodies[who]
    elif change == "unplaced":
        for key in ("x", "y", "zone_id"):
            del bodies[who][key]
    elif change == "deafened":
        after.projections["tabletop.sensory_profiles"][who]["deafened"] = True
    resolution = GridSpatialPerceptionResolver().resolve(
        event_id=uuid4(),
        proposal=CommandProposal(
            command_type="tabletop.dialogue.speak",
            world_id=f["world"],
            branch_id=f["branch"],
            run_id=f["run"],
            actor_id=f["source_actor"],
            embodied_entity_id=f["speaker"],
            parameters={"text": "Wake up"},
            idempotency_key="wake",
        ),
        emission=EventEmission(
            anchor={"entity_id": f["speaker"], "phase": "BEFORE"},
            modalities=(SensoryModality.SOUND,),
        ),
        before=before,
        after=after,
    )
    heard = {grant.observer_entity_id for grant in resolution.perceptions}
    assert (f["listener"] in heard) == (change == "awake")


@pytest.mark.parametrize("x,y", [(2, 1), (1, 2)])
def test_either_opaque_cell_at_a_diagonal_corner_blocks_sight_in_both_directions(x, y):
    f = _world()
    state = f["state"]
    a, b = f["speaker"], f["listener"]
    state.projections["tabletop.entities"][str(b)]["y"] = 2
    resolver = GridSpatialPerceptionResolver()
    assert b in resolver.visible_entities(state, a)
    state.projections["tabletop.spatial.occluders"] = {
        "corner": {"x": x, "y": y, "zone_id": "common"}
    }
    assert b not in resolver.visible_entities(state, a)
    assert a not in resolver.visible_entities(state, b)
