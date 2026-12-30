"""Overheard words depend on the listener's room at the instant of speech."""

from copy import deepcopy
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from domains.tabletop.dialogue import command_definitions
from domains.tabletop.receipts import present_command_result
from domains.tabletop.spatial.acoustics import VOICES
from domains.tabletop.spatial.perception import GridSpatialPerceptionResolver
from kernel.command_bus import resolve_command
from kernel.contracts import CommandProposal
from kernel.event_factory import EventFactory
from kernel.lantern.hearing import reach
from kernel.replay import ReplayEngine, ReplayRecord
from tests.unit.kernel.test_lantern_speech_continuity import street
from tests.unit.tabletop.test_spatial_epistemics import _speak, _world

pytestmark = pytest.mark.unit
START = datetime(2026, 12, 30, tzinfo=UTC)


def room():
    f = _world()
    p = f["state"].projections
    p["tabletop.spatial.zones"]["common"]["live_voices"] = True
    p["tabletop.entities"][str(f["listener"])]["x"] = 3
    f["other"] = uuid4()
    p["tabletop.entities"][str(f["other"])] = dict(name="Other", zone_id="common", x=3, y=2)
    return f


def speak(f, who, seconds, volume="NORMAL"):
    state = f["state"]
    cmd = CommandProposal(
        world_id=f["world"],
        branch_id=state.branch_id,
        run_id=f["run"],
        actor_id=f["source_actor"],
        embodied_entity_id=f[who],
        idempotency_key=str(uuid4()),
        command_type="tabletop.dialogue.speak",
        parameters=dict(text="An ordinary remark.", volume=volume),
    )
    definition = next(d for d in command_definitions() if d.command_type == cmd.command_type)
    before = state.working_copy()
    result = resolve_command(
        definition, cmd, state, run_seed=None, accepted_at=START + timedelta(seconds=seconds)
    )
    for delta in result.deltas:
        state.apply(delta)
    record = ReplayRecord(proposal=cmd, result=result, expected_state_hash=state.state_hash)
    event = EventFactory(GridSpatialPerceptionResolver()).materialize(
        proposal=cmd,
        result=result,
        before=before,
        after=state,
        emission_builder=definition.emission_builder,
    )
    return record, {g.observer_entity_id: g for g in event.perceptions}


@pytest.mark.parametrize(
    "volume,seconds,expected",
    [
        ("NORMAL", 0.1, "PARTIAL"),
        ("LOUD", 0.1, "DIRECT"),
        ("NORMAL", 1.2, "DIRECT"),
    ],
)
def test_overlap_and_expiry_are_frozen_without_leaking_a_transcript(volume, seconds, expected):
    f = room()
    state = f["state"]
    initial = state.working_copy()
    first, earlier = speak(f, "other", 0)
    record, later = speak(f, "speaker", seconds, volume)
    listener = f["listener"]
    assert earlier[listener].outcome == "DIRECT"
    grant = later[listener]
    assert grant.outcome == expected
    assert ("sound.overlap" in grant.reason_codes) is (seconds < 1.2)
    assert "An ordinary" not in str(state.projections[VOICES])
    assert not present_command_result(record.result, include_private=False)["deltas"]
    assert ReplayEngine.replay(initial, (first, record)).state_hash == state.state_hash
    state.projections["tabletop.entities"][str(listener)]["x"] = 1
    if expected == "PARTIAL":
        assert grant.allowed_payload_fields == ()
        assert grant.payload_overrides == {"summary": "Indistinct voices nearby."}
    else:
        assert "text" in grant.allowed_payload_fields


@pytest.mark.parametrize("case", ["closed", "run", "branch", "quiet", "far", "same_speaker"])
def test_no_masking_from_unrelated_or_inaudible_sound(case):
    f = room()
    state = f["state"]
    p = state.projections
    if case == "quiet":
        p["tabletop.spatial.zones"]["common"]["live_voices"] = False
    if case == "far":
        p["tabletop.entities"][str(f["other"])]["x"] = 90
    if case == "closed":
        p["tabletop.spatial.zones"]["back"]["live_voices"] = True
        p["tabletop.entities"][str(f["other"])]["zone_id"] = "back"
    speak(f, "speaker" if case == "same_speaker" else "other", 0)
    if case == "run":
        f["run"] = uuid4()
    if case == "branch":
        f["state"] = state.clone_for_trial(uuid4())
    _, grants = speak(f, "speaker", 0.1)
    assert grants[f["listener"]].outcome == "DIRECT"
    assert "sound.overlap" not in grants[f["listener"]].reason_codes


def test_real_bus_duplicate_and_no_retroactive_hearing():
    f = room()
    _speak(f, "first")
    before = deepcopy(f["state"].projections[VOICES])
    f["state"].projections["tabletop.entities"][str(f["listener"])]["x"] = 100
    assert _speak(f, "first").perceptions and before == f["state"].projections[VOICES]
    assert not any(g.observer_entity_id == f["listener"] for g in _speak(f, "second").perceptions)


def test_stationary_room_noise_and_moving_listener_hints():
    f = room()
    f["state"].projections["tabletop.spatial.zones"]["common"]["ambient_noise"] = 0.5
    assert speak(f, "speaker", 0)[1][f["listener"]].outcome == "PARTIAL"
    hints = GridSpatialPerceptionResolver().sound_conditions(
        f["state"], f["listener"], f["run"], START.timestamp() + 0.1
    )
    assert hints == {"ambient_noise": 0.5, "overlapping_voices": True}
    view = street(0, "shadow")
    pos = view["scene"]["surroundings"][0]["position"]
    view["scene"]["surroundings"][1]["position"] = dict(pos, x=pos["x"] + 2)
    assert reach(view)["Torren"] == "normal"
    assert reach(dict(view, **hints))["Torren"] == "loud"
    assert speak(f, "speaker", 2, "LOUD")[1][f["listener"]].outcome == "DIRECT"
