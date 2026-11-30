"""Build a DM-only planning context and validate the provider's proposed tool plan."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Annotated, Any, Protocol, Self

from pydantic import AwareDatetime, Field, StringConstraints, model_validator

from domains.tabletop.campaign.operator.tasks import (
    DELEGATE_TOOL,
    Clarification,
    DelegationRequest,
    OperatorTask,
    TaskStep,
)
from domains.tabletop.campaign.operator.tools import (
    SERVICE_TOOLS,
    CampaignOperatorTools,
    EmptyRequest,
    ToolInvocation,
    ToolScope,
)
from kernel.errors import AuthorizationDenied

OPERATOR_PROMPT_VERSION = "campaign-operator-plan-1.2.0"
OPERATOR_CONTEXT_BYTES = 65_536


class PlanningInput(EmptyRequest):
    instruction: str
    clarifications: tuple[Clarification, ...]
    facts: dict[str, Any]
    tools: tuple[dict[str, Any], ...]
    observed_at: AwareDatetime
    seed: int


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


def prepare_planning(tools: CampaignOperatorTools, task: OperatorTask) -> tuple[PlanningInput, str]:
    scope = ToolScope(task.world_id, task.progress.active_branch_id, task.operator_actor_id)
    inventory = tuple(compact_schema(entry) for entry in task_inventory(tools, scope))
    read = tools.execute(scope, "world.inspect", ToolInvocation(idempotency_key="plan-facts"))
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
    seed = (task.task_id.int + len(task.progress.clarifications)) % (2**31)
    return PlanningInput(
        instruction=task.request.instruction,
        clarifications=task.progress.clarifications,
        facts=facts,
        tools=inventory,
        observed_at=datetime.now(UTC),
        seed=seed,
    ), read.state_hash


def validated_plan(
    raw: object, request: PlanningInput, tools: CampaignOperatorTools
) -> PlanningResponse:
    if isinstance(raw, str):
        raw = json.loads(raw)
    result = PlanningResponse.model_validate(raw)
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
