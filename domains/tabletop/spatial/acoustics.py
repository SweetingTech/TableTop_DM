"""Time-bounded sounds in rooms that opt into live conversation."""

from __future__ import annotations

import uuid
from datetime import datetime

from kernel.contracts import CommandProposal, CommandResult, StateDelta
from kernel.state import BranchState

from .models import SpatialPosition

VOICES = "tabletop.spatial.voices"


def duration(words: str) -> float:
    """Use the same bounded reading interval for speaking and hearing."""
    return min(4.0, max(1.2, len(words.split()) * 0.22))


def voice_effect(
    command: CommandProposal, state: BranchState, result: CommandResult, accepted_at: datetime
) -> StateDelta | None:
    """One last emission per body. No transcript, listeners or model intent."""
    actor = command.embodied_entity_id
    if not actor:
        return None
    key = str(actor)
    body = state.projections.get("tabletop.entities", {}).get(key, {})
    pos = state.projections.get("tabletop.spatial.positions", {}).get(key, body)
    zone = str(pos.get("zone_id", body.get("zone_id", "world")))
    room = state.projections.get("tabletop.spatial.zones", {}).get(zone, {})
    if not room.get("live_voices") or "x" not in pos or "y" not in pos:
        return None
    start = accepted_at.timestamp()
    seconds = duration(result.result["text"])
    clock = state.projections.get("tabletop.clock", {}).get("singleton", {})
    if clock.get("continuous"):
        # The fragment just delivered occupies this acoustic sample.
        start = float(clock["seconds"])
        seconds = 1.0
    return StateDelta(
        projection=VOICES,
        operation="SET",
        entity_id=actor,
        values=dict(
            branch=str(command.branch_id),
            run=str(command.run_id),
            start=start,
            end=start + seconds,
            zone_id=zone,
            x=pos["x"],
            y=pos["y"],
            z=pos.get("z", body.get("z", 0)),
            volume=result.result["volume"],
        ),
    )


def overlapping(
    state: BranchState, run: uuid.UUID, at: float, *, excluding: uuid.UUID
) -> list[tuple[SpatialPosition, str]]:
    """Resolve sounds at their original sources, even after a subsequent step."""
    return [
        (
            SpatialPosition(
                entity_id=uuid.UUID(key), zone_id=row["zone_id"], x=row["x"], y=row["y"], z=row["z"]
            ),
            row["volume"],
        )
        for key, row in sorted(state.projections.get(VOICES, {}).items())
        if key != str(excluding)
        and row["branch"] == str(state.branch_id)
        and row["run"] == str(run)
        and row["start"] <= at < row["end"]
    ]
