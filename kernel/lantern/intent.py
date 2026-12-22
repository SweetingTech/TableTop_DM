"""Bounded, seat-local conversation history and travel commitments for the outing."""

from __future__ import annotations

import re

from cognition.expedition import declared_destination, operation, travel_choices, travel_context
from kernel.lantern.transport import Data


def _words(line: str) -> str:
    contractions = (
        line.casefold()
        .replace("’", "'")
        .replace("i'll", "i will")
        .replace("let's", "let us")
        .replace("i'm", "i am")
    )
    return " ".join(re.findall(r"\w+", contractions))


def repeated(words: str, lines: list[str]) -> bool:
    sentence = _words(words)
    tokens = set(sentence.split())
    for line in lines:
        previous = _words(line)
        if sentence == previous:
            return True
        prior = set(previous.split())
        if len(tokens & prior) >= 5 and len(tokens & prior) >= 0.8 * len(tokens | prior):
            return True
    return False


def commitment(view: Data, words: str) -> str | None:
    """Match only the speaking actor's own complete, unconditional declaration."""
    route = declared_destination(view, words)
    if not route:
        match = re.fullmatch(
            r"(?:i(?:'ll| will) (?:check|visit|investigate|search|scout|inspect|seek passage at)"
            r"|i(?:'m| am) (?:heading|going|walking) to) ([^.!?,;]+)[.!]?",
            words.strip().casefold().replace("’", "'"),
        )
        if match:
            route = declared_destination(view, f"I will go to {match[1]}.")
    return route if route and route in travel_choices(view) else None


def player_operation(
    view: Data, seat: Data, action: str, words: str, *, exploring: bool
) -> dict[str, str] | None:
    """An explicit GO is sufficient to walk, but only matching words can announce it."""
    if action == "WAIT":
        return None
    # Compare only against this seat's history and directly perceived conversation.
    # Short replies such as "Yes" may legitimately agree with another speaker.
    heard = view["scene"].get("heard_speech", [])[-8:]
    recent = [
        *seat.get("recent_lines", []),
        *(line["text"] for line in heard if len(line["text"].split()) >= 4),
    ]
    if action == "say":
        if repeated(words, recent):
            seat["act_next"] = True
            return None
        if exploring and (route := commitment(view, words)):
            # A deliberate speech turn must not turn into movement even on a
            # previously interrupted trip. Bind only this observation's key.
            return {**operation(view, "say", words), "destination": route.removeprefix("GO ")}
    elif action.startswith("GO "):
        if not (
            exploring
            and words
            and not seat.get("act_next")
            and "Say greet in a normal voice" in view["speech_actions"]
            and not repeated(words, recent)
            and commitment(view, words) == action
        ):
            words = ""
    return operation(view, action, words)


def remember(seat: Data, payload: Data) -> None:
    """Update only after this seat's matching turn was accepted."""
    if words := payload.get("text"):
        seat["recent_lines"] = [*seat.get("recent_lines", []), words][-5:]
        seat["act_next"] = True
    else:
        seat.pop("act_next", None)


def offer_follow_up(context: Data, choices: list[str]) -> None:
    """A speaker can optionally commit its own next noncombat action."""
    if "say" in choices and not context.get("danger"):
        context["possible_next_actions"] = [
            action
            for action in choices
            if action.startswith(
                ("Shipment · ", "Escort · ", "GO ", "Accept quest ", "Claim quest ")
            )
            and not action.startswith("Escort · Strike")
        ]


def retain_follow_up(seat: Data, view: Data, context: Data, words: str) -> None:
    """Called only after an exact speech receipt. Never interpret third-party prose."""
    choice = context.get("selected_next")
    if not choice or choice not in context.get("possible_next_actions", ()):
        return
    current = travel_context(view)
    if choice not in travel_choices(view) or current["danger"]:
        return
    declared = commitment(view, words)
    if declared and declared != choice:
        return
    goal = next((r for r in current["places"] if r["action"] == choice), None)
    seat["follow_up"] = dict(
        choice=choice,
        escort_stage=view["scene"].get("escort", {}).get("stage"),
        mustering=view["scene"].get("escort", {}).get("mustering"),
        goal=goal,
        name=view["scene"]["identity"]["name"],
        position=current["position"],
        health=current["health"],
        words=words,
        heard=[line for line in current["heard"] if line.get("speaker") != context["name"]],
    )


def reconsider(seat: Data, view: Data, context: Data, choices: list[str]) -> str | None:
    """One shot, on a new private menu. An old route token is never reused."""
    plan = seat.pop("follow_up", None)
    if not plan:
        return None
    ctx = travel_context(view)
    if view["scene"]["identity"]["name"] != plan["name"]:
        return None
    if escort := view["scene"].get("escort"):
        if (plan.get("escort_stage"), plan.get("mustering")) != (
            escort.get("stage"),
            escort.get("mustering"),
        ):
            # A promise belongs to the situation in which the player made it.
            return None
    context["prior_promise"] = plan["words"]
    context["reconsider"] = "The situation changed. Reconsider your promise or change course."
    if (
        ctx["danger"]
        or ctx["position"] != plan["position"]
        or ctx["health"] != plan["health"]
        or any(
            k.startswith(("Try a basic melee", "Try an arcane bolt", "Take a defensive"))
            for k in view["actions"]
        )
    ):
        return None
    # Our own receipt may have displaced older speech from the bounded window.
    others = [line for line in ctx["heard"] if line.get("speaker") != plan["name"]]
    if others and others != plan["heard"][-len(others) :]:
        return None
    choice = plan["choice"]
    if choice.startswith("GO "):
        goal = plan["goal"]
        matches = [
            place["action"]
            for place in ctx["places"]
            if goal and all(place[k] == goal[k] for k in ("name", "x", "y"))
        ]
        if len(matches) != 1:
            return None
        choice = matches[0]
    if choice not in choices or choice not in travel_choices(view):
        return None
    return choice
