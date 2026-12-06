from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from cognition.openai_compatible import configured_operator
from domains.tabletop.campaign.operator.planning import (
    PlanningInput,
    PlanningResponse,
    RecoverablePlanningFailure,
    compact_schema,
    plan_outcome,
    resolve_named_outcome,
    validated_plan,
)
from domains.tabletop.campaign.operator.quest_routes import QuestRoute, QuestRoutes, journey
from domains.tabletop.campaign.operator.tasks import TaskStep
from domains.tabletop.quests.contracts import QUESTS, MoveObjective
from domains.tabletop.spatial import MoveOrigin, MoveRequest, move, move_entity
from kernel.api.app import create_app
from kernel.contracts import BranchKind, CommandProposal
from kernel.errors import ActionTargetUnavailable
from kernel.state import BranchState
from tests.unit.cognition.test_deliberation_transport import model_server

pytestmark = pytest.mark.unit
operator_model_server = model_server


def test_quest_route_visits_initial_tile_with_real_moves_and_credits_repeated_objectives():
    body, quest = uuid.uuid4(), uuid.uuid4()
    state = BranchState(
        world_id=uuid.uuid4(),
        branch_id=uuid.uuid4(),
        kind=BranchKind.CANONICAL,
        projections={
            "tabletop.entities": {str(body): {"x": 0, "y": 0}},
            "tabletop.obstacles": {"east": {"x": 1, "y": 0}},
        },
    )
    objective = MoveObjective(kind="MOVE", description="Return to the pub door", x=0, y=0)
    steps = journey(state, quest, body, (objective, objective), 2)
    assert [(step.parameters["dx"], step.parameters["dy"]) for step in steps] == [(0, 1), (0, -1)]
    assert not journey(state, quest, body, (objective,), 1)
    assert state.projections["tabletop.entities"][str(body)]["y"] == 0


def test_quest_move_rechecks_its_origin_before_applying_any_movement():
    assert MoveRequest(dx=1, dy=0).model_dump() == {"dx": 1, "dy": 0}
    body = uuid.uuid4()
    state = BranchState(
        world_id=uuid.uuid4(),
        branch_id=uuid.uuid4(),
        kind=BranchKind.CANONICAL,
        projections={"tabletop.entities": {str(body): {"x": 2, "y": 0}}},
    )
    move = MoveRequest(dx=1, dy=0, expected_origin=MoveOrigin(zone_id="world", x=0, y=0))
    with pytest.raises(ActionTargetUnavailable, match="movement origin has changed"):
        move_entity(state, body, move)
    assert state.projections["tabletop.entities"][str(body)]["x"] == 2


def test_quest_move_rechecks_ownership_and_readiness_at_dispatch():
    body, quest, run = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    state = BranchState(
        world_id=uuid.uuid4(),
        branch_id=uuid.uuid4(),
        kind=BranchKind.CANONICAL,
        projections={
            "tabletop.entities": {str(body): {"x": 0, "y": 0}},
            QUESTS: {str(quest): {"status": "READY", "owner_id": str(body), "run_id": str(run)}},
        },
    )
    proposal = CommandProposal(
        world_id=state.world_id,
        branch_id=state.branch_id,
        run_id=run,
        actor_id=uuid.uuid4(),
        embodied_entity_id=body,
        command_type="tabletop.spatial.move",
        parameters={"dx": 1, "dy": 0, "expected_quest_id": str(quest)},
        idempotency_key="ready-quest-no-move",
    )
    with pytest.raises(ActionTargetUnavailable, match="quest is no longer active"):
        move(proposal, state)
    assert state.projections["tabletop.entities"][str(body)]["x"] == 0


def test_quest_route_transport_excludes_tools_and_never_accepts_unlisted_effects(
    operator_model_server, monkeypatch
):
    endpoint, requests, replies = operator_model_server
    monkeypatch.setenv("TTDM_OPERATOR_MODE", "openai-compatible")
    monkeypatch.setenv("TTDM_OPERATOR_BASE_URL", endpoint)
    monkeypatch.setenv("TTDM_OPERATOR_MODEL", "campaign-fixture")
    monkeypatch.setenv("TTDM_OPERATOR_RUNTIME_KIND", "LOCAL_LLM")
    replies.append(
        (
            200,
            {
                "choices": [
                    {"finish_reason": "stop", "message": {"content": '{"choice":" Route1 "}'}}
                ]
            },
        )
    )
    provider = configured_operator()
    assert provider is not None
    move = TaskStep(
        tool="tabletop.spatial.move",
        body_id=uuid.uuid4(),
        parameters={"dx": 1, "dy": 0},
    )
    context = PlanningInput(
        instruction="Send the Warden by the city gate",
        clarifications=(),
        facts={"private": "this unrelated fact must not reach the route provider"},
        tools=({"name": move.tool, "requires_body": True},),
        observed_at=datetime.now(UTC),
        seed=7,
        quest_routes=QuestRoutes(
            title="Find the crew",
            state="ACTIVE",
            choices=(QuestRoute(choice="route1", label="City gate", steps=(move,)),),
        ),
    )
    tools = create_app().extensions["campaign_operator_tools"]
    assert validated_plan(provider.complete(context), context, tools).steps == (move,)
    wire = requests[0][1]["messages"][1]["content"]
    assert requests[0][1]["temperature"] == 0
    assert json.loads(wire)["options"] == {"route1": "City gate"}
    assert str(move.body_id) not in wire
    assert "tools" not in wire and "private" not in wire
    with pytest.raises(ValueError, match="unavailable quest route"):
        validated_plan({"choice": "route7"}, context, tools)
    with pytest.raises(ValidationError):
        validated_plan(
            {"choice": "route1", "steps": [{"tool": "tabletop.entity.spawn"}]},
            context,
            tools,
        )


def test_operator_transport_is_opt_in_and_uses_distinct_planning_context(
    operator_model_server, monkeypatch
):
    endpoint, requests, replies = operator_model_server
    monkeypatch.setenv("TTDM_OPERATOR_MODE", "off")
    assert configured_operator() is None
    monkeypatch.setenv("TTDM_OPERATOR_MODE", "openai-compatible")
    monkeypatch.setenv("TTDM_OPERATOR_BASE_URL", endpoint)
    monkeypatch.setenv("TTDM_OPERATOR_MODEL", "campaign-fixture")
    replies.append(
        (
            200,
            {
                "choices": [
                    {
                        "finish_reason": "stop",
                        "message": {"content": json.dumps({"steps": [{"tool": "world.inspect"}]})},
                    }
                ]
            },
        )
    )
    provider = configured_operator()
    assert provider is not None
    context = PlanningInput(
        instruction="Inspect my world",
        clarifications=(),
        facts={"continuation_epoch": 1},
        tools=({"name": "world.inspect"},),
        observed_at=datetime.now(UTC),
        seed=7,
    )
    result = PlanningResponse.model_validate(provider.complete(context))
    assert result.steps is not None and result.steps[0].tool == "world.inspect"
    path, request = requests[0]
    assert path == "/v1/chat/completions" and request["model"] == "campaign-fixture"
    assert "world manager" in request["messages"][0]["content"]
    assert json.loads(request["messages"][1]["content"]) == context.model_dump(
        mode="json", exclude={"seed"}
    )


def test_operator_plan_has_one_outcome_and_keeps_schema_property_names():
    with pytest.raises(ValidationError):
        PlanningResponse.model_validate(
            {"question": "Where?", "steps": [{"tool": "world.inspect"}]}
        )
    with pytest.raises(ValidationError):
        PlanningResponse.model_validate({"steps": [{"tool": "world.inspect"}], "success": True})
    schema = {"properties": {"description": {"title": "Description", "type": "string"}}}
    assert compact_schema(schema) == {"properties": {"description": {"type": "string"}}}


def test_operator_retry_abbreviates_the_wire_catalog_without_dropping_current_facts(
    operator_model_server, monkeypatch
):
    endpoint, requests, replies = operator_model_server
    monkeypatch.setenv("TTDM_OPERATOR_MODE", "openai-compatible")
    monkeypatch.setenv("TTDM_OPERATOR_BASE_URL", endpoint)
    monkeypatch.setenv("TTDM_OPERATOR_MODEL", "campaign-fixture")
    inspection = json.dumps({"steps": [{"tool": "world.inspect"}]})
    replies.extend(
        [
            (200, {"choices": [{"finish_reason": "length", "message": {"content": "partial"}}]}),
            (200, {"choices": [{"finish_reason": "stop", "message": {"content": inspection}}]}),
        ]
    )
    tool = {
        "name": "tabletop.campaign.setup",
        "requires_body": False,
        "parameters": {
            "required": ["definition"],
            "properties": {"definition": {"enum": ["x" * 1000]}},
        },
    }
    read = {
        "name": "world.inspect",
        "requires_body": False,
        "parameters": {"type": "object", "properties": {}, "additionalProperties": False},
    }
    provider = configured_operator()
    assert provider is not None
    context = PlanningInput(
        instruction="Inspect my world",
        clarifications=(),
        facts={"clock": {"seconds": 7}},
        tools=(read, tool),
        observed_at=datetime.now(UTC),
        seed=7,
    )
    with pytest.raises(RecoverablePlanningFailure) as failed:
        provider.complete(context)
    assert failed.value.reason == "provider_invalid_response"
    repair = context.model_copy(update={"repair": failed.value.reason})
    plan = PlanningResponse.model_validate(provider.complete(repair))
    assert plan.steps == (TaskStep(tool="world.inspect"),)
    wire = json.loads(requests[1][1]["messages"][1]["content"])
    assert wire["facts"] == repair.facts
    assert wire["tools"] == [
        {
            "name": "world.inspect",
            "requires_body": False,
            "parameter_names": [],
            "required_parameters": [],
        },
        {
            "name": tool["name"],
            "requires_body": False,
            "parameter_names": ["definition"],
            "required_parameters": ["definition"],
        },
    ]
    assert repair.tools == (read, tool)


@pytest.mark.parametrize(
    ("ids", "expected"),
    [
        (["a", "b", "c"], True),
        (["a", "b"], False),
        (["a", "a", "c"], False),
        (["a", "b", "old"], False),
    ],
)
def test_rival_faction_outcome_matches_requested_count_and_excludes_existing(ids, expected):
    request = PlanningInput(
        instruction="Create three rival factions.",
        clarifications=(),
        facts={"factions": {"old": {}}},
        tools=(),
        observed_at=datetime.now(UTC),
        seed=7,
    )
    parameters = {"conditions": [{"kind": "FACTION_RIVALRY", "faction_ids": ids}]}
    steps = (TaskStep(tool="world.verify", parameters=parameters),)
    if expected:
        outcome = plan_outcome(request, steps)
        parameters["conditions"][0]["previous_faction_ids"] = ["old"]
        assert (
            outcome is not None and outcome.model_dump(mode="json", exclude_none=True) == parameters
        )
    else:
        with pytest.raises(ValueError, match="requested number of new factions"):
            plan_outcome(request, steps)


def test_named_arrival_requires_an_unambiguous_subject_and_destination():
    courier, capital = (str(uuid.uuid4()) for _ in range(2))
    facts = {
        "entities": [{"name": "Courier", "type": "NPC", "entity_id": courier}],
        "zones": {capital: {"name": "Capital"}},
    }
    instruction = "Run until the Courier reaches the Capital."
    outcome = resolve_named_outcome(instruction, facts)
    assert outcome is not None
    assert outcome.model_dump(mode="json")["conditions"] == [
        {
            "kind": "CLOCK_ARRIVAL",
            "target": {"entity_id": courier, "zone_id": capital, "point": None},
        }
    ]
    facts["zones"][str(uuid.uuid4())] = {"name": "Capital"}
    assert resolve_named_outcome(instruction, facts) is None
