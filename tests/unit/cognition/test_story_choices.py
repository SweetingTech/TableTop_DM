from __future__ import annotations

import uuid

import pytest

from cognition.context import CharacterContext
from cognition.story_choices import authored_weight, route_approach
from domains.tabletop.campaign.story import CHOOSE, ChoiceView, StoryOffer
from domains.tabletop.character_actions import character_action_candidates
from kernel.contracts import BranchKind
from tests.unit.cognition.test_character_actions import _fixture

pytestmark = pytest.mark.unit


def test_a_negated_motive_does_not_raise_the_rejected_approach():
    assert authored_weight("", "WALK_AWAY", "I never walk away.") == 0
    assert authored_weight("Offer terms", "NEGOTIATE", "I refuse to negotiate.") == 0
    assert authored_weight("Offer terms", "NEGOTIATE", "I avoid a fight but offer terms.") > 0
    assert route_approach("Walk away with the mayor's blessing") != "WALK_AWAY"


def test_story_proposals_are_scoped_to_control_and_canonical_play():
    scene, actor = _fixture()
    informant = scene.perceived_entities[0].model_copy(
        update={
            "entity_id": uuid.uuid4(),
            "position": scene.perceived_entities[0].position.model_copy(update={"x": 1}),
        }
    )
    scene = scene.model_copy(update={"perceived_entities": (*scene.perceived_entities, informant)})
    offer = StoryOffer(
        scene_id="director-id",
        title="A closed pass",
        clue="The ferryman offers a way across.",
        choices=(ChoiceView(choice_id="secret-id", text="Take the ferry"),),
        informant_ids=(informant.entity_id,),
    )
    story_actions = character_action_candidates(
        scene, actor=actor, branch_kind=BranchKind.CANONICAL, story_offers=(offer,)
    )
    route, departure = story_actions[-2:]
    assert route.command_type == CHOOSE
    assert route.parameters == {"scene_id": "director-id", "choice_id": "secret-id"}
    assert departure.command_type == "tabletop.spatial.move"
    assert departure.parameters["dx"] == 1
    assert (
        len(story_actions)
        == len(character_action_candidates(scene, actor=actor, branch_kind=BranchKind.CANONICAL))
        + 2
    )
    context = CharacterContext(
        scene=scene,
        observations=(),
        beliefs=(),
        memories=(),
        actions=story_actions,
        story_offers=(offer,),
    )
    assert context.story_situation((departure,)) == [
        {
            "title": "A closed pass",
            "clue": "The ferryman offers a way across.",
            "choices": [],
            "walk_away": departure.action,
        }
    ]
    assert context.story_situation(()) == []
    assert "informant_ids" not in offer.model_dump()
    assert not any(
        action.command_type == CHOOSE
        for action in character_action_candidates(
            scene, actor=actor, branch_kind=BranchKind.TRIAL, story_offers=(offer,)
        )
    )
    inspector = actor.model_copy(update={"controlled_entity_ids": frozenset()})
    assert not character_action_candidates(
        scene, actor=inspector, branch_kind=BranchKind.CANONICAL, story_offers=(offer,)
    )
