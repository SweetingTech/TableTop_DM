import uuid

import pytest

from cognition.expedition import (
    after_rejection,
    continuing,
    declared_destination,
    movement_narration,
    operation,
    travel_choices,
    travel_context,
)

pytestmark = pytest.mark.unit
EAST = "Try to take one step east"


def menu():
    return {
        "turn": "a" * 64,
        "actions": [EAST],
        "speech_actions": [],
        "scene": {
            "destinations": [
                {
                    "name": "Quay",
                    "key": "route-1",
                    "x": 5,
                    "y": 0,
                    "steps": [EAST],
                    "here": False,
                    "continuing": True,
                }
            ],
            "surroundings": [
                {"name": "A", "reference": "self", "position": {"area": "area-1", "x": 4, "y": 0}},
                {"name": "A", "reference": "subject-1", "position": {"area": "area-2", "x": 1}},
            ],
            "heard_speech": [{"speaker": "B", "text": "I'll go to the quay."}],
            "identity": {"secrets": ["private"]},
        },
    }


def test_solo_travel_uses_only_own_current_perception():
    view = menu()
    context = travel_context(view)
    assert context["nearby"] == [] and context["position"]["x"] == 4
    assert "private" not in str(context)
    assert travel_choices(view) == {"GO route-1": EAST, "MOVE east": EAST}
    assert continuing(view) == "GO route-1"
    assert operation(view, "GO route-1") == {
        "turn": view["turn"],
        "op": "act",
        "action": EAST,
        "destination": "route-1",
    }
    assert "destination" not in operation(view, "MOVE east")
    with pytest.raises(ValueError):
        operation(view, "say", "I will go to the quay.")
    view["actions"].append("Take a defensive guard")
    assert continuing(view) is None
    view["scene"]["destinations"] = []
    with pytest.raises(ValueError):
        operation(view, "GO route-1")


def test_rejected_step_changes_route_or_yields_for_a_new_decision():
    view = menu()
    assert continuing(after_rejection(view, {EAST})) is None
    north = "Try to take one step north"
    view["scene"]["destinations"][0]["steps"].append(north)
    view["actions"].append(north)
    alternate = after_rejection(view, {EAST})
    assert operation(alternate, "GO route-1")["action"] == north
    view["scene"]["travel_interrupted"] = True
    assert continuing(view) is None


def test_announcement_is_a_separate_choice_not_a_move():
    view = menu()
    view["speech_actions"] = ["Say greet in a normal voice"]
    op = operation(view, "say", "I’ll walk to the Quay.")
    assert op["destination"] == "route-1"
    assert op["action"] == view["speech_actions"][0]
    assert "destination" not in operation(view, "say", "Go to the quay.")
    for words in (
        "I'll go to the quay?",
        "If you leave, I'll go to the quay.",
        "I will go to the quay tomorrow.",
        "I won't go to the quay.",
        "He said I'll go to the quay.",
    ):
        assert declared_destination(view, words) is None
    view["scene"]["destinations"] *= 2
    assert declared_destination(view, "I'll go to the quay.") is None


def test_threat_requires_fresh_choice_but_does_not_trap_a_retreat_in_speech():
    view = menu()
    scene = view["scene"]
    scene["sheet"] = {"hp": 12, "max_hp": 13, "unrelated": "private"}
    scene["travel_interrupted"] = True
    scene["action_targets"] = {"Take a defensive guard": "not-visible"}
    view["actions"].append("Take a defensive guard")
    view["speech_actions"] = ["Say greet in a normal voice"]
    assert continuing(view) is None
    context = travel_context(view)
    assert context["health"] == {"hp": 12, "max_hp": 13}
    assert context["targets"] == {"Take a defensive guard": "Unknown"}
    assert context["current_trip"] == "Quay"
    assert operation(view, "Take a defensive guard")["action"] == "Take a defensive guard"
    assert operation(view, "say", "I'll go to the quay.")["action"] == view["speech_actions"][0]
    trip = operation(view, "GO route-1", "Let's move.")
    assert trip["action"] == EAST and "text" not in trip
    scene["destinations"][0]["continuing"] = False
    assert operation(view, "GO route-1", "Let's move.")["action"] == view["speech_actions"][0]


def test_factual_narration_requires_committed_movement_at_that_place():
    result = {
        "entity_id": str(uuid.uuid4()),
        "origin": {"x": 4, "y": 0},
        "destination": {"x": 5, "y": 0},
        "zone_id": "east",
    }
    args = {"name": "Ada", "markers": {("east", 5, 0, 0): "the quay"}, "result": result, "level": 0}
    move = "tabletop.spatial.move"
    assert movement_narration(accepted=False, command_type=move, **args) is None
    assert movement_narration(accepted=True, command_type="tabletop.dialogue.speak", **args) is None
    assert (
        movement_narration(accepted=True, command_type=move, **args)
        == "Ada steps east and reaches the quay."
    )
    args["level"] = 1
    assert movement_narration(accepted=True, command_type=move, **args) == "Ada steps east."
    result["zone_id"] = "west"
    assert movement_narration(accepted=True, command_type=move, **args) == "Ada steps east."
