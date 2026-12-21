"""Regressions for conversation boundaries and controller provenance."""

from uuid import uuid4

import pytest
from pydantic import ValidationError

from cognition.choice_state import cadence_line, speech_intent
from cognition.context import CharacterContext
from cognition.conversation import due_reply
from cognition.creature_agency import creature_options
from cognition.engine import DecisionAction
from cognition.npc_agency import Appeal
from domains.tabletop.creatures import PREFIX, Creature
from tests.unit.cognition.test_character_context import assemble, fixture_context
from tests.unit.cognition.test_conversation import conversation as conversation
from tests.unit.kernel.test_character_binding_api import _app
from tests.unit.kernel.test_creature_agency import setup_creature

pytestmark = pytest.mark.unit


def test_distinguish_warning_from_threat_and_payment_from_conditions():
    line = "Hello, I brought your backpack."
    assert speech_intent(line) == "GREET"
    assert cadence_line(line, "BRIEF") == line
    warning = "The bandit will kill you if you go alone."
    assert cadence_line(warning, "BRIEF") == warning
    assert not Appeal(uuid4(), warning, "ASSURED").pressure
    assert Appeal(uuid4(), "I’ll kill you if you leave.", "ASSURED").pressure
    assert Appeal(uuid4(), "I’ll pay you 5 gold, and you won’t have to fight", "ASSURED").wage_offer
    assert not Appeal(uuid4(), "I won’t pay you 5 gold", "ASSURED").wage_offer


def test_unrelated_utterance_does_not_consume_an_unanswered_request(conversation):
    now, control, context, source = conversation
    own = source.model_copy(
        update={
            "event_id": uuid4(),
            "embodied_entity_id": control.entity_id,
            "correlation_id": uuid4(),
        }
    )
    heard = context.observations[0].model_copy(
        update={
            "observation_id": uuid4(),
            "source_event_id": own.event_id,
            "perceived_payload": {
                "text": "Welcome home.",
                "speaker_entity_id": str(control.entity_id),
            },
        }
    )
    context = context.model_copy(update={"observations": (*context.observations, heard)})
    events = {source.event_id: source, own.event_id: own}
    schedule = due_reply(context, control, events.get, now=now)
    assert schedule.correlation_id == source.correlation_id
    events[own.event_id] = own.model_copy(update={"correlation_id": source.correlation_id})
    assert due_reply(context, control, events.get, now=now) is None


def test_incomplete_order_index_and_type_confusion_in_masked_claim():
    scene, actor, event, observation, grant = fixture_context()
    altered = observation.model_copy(deep=True)
    altered.perceived_payload["claims"][0]["value"] = 1
    result = assemble(
        scene,
        actor,
        {event.event_id: event},
        [altered],
        {(event.event_id, scene.observer_entity_id): grant},
        event_order={},
    )
    payload = result.observations[0].perceived_payload
    assert payload["claims"][0]["value"] is True
    assert "secret_state" not in payload


def test_duplicate_labels_keep_both_actions_and_their_own_masked_targets():
    scene, *_ = fixture_context()
    people = tuple(
        scene.perceived_entities[0].model_copy(update={"entity_id": uuid4()}) for _ in range(2)
    )
    scene = scene.model_copy(update={"perceived_entities": (*scene.perceived_entities, *people)})
    options = tuple(
        DecisionAction(
            action="Invite",
            command_type="tabletop.party.invite",
            parameters={"invitee_id": str(person.entity_id)},
        )
        for person in people
    )

    def mapping(actions):
        context = CharacterContext(
            scene=scene, observations=(), beliefs=(), memories=(), actions=actions
        )
        targets = context.situation()["action_targets"]
        assert len(targets) == len(set(targets.values())) == 2
        return {
            row.parameters["invitee_id"]: (row.action, targets[row.action])
            for row in context.actions
        }

    assert mapping(options) == mapping(options[::-1])


@pytest.mark.parametrize("missing", ["absent", "hidden", "unplaced"])
def test_unseen_creature_cannot_pick_a_route(missing):
    scene, *_ = fixture_context()
    body = scene.perceived_entities[0]
    update = {"knowledge_state": "REMEMBERED"} if missing == "hidden" else {"position": None}
    people = () if missing == "absent" else (body.model_copy(update=update),)
    context = CharacterContext(
        scene=scene.model_copy(update={"perceived_entities": people}),
        observations=(),
        beliefs=(),
        memories=(),
        actions=(DecisionAction(action="Step", command_type="tabletop.spatial.move"),),
    )
    result = creature_options(context, None, Creature(next_meal_check=60), None)
    assert [a.command_type for a in result.actions] == [PREFIX + "wait"]


def test_plain_receipt_cannot_pass_human_authorship_as_a_character_decision(monkeypatch, tmp_path):
    app = _app(monkeypatch, tmp_path)
    setup_creature(app)
    runner = app.extensions["character_runner"]
    (controller,) = runner.controllers.due()
    receipt = runner.decisions.decide(
        controller.scope, controller.executor_actor_id, controller.decision_key, controller
    )
    for origin in ("UNSPECIFIED", "HUMAN_INPUT", "POLICY_ADVICE"):
        forged = receipt.model_dump()
        forged["outcome"]["proposal"].update(decision_authorship="HUMAN", input_origin=origin)
        with pytest.raises(ValidationError, match="lineage"):
            type(receipt).model_validate(forged)
