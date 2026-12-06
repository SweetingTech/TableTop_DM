"""Build a DM-only planning context and validate the provider's proposed tool plan."""

from __future__ import annotations

import json
import re
import uuid
from datetime import UTC, datetime
from typing import Annotated, Any, Protocol, Self

from pydantic import AwareDatetime, Field, StringConstraints, model_validator

from domains.tabletop.campaign.operator.quest_routes import (
    MOVE,
    QUEST_ROUTE_PREFIX,
    UNREACHABLE_QUESTION,
    QuestOutcomeRequired,
    QuestRoutes,
    RouteSelection,
    quest_routes,
    ready_quest,
)
from domains.tabletop.campaign.operator.tasks import (
    DELEGATE_TOOL,
    Clarification,
    DelegationRequest,
    OperatorTask,
    PlanningIssue,
    ReplanReason,
    TaskStep,
)
from domains.tabletop.campaign.operator.tools import (
    SERVICE_TOOLS,
    TIMELINE_TOOLS,
    CampaignOperatorTools,
    EmptyRequest,
    ToolInvocation,
    ToolScope,
)
from domains.tabletop.campaign.operator.verification import (
    ArrivalCondition,
    LivingBody,
    ProtectedBody,
    RestoredCheckpoint,
    RivalFactions,
    RunningClock,
    StoryStage,
    WorldVerificationRequest,
)
from domains.tabletop.world_time import ClockArrival
from kernel.errors import AuthorizationDenied
from kernel.reference_library import ReferenceHit, ReferenceLibrary, ReferenceQuery

OPERATOR_PROMPT_VERSION = "campaign-operator-plan-1.5.0"
OPERATOR_REFERENCE_PROMPT_VERSION = "campaign-operator-plan-1.6.0"
OPERATOR_REPAIR_PROMPT_VERSION = "campaign-operator-replan-1.0.0"
OPERATOR_SUFFIX_PROMPT_VERSION = "campaign-operator-suffix-1.0.0"
OPERATOR_QUEST_PROMPT_VERSION = "campaign-operator-quest-route-1.0.0"
OPERATOR_CONTEXT_BYTES = 65_536
SUPPLEMENTAL_FACT_BYTES = 4_096
READ_ONLY_PREFIX = "read-only:"
READ_ONLY_TOOLS = frozenset(
    {"world.inspect", "world.verify", "event.inspect", "checkpoint.list", "checkpoint.inspect"}
)
REPLACEMENT_EXCLUDED_TOOLS = TIMELINE_TOOLS | {
    DELEGATE_TOOL,
    "tabletop.campaign.setup",
    "tabletop.campaign.configure_story",
}
RIVAL_COUNTS = (
    "two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen"
).split()
RIVAL_REQUEST = re.compile(
    rf"create\s+({'|'.join(RIVAL_COUNTS)}|[0-9]{{1,2}})\s+rival\s+factions[.!]?",
    re.IGNORECASE,
)
ARRIVAL_REQUEST = re.compile(r"run until (?:the )?(.+?) reaches (?:the )?(.+?)[.!]?", re.IGNORECASE)
RETURN_REQUEST = re.compile(
    r"return before (.+?), keep (?:the )?(.+?) alive, (?:and )?continue[.!]?", re.IGNORECASE
)


class CompletedAction(EmptyRequest):
    number: int
    tool: str
    event_id: uuid.UUID | None


class ReplacementContext(EmptyRequest):
    reason: ReplanReason
    failed_step: TaskStep
    completed: tuple[CompletedAction, ...]
    checks: tuple[dict[str, Any], ...] = ()


class PlanningInput(EmptyRequest):
    instruction: str
    clarifications: tuple[Clarification, ...]
    facts: dict[str, Any]
    tools: tuple[dict[str, Any], ...]
    observed_at: AwareDatetime
    seed: int
    outcome: WorldVerificationRequest | None = None
    references: tuple[ReferenceHit, ...] = Field(default=(), exclude_if=lambda value: not value)
    repair: PlanningIssue | None = Field(default=None, exclude_if=lambda value: value is None)
    replacement: ReplacementContext | None = Field(
        default=None, exclude_if=lambda value: value is None
    )
    quest_routes: QuestRoutes | None = Field(default=None, exclude=True)


class PlanningResponse(EmptyRequest):
    steps: Annotated[tuple[TaskStep, ...], Field(min_length=1, max_length=32)] | None = None
    question: (
        Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
        | None
    ) = None

    @model_validator(mode="after")
    def choose_one_outcome(self) -> Self:
        if (self.steps is None) == (self.question is None):
            raise ValueError("operator planner must return steps or one material question")
        return self


class OperatorPlanningProvider(Protocol):
    @property
    def model_version(self) -> str: ...

    def complete(self, request: PlanningInput) -> object: ...


class RecoverablePlanningFailure(ValueError):
    """A provider failure that can be reconsidered under a fresh planning lease."""

    def __init__(self, reason: PlanningIssue) -> None:
        super().__init__(reason)
        self.reason = reason


def compact_schema(value: Any) -> Any:
    if isinstance(value, list):
        return [compact_schema(item) for item in value]
    if isinstance(value, dict):
        compact = {}
        for key, item in value.items():
            if key in {"properties", "$defs", "patternProperties"}:
                compact[key] = {name: compact_schema(schema) for name, schema in item.items()}
            elif key not in {"title", "default", "description"}:
                compact[key] = compact_schema(item)
        return compact
    return value


def task_inventory(tools: CampaignOperatorTools, scope: ToolScope) -> tuple[dict[str, Any], ...]:
    return (
        *(row for row in tools.inventory(scope) if row["available"]),
        {
            "name": DELEGATE_TOOL,
            "requires_body": False,
            "available": True,
            "parameters": DelegationRequest.model_json_schema(),
        },
    )


def read_only_instruction(instruction: str) -> bool:
    return instruction.casefold().startswith(READ_ONLY_PREFIX)


def declared_outcome(task: OperatorTask) -> WorldVerificationRequest | None:
    return next(
        (
            item.outcome
            for item in reversed(task.progress.clarifications)
            if item.outcome is not None
        ),
        task.request.outcome,
    )


def label_key(label: str) -> str:
    return " ".join(label.casefold().split())


def arrival_outcome(
    facts: dict[str, Any], subject: str, destination: str
) -> WorldVerificationRequest | None:
    bodies = [row for row in facts["entities"] if label_key(row["name"]) == subject]
    zones = [
        {"zone_id": zone_id}
        for zone_id, zone in facts["zones"].items()
        if label_key(zone["name"]) == destination
    ]
    landmarks = [
        {
            "zone_id": row["location"]["zone_id"],
            "point": {key: row["location"].get(key, 0) for key in ("x", "y", "z")},
        }
        for row in facts["entities"]
        if row["type"] == "LANDMARK"
        and label_key(row["name"]) == destination
        and {"x", "y", "zone_id"} <= row["location"].keys()
    ]
    places = [*zones, *landmarks]
    if len(bodies) != 1 or len(places) != 1:
        return None
    target = ClockArrival.model_validate({"entity_id": bodies[0]["entity_id"], **places[0]})
    return WorldVerificationRequest(
        conditions=(ArrivalCondition(kind="CLOCK_ARRIVAL", target=target),)
    )


def rewind_outcome(
    facts: dict[str, Any], before: str, subject: str
) -> WorldVerificationRequest | None:
    checkpoints = [
        row for row in facts.get("checkpoints", ()) if label_key(row["label"]) == f"before {before}"
    ]
    bodies = [row for row in facts["entities"] if label_key(row["name"]) == subject]
    if len(checkpoints) != 1 or len(bodies) != 1:
        return None
    checkpoint = checkpoints[0]
    label = re.compile(rf"\b{re.escape(before.removeprefix('the '))}\b")
    scenes = [
        scene
        for scene in facts["story_outline"]
        if label.search(label_key(scene["title"]))
        and facts["story_stages"].get(scene["scene_id"]) == "COMPLETED"
        and checkpoint["seconds"] < scene["opens_seconds"]
    ]
    if len(scenes) != 1:
        return None
    entity_id = uuid.UUID(bodies[0]["entity_id"])
    return WorldVerificationRequest(
        conditions=(
            RestoredCheckpoint(
                kind="RESTORED_CHECKPOINT",
                checkpoint_id=uuid.UUID(checkpoint["checkpoint_id"]),
                source_branch_id=uuid.UUID(facts["canonical_branch_id"]),
            ),
            LivingBody(kind="BODY_ALIVE", entity_id=entity_id),
            ProtectedBody(kind="BODY_PROTECTED", entity_id=entity_id),
            RunningClock(kind="CLOCK_RUNNING"),
            StoryStage(kind="STORY_STAGE", scene_id=scenes[0]["scene_id"], stage="COMPLETED"),
        ),
        wait_until_seconds=scenes[0]["deadline_seconds"],
    )


def resolve_named_outcome(
    instruction: str, facts: dict[str, Any]
) -> WorldVerificationRequest | None:
    normalized = label_key(instruction)
    if match := ARRIVAL_REQUEST.fullmatch(normalized):
        return arrival_outcome(facts, *match.groups())
    if match := RETURN_REQUEST.fullmatch(normalized):
        return rewind_outcome(facts, *match.groups())
    return None


def required_rivals(instruction: str) -> int | None:
    match = RIVAL_REQUEST.fullmatch(instruction.strip())
    if match is None:
        return None
    count = match[1].lower()
    number = int(count) if count.isdecimal() else RIVAL_COUNTS.index(count) + 2
    return number if 2 <= number <= 16 else None


def plan_outcome(
    request: PlanningInput, steps: tuple[TaskStep, ...]
) -> WorldVerificationRequest | None:
    count = required_rivals(request.instruction)
    if count is None:
        return request.outcome

    # The instruction fixes the count. The manager or planner may name the factions.
    proposed = request.outcome
    if proposed is None:
        terminal = steps[-1]
        if terminal.tool != "world.verify" or terminal.branch != "ACTIVE":
            raise ValueError("rival faction creation requires a terminal rivalry check")
        proposed = WorldVerificationRequest.model_validate(terminal.parameters)
    existing = tuple(sorted(request.facts["factions"]))
    rivalry = next(
        (
            condition
            for condition in proposed.conditions
            if isinstance(condition, RivalFactions)
            and len(set(condition.faction_ids)) == len(condition.faction_ids) == count
            and not set(condition.faction_ids).intersection(existing)
        ),
        None,
    )
    if rivalry is None:
        raise ValueError("rivalry check does not match the requested number of new factions")
    pinned = rivalry.model_copy(update={"previous_faction_ids": existing})
    if request.outcome is None:
        return WorldVerificationRequest(conditions=(pinned,))
    conditions = tuple(
        pinned if condition == rivalry else condition for condition in proposed.conditions
    )
    return WorldVerificationRequest(
        conditions=conditions, wait_until_seconds=request.outcome.wait_until_seconds
    )


def bounded_records(records: dict[str, Any]) -> dict[str, Any]:
    selected = {}
    remaining = SUPPLEMENTAL_FACT_BYTES
    for identity, record in sorted(records.items()):
        size = len(json.dumps({identity: record}, ensure_ascii=False).encode("utf-8"))
        if size <= remaining:
            selected[identity] = record
            remaining -= size
    return selected


def prepare_planning(
    tools: CampaignOperatorTools, task: OperatorTask, library: ReferenceLibrary | None = None
) -> tuple[PlanningInput, str]:
    scope = ToolScope(task.world_id, task.progress.active_branch_id, task.operator_actor_id)
    read_only = read_only_instruction(task.request.instruction)
    replacement = None
    if task.progress.replan_pending:
        superseded = task.progress.superseded_plans[-1]
        replacement = ReplacementContext(
            reason=superseded.reason,
            failed_step=superseded.failed_step,
            completed=tuple(
                CompletedAction(
                    number=row.number, tool=row.receipt.tool, event_id=row.receipt.event_id
                )
                for row in task.progress.receipts
            ),
            checks=tuple(superseded.check.output.get("checks", ())) if superseded.check else (),
        )
    inventory = tuple(
        compact_schema(entry)
        for entry in task_inventory(tools, scope)
        if not read_only or entry["name"] in READ_ONLY_TOOLS
        if replacement is None or entry["name"] not in REPLACEMENT_EXCLUDED_TOOLS
    )
    source, _ = tools.scoped_source(scope)
    read, branch, actor = source.read_reference(
        lambda: (
            tools.inspect_world(source, scope),
            source.states.get(scope.branch_id),
            source.authority(scope.world_id, scope.actor_id),
        )
    )
    if read.state_hash is None:
        raise ValueError("world inspection did not provide a state hash")
    current = read.output
    # Planning sees scoped facts; it never consumes character context, dialogue or task logs.
    facts = {
        key: current.get(key)
        for key in (
            "name",
            "canonical_branch_id",
            "continuation_epoch",
            "projection_version",
            "clock",
            "entities",
            "campaign_configured",
            "zones",
            "live_runs",
            "parties",
            "protections",
        )
    }
    for title, rows in (("factions", current["factions"]), ("gods", current["gods"])):
        facts[title] = {
            key: {
                "revision": item.get("revision"),
                "name": (item.get("faction") or {}).get("name"),
            }
            for key, item in sorted(rows.get("singleton", {}).items())
        }
    facts["deity_definitions"] = [
        {key: row[key] for key in ("deity_id", "name", "domains", "motives") if key in row}
        for row in current["deity_definitions"]
    ]
    facts["story_stages"] = {
        scene: progress.get("stage")
        for scene, progress in current["story_progress"].get("scenes", {}).items()
    }
    facts["story_outline"] = current["story_outline"]
    if any(item["name"] == "checkpoint.list" for item in inventory):
        checkpoint_result = tools.execute(
            scope,
            "checkpoint.list",
            ToolInvocation(idempotency_key="plan-checkpoints", parameters={"limit": 20}),
        )
        facts["checkpoints"] = [
            {
                "label": row["label"],
                "checkpoint_id": row["manifest"]["checkpoint_id"],
                "seconds": row["manifest"]["boundary"]["simulated_seconds"],
            }
            for row in checkpoint_result.output["checkpoints"]
        ]
    outcome = (
        task.progress.superseded_plans[-1].plan.outcome
        if replacement
        else declared_outcome(task) or resolve_named_outcome(task.request.instruction, facts)
    )
    quest_condition = ready_quest(outcome)
    routes = None
    if task.request.instruction.casefold().startswith(QUEST_ROUTE_PREFIX):
        if outcome is None or quest_condition is None:
            raise QuestOutcomeRequired
        names = {entry["name"] for entry in inventory}
        routes = quest_routes(
            branch,
            quest_condition,
            outcome,
            task.progress.active_run_id,
            actor.controlled_entity_ids if MOVE in names else frozenset(),
            replacing=replacement is not None,
            limit=32 - len(task.progress.receipts),
        )
    conditions = [item.model_dump(mode="json") for item in outcome.conditions] if outcome else []
    if replacement:
        conditions.extend(check["expected"] for check in replacement.checks)
    quest_ids = {item["quest_id"] for item in conditions if item["kind"] == "QUEST_STATUS"}
    party_ids = {item["party_id"] for item in conditions if item["kind"] == "PARTY_INVITATION"}
    if replacement and replacement.failed_step.tool == "tabletop.party.invite":
        party_ids.add(str(replacement.failed_step.parameters["party_id"]))
    facts["quests"] = bounded_records(
        {key: row for key, row in current["quests"].items() if key in quest_ids}
    )
    facts["party_invitations"] = bounded_records(
        {
            key: row
            for key, row in current["party_invitations"].items()
            if row["party_id"] in party_ids
        }
    )
    seed = (task.task_id.int + len(task.progress.clarifications)) % (2**31)
    references = (
        library.search(
            task.world_id,
            task.operator_actor_id,
            ReferenceQuery(query=task.request.instruction[:800], limit=2),
        )
        if library is not None
        else ()
    )
    return PlanningInput(
        instruction=task.request.instruction,
        clarifications=task.progress.clarifications,
        facts=facts,
        tools=inventory,
        observed_at=datetime.now(UTC),
        seed=seed,
        outcome=outcome,
        references=references,
        repair=task.progress.planning_issue,
        replacement=replacement,
        quest_routes=routes,
    ), read.state_hash


def validated_plan(
    raw: object, request: PlanningInput, tools: CampaignOperatorTools
) -> PlanningResponse:
    if isinstance(raw, str):
        raw = json.loads(raw)
    if request.quest_routes is None:
        result = PlanningResponse.model_validate(raw)
    else:
        selected = RouteSelection.model_validate(raw).choice
        choice = next(
            (route for route in request.quest_routes.choices if route.choice == selected), None
        )
        if choice is None:
            raise ValueError("operator selected an unavailable quest route")
        result = (
            PlanningResponse(steps=choice.steps)
            if choice.steps
            else PlanningResponse(question=UNREACHABLE_QUESTION)
        )
    validate_task_steps(tools, result.steps or (), request.tools)
    return result


def validate_task_steps(
    tools: CampaignOperatorTools,
    steps: tuple[TaskStep, ...],
    inventory: tuple[dict[str, Any], ...],
    *,
    validate_arguments: bool = True,
) -> None:
    permitted = {row["name"]: row for row in inventory}
    bus = tools.snapshot().bus
    for step in steps:
        tool = permitted.get(step.tool)
        if tool is None:
            raise AuthorizationDenied("operator provider selected a tool outside the world grant")
        if tool["requires_body"] != (step.body_id is not None):
            raise ValueError("operator provider selected an invalid tool body")
        if step.tool == DELEGATE_TOOL:
            if step.branch != "ACTIVE":
                raise ValueError("delegation requires the current task branch")
            delegated = DelegationRequest.model_validate(step.parameters)
            validate_task_steps(tools, delegated.steps, inventory)
            continue
        if not validate_arguments:
            continue
        service = SERVICE_TOOLS.get(step.tool)
        model = (
            service.request_model
            if service is not None
            else bus.definition(step.tool).request_model
        )
        assert model is not None
        if step.parameters.keys() - model.model_fields.keys():
            raise ValueError("operator provider proposed unknown tool parameters")
        model.model_validate(step.parameters)
