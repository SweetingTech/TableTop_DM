"""Bounded authored choices for a world manager's quest readiness goal."""

from __future__ import annotations

import uuid
from typing import Annotated, Any

from pydantic import StringConstraints

from domains.tabletop.activities import position
from domains.tabletop.campaign.operator.tasks import TaskStep
from domains.tabletop.campaign.operator.tools import EmptyRequest
from domains.tabletop.campaign.operator.verification import QuestStatus, WorldVerificationRequest
from domains.tabletop.quests.contracts import QUESTS, MoveObjective, Quest, target
from domains.tabletop.rules import capable
from domains.tabletop.spatial import MoveOrigin, MoveRequest, move_entity
from kernel.state import BranchState
from population.life import route

MOVE = "tabletop.spatial.move"
QUEST_ROUTE_PREFIX = "quest route:"
QUEST_OUTCOME_QUESTION = "Which quest should reach READY? Supply one QUEST_STATUS outcome."
UNREACHABLE_QUESTION = (
    "Which route or controlled character should I use? "
    "None of the reachable authored approaches matches this request."
)


class QuestRoute(EmptyRequest):
    choice: str
    label: str
    steps: tuple[TaskStep, ...] = ()


class QuestRoutes(EmptyRequest):
    title: str
    state: str
    choices: tuple[QuestRoute, ...]


class RouteSelection(EmptyRequest):
    choice: Annotated[str, StringConstraints(strip_whitespace=True, to_lower=True, max_length=32)]


class QuestOutcomeRequired(ValueError):
    """An explicit route request needs one typed quest readiness goal."""


def ready_quest(outcome: WorldVerificationRequest | None) -> QuestStatus | None:
    if outcome is not None and len(outcome.conditions) == 1:
        (condition,) = outcome.conditions
        if isinstance(condition, QuestStatus) and condition.status == "READY":
            return condition
    return None


def reenter(state: BranchState, destination: dict[str, Any]) -> list[dict[str, Any]]:
    """Credit an objective at the current tile by leaving and legally returning."""
    blocked = {
        (int(row["x"]), int(row["y"]))
        for row in state.projections.get("tabletop.obstacles", {}).values()
    }
    x, y = destination["x"], destination["y"]
    if (x, y) in blocked:
        return []
    for neighbor_x, neighbor_y in ((x + 1, y), (x, y + 1), (x - 1, y), (x, y - 1)):
        if (neighbor_x, neighbor_y) not in blocked:
            return [{**destination, "x": neighbor_x, "y": neighbor_y}, destination]
    return []


def journey(
    state: BranchState,
    quest_id: uuid.UUID,
    owner: uuid.UUID,
    goals: tuple[MoveObjective, ...],
    limit: int,
) -> tuple[TaskStep, ...]:
    steps: list[TaskStep] = []
    projected = state.working_copy()
    key = str(owner)
    visited: set[tuple[str, int, int, int]] = set()
    for goal in goals:
        if (goal.zone_id, goal.x, goal.y, goal.z) in visited:
            continue
        destination = goal.model_dump(include={"zone_id", "x", "y", "z"})
        path = (
            reenter(projected, destination)
            if position(projected, key) == destination
            else route(projected, key, destination)
        )
        if not path or len(steps) + len(path) > limit:
            return ()
        for point in path:
            current = position(projected, key)
            move = MoveRequest(
                dx=point["x"] - current["x"],
                dy=point["y"] - current["y"],
                expected_origin=MoveOrigin.model_validate(current),
                expected_quest_id=quest_id,
            )
            steps.append(
                TaskStep(tool=MOVE, body_id=owner, parameters=move.model_dump(mode="json"))
            )
            for delta in move_entity(projected, owner, move).deltas:
                projected.apply(delta)
            visited.add((point["zone_id"], point["x"], point["y"], point["z"]))
    return tuple(steps)


def quest_routes(
    state: BranchState,
    condition: QuestStatus,
    outcome: WorldVerificationRequest,
    run_id: uuid.UUID,
    controlled: frozenset[uuid.UUID],
    *,
    replacing: bool,
    limit: int,
) -> QuestRoutes:
    raw = state.projections.get(QUESTS, {}).get(str(condition.quest_id))
    quest = Quest.model_validate(raw) if raw is not None else None
    status = quest.status if quest is not None and quest.run_id == run_id else "MISSING"
    owner = quest.owner_id if quest is not None else None
    choices: list[QuestRoute] = []
    verify = TaskStep(tool="world.verify", parameters=outcome.model_dump(mode="json"))
    if not replacing or status == "READY":
        choices.append(
            QuestRoute(choice="check", label="Check current quest readiness", steps=(verify,))
        )

    if (
        status == "ACTIVE"
        and quest is not None
        and owner in controlled
        and owner is not None
        and capable(state.projections.get("tabletop.entities", {}).get(str(owner), {}))
    ):
        groups = (
            ("Original approach", quest.objectives, quest.evidence),
            *(
                (approach.title, approach.objectives, proof)
                for approach, proof in zip(
                    quest.alternate_approaches, quest.alternate_evidence, strict=True
                )
            ),
        )
        for ordinal, (title, objectives, evidence) in enumerate(groups):
            unfinished = tuple(
                objective
                for objective, proof in zip(objectives, evidence, strict=True)
                if proof.progress < target(objective)
            )
            moves = tuple(
                objective for objective in unfinished if isinstance(objective, MoveObjective)
            )
            if not moves or len(moves) != len(unfinished):
                continue
            steps = journey(state, quest.quest_id, owner, moves, limit)
            if steps:
                choices.append(
                    QuestRoute(
                        choice=f"route{ordinal}",
                        label=f"{title}: {moves[0].description}",
                        steps=steps,
                    )
                )

    choices.append(
        QuestRoute(
            choice="ask", label="Ask the manager if none of the listed options meets the request"
        )
    )
    return QuestRoutes(
        title=quest.title if quest is not None else "Requested quest",
        state=status,
        choices=tuple(choices),
    )
