"""Host-side A2A travelling companions. One observation and one actor per decision."""

from __future__ import annotations

import re
from typing import Any

from cognition.dialogue_generation import fiction
from domains.tabletop.spatial import MoveResult

Menu = dict[str, Any]
MOVE = "Try to take one step "
PARTY_ACTIONS = (
    "Form a travelling party",
    "Invite nearby traveller",
    "Accept party invitation",
    "Decline party invitation",
    "Set party plan ",
    "Agree to follow party plan ",
    "Stop following party plan ",
)


def travel_choices(view: Menu) -> dict[str, str]:
    """Short labels for a model. Keep every step it can attempt on its own."""
    actions = view["actions"]
    choices = {
        "MOVE " + action.removeprefix(MOVE): action for action in actions if action.startswith(MOVE)
    }
    for route in view["scene"].get("destinations", []):
        for step in route["steps"]:
            if step in actions:
                choices["GO " + route["key"]] = step
                break
    for action in actions:
        if action.startswith(
            (
                "Try a basic melee",
                "Take a defensive guard",
                "Try an arcane bolt",
                "Try to mend",
                *PARTY_ACTIONS,
                "Accept quest ",
                "Claim quest ",
                "Shipment · ",
                "Escort · ",
            )
        ):
            choices[action] = action
    for offer in view["scene"].get("story_opportunities", []):
        for action in [*(choice["action"] for choice in offer["choices"]), offer.get("walk_away")]:
            if action and action in actions:
                choices[action] = action
    return choices


def travel_context(view: Menu) -> dict:
    """Never combine another actor's feed, a narrator's caption or a secret with this view."""
    scene = view["scene"]
    own = next(row for row in scene["surroundings"] if row["reference"] == "self")
    position = own["position"]
    routes = scene.get("destinations", [])
    choices = travel_choices(view)
    names = {r["reference"]: r.get("name") or "Unknown" for r in scene["surroundings"]}
    return {
        "position": position,
        "health": {k: scene["sheet"][k] for k in ("hp", "max_hp") if k in scene.get("sheet", {})},
        "targets": {
            label: names.get(reference, "Unknown")
            for label, reference in scene.get("action_targets", {}).items()
            if label in choices
        },
        "current_trip": next((r["name"] for r in routes if r["continuing"]), None),
        "danger": scene.get("travel_interrupted", False),
        "witnessed_attacks_on_companions": scene.get("threats_to_companions", []),
        "invitations": scene.get("party_invitations", []),
        "parties": scene.get("party_plans", []),
        "here": [r["name"] for r in routes if r["here"]],
        "places": [
            {"action": "GO " + r["key"], "name": r["name"], "x": r["x"], "y": r["y"]}
            for r in routes
            if "GO " + r["key"] in choices
        ],
        "nearby": [
            {
                "name": row["name"],
                "position": row["position"],
                **(
                    {"unavailable": True}
                    if row.get("landmark")
                    or row.get("status") not in (None, "ACTIVE")
                    or (row.get("health") is not None and row["health"] <= 0)
                    else {}
                ),
            }
            for row in scene["surroundings"]
            if row["reference"] != "self"
            and row.get("name")
            and row.get("position", {}).get("area") == position["area"]
            and not any(
                row["name"] == r["name"]
                and row["position"]["x"] == r["x"]
                and row["position"]["y"] == r["y"]
                for r in routes
            )
        ],
        "heard": scene.get("heard_speech", [])[-8:],
        "opportunities": scene.get("story_opportunities", []),
        "your_tasks": [
            task for task in own.get("quests", []) if task["status"] in ("ACTIVE", "READY")
        ],
        "nearby_offers": [
            {"from": row.get("name"), **offer}
            for row in scene["surroundings"]
            for offer in row.get("quest_offers", [])
        ][:16],
    }


def after_rejection(view: Menu, failed_steps: set[str]) -> Menu:
    """Narrow a refreshed view for one seat at the same origin, without changing its turn."""
    if not failed_steps:
        return view
    scene = view["scene"]
    places = [
        {**r, "steps": [step for step in r["steps"] if step not in failed_steps]}
        for r in scene.get("destinations", [])
    ]
    return {
        **view,
        "scene": {**scene, "destinations": places},
        "actions": [a for a in view["actions"] if a not in failed_steps],
    }


def continuing(view: Menu) -> str | None:
    """A host may follow a chosen route, relinquishing control on danger or interruption."""
    if view["scene"].get("travel_interrupted") or any(
        a.startswith(("Try a basic melee", "Take a defensive guard", "Try an arcane bolt"))
        for a in view["actions"]
    ):
        return None
    for route in view["scene"].get("destinations", []):
        if route["continuing"] and route["steps"]:
            return "GO " + route["key"]
    return None


def declared_destination(view: Menu, words: str) -> str | None:
    """Recognize only an unambiguous first-person commitment by this decision's author.

    Never call this on heard speech. Questions, reported speech, instructions,
    conditions, denials and duplicate place names need an explicit choice.
    """
    match = re.fullmatch(
        r"i(?:'ll| will) (?:go|walk|head|travel|run) to (?:the )?([^.!?,;]+)[.!]?",
        words.strip().casefold().replace("’", "'"),
    )
    if not match:
        return None
    routes = [
        r
        for r in view["scene"].get("destinations", [])
        if r["name"].casefold().removeprefix("the ") == match[1].removeprefix("the ")
    ]
    if len(routes) == 1 and routes[0]["steps"]:
        return "GO " + routes[0]["key"]
    return None


def operation(view: Menu, choice: str, words: str = "") -> dict[str, str]:
    """An announcement spends a speech turn. Reconfirming GO takes a step, even in danger."""
    choices = travel_choices(view)
    result = {"op": "act", "turn": view["turn"]}
    explicit_trip = choice.startswith("GO ")
    if choice == "say":
        if not words:
            raise ValueError("missing speech")
        choice = declared_destination(view, words) or choice
    if choice != "say" and choice not in choices:
        raise ValueError("unknown choice")
    if choice.startswith("GO "):
        result["destination"] = choice.removeprefix("GO ")
        # An interruption needs a fresh decision. When the actor explicitly
        # reselects the same trip, don't loop on decorative announcements.
        # A deliberate speech choice never turns into physical movement.
        if explicit_trip and any(
            r["key"] == result["destination"] and r["continuing"]
            for r in view["scene"]["destinations"]
        ):
            return {**result, "action": choices[choice]}
    if words:
        intent = "ask" if "?" in words else "greet"
        action = f"Say {intent} in a normal voice"
        if (
            (choice != "say" and "destination" not in result)
            or action not in view["speech_actions"]
            or not words.strip()
            or not words.isprintable()
            or fiction(words) != words
        ):
            raise ValueError("invalid speech")
        return {**result, "action": action, "text": words}
    return {**result, "action": choices[choice]}


def movement_narration(
    *,
    accepted: bool,
    command_type: str,
    result: dict,
    name: str,
    markers: dict[tuple[str, int, int, int], str],
    level: int | None = None,
) -> str | None:
    """Host feed only. Markers are fixed sites from the map at the time of the step."""
    if not accepted or command_type != "tabletop.spatial.move":
        return None
    movement = MoveResult.model_validate(result)
    start, end = movement.origin, movement.destination
    direction = {(1, 0): "east", (-1, 0): "west", (0, 1): "south", (0, -1): "north"}.get(
        (end.x - start.x, end.y - start.y)
    )
    if not direction:
        return None
    place = markers.get((str(movement.zone_id), end.x, end.y, level)) if level is not None else None
    arrival = f" and reaches {place}" if place else ""
    return f"{name} steps {direction}{arrival}."
