"""Private, per-character intentions. Only the movement command can change position."""

from __future__ import annotations

from uuid import UUID

from pydantic import BaseModel, ConfigDict

from cognition.dialogue_generation import fiction
from cognition.engine import DecisionAction
from domains.tabletop.spatial import MoveOrigin, MoveRequest
from domains.tabletop.spatial.scene import PerceivedScene


class Journey(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    landmark: UUID
    name: str
    target: MoveOrigin


class Route(BaseModel):
    model_config = ConfigDict(frozen=True)

    journey: Journey
    origin: MoveOrigin
    steps: tuple[str, ...]
    continuing: bool

    def present(self, key: str) -> dict:
        target = self.journey.target
        return {
            "key": key,
            "name": self.journey.name,
            "x": target.x,
            "y": target.y,
            "here": target == self.origin,
            "continuing": self.continuing,
            "steps": list(self.steps),
        }

    def select(self, choice: DecisionAction) -> DecisionAction:
        if not self.steps:
            raise ValueError("no steps available")
        if choice.command_type == "tabletop.dialogue.speak":
            return choice
        if choice.command_type != "tabletop.spatial.move" or choice.action not in self.steps:
            raise ValueError("step is outside the offered route")
        move = MoveRequest.model_validate({**choice.parameters, "expected_origin": self.origin})
        return choice.model_copy(update={"parameters": move.model_dump(mode="json")})


def routes(
    scene: PerceivedScene, actions: tuple[DecisionAction, ...], prior: Journey | None
) -> dict[str, Route]:
    """Offer only identified places and already authorized, distance-reducing attempts.

    Losing sight, moving to another level or a changed landmark cancels continuation.
    Do not query hidden obstacles to infer which step will succeed.
    """
    origin = next(
        (e.position for e in scene.perceived_entities if e.entity_id == scene.observer_entity_id),
        None,
    )
    if not origin:
        return {}
    start = MoveOrigin(zone_id=str(origin.zone_id), x=origin.x, y=origin.y, z=origin.z)
    moves = [
        (a.action, MoveRequest.model_validate(a.parameters))
        for a in actions
        if a.command_type == "tabletop.spatial.move"
    ]
    waiting = any(
        row.entity_id == scene.observer_entity_id and row.action_wait_seconds
        for row in scene.perceived_entities
    )
    options: dict[str, Route] = {}
    for place in sorted(scene.perceived_entities, key=lambda row: str(row.entity_id)):
        point = place.position
        if (
            place.knowledge_state != "VISIBLE"
            or place.apparent_type != "LANDMARK"
            or not place.name
            or not fiction(place.name)
            or not point
            or str(point.zone_id) != start.zone_id
            or point.z != start.z
        ):
            continue
        target = MoveOrigin(zone_id=start.zone_id, x=point.x, y=point.y, z=point.z)
        goal = Journey(landmark=place.entity_id, name=place.name, target=target)
        dx, dy = point.x - start.x, point.y - start.y
        steps = tuple(
            label
            for label, move in moves
            if abs(dx - move.dx) + abs(dy - move.dy) < abs(dx) + abs(dy)
        )
        options[f"route-{len(options) + 1}"] = Route(
            journey=goal,
            origin=start,
            steps=steps,
            continuing=prior == goal and (bool(steps) or (waiting and target != start)),
        )
    return options
