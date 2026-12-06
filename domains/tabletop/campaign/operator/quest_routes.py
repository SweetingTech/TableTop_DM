"""Bounded authored choices for a world manager's quest readiness goal."""

from __future__ import annotations

import uuid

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
UNREACHABLE_QUESTION = (
    "Which route or controlled character should I use? "
    "There is no reachable authored movement approach for this quest right now."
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
    choice: str


def ready_quest(outcome: WorldVerificationRequest | None) -> QuestStatus | None:
    if outcome is not None and len(outcome.conditions) == 1:
        (condition,) = outcome.conditions
        if isinstance(condition, QuestStatus) and condition.status == "READY":
            return condition
    return None


def journey(
    state: BranchState, owner: uuid.UUID, goals: tuple[MoveObjective, ...], limit: int
) -> tuple[TaskStep, ...]:
    steps: list[TaskStep] = []
    projected = state.working_copy()
    key = str(owner)
    for goal in goals:
        destination = goal.model_dump(include={"zone_id", "x", "y", "z"})
        path = route(projected, key, destination)
        if not path or len(steps) + len(path) > limit:
            return ()
        for point in path:
            current = position(projected, key)
            move = MoveRequest(
                dx=point["x"] - current["x"],
                dy=point["y"] - current["y"],
                expected_origin=MoveOrigin.model_validate(current),
            )
            steps.append(
                TaskStep(tool=MOVE, body_id=owner, parameters=move.model_dump(mode="json"))
            )
            for delta in move_entity(projected, owner, move).deltas:
                projected.apply(delta)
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
) -> QuestRoutes | None:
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
            steps = journey(state, owner, moves, limit)
            if steps:
                choices.append(
                    QuestRoute(
                        choice=f"route{ordinal}",
                        label=f"{title}: {moves[0].description}",
                        steps=steps,
                    )
                )

    if not replacing and status != "READY" and len(choices) == 1:
        # An ordinary plan can accept the quest or pursue non-movement objectives.
        return None
    if not choices:
        choices.append(
            QuestRoute(choice="ask", label="Ask the manager for a reachable authored route")
        )
    return QuestRoutes(
        title=quest.title if quest is not None else "Requested quest",
        state=status,
        choices=tuple(choices),
    )
