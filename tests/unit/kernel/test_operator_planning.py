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
)
from domains.tabletop.campaign.operator.tasks import TaskStep
from tests.unit.cognition.test_deliberation_transport import model_server

pytestmark = pytest.mark.unit
operator_model_server = model_server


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
