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
    view: Data,
    seat: Data,
    action: str,
    words: str,
    *,
    exploring: bool,
    selected_next: str | None = None,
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
        # The generic operation may attach a route to declarative speech.
        # Hosted outings schedule their own follow-up after the receipt.
        payload = operation(view, "say", words)
        payload.pop("destination", None)
        if exploring and (route := commitment(view, words)) and selected_next in (None, route):
            payload["destination"] = route.removeprefix("GO ")
        return payload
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
    seat.get("working", {}).pop("unconfirmed_trip", None)
    seat.get("working", {}).pop("heading_check", None)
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


def _recheck_trip(seat: Data, words: str) -> None:
    """Keep the speaker's own words for reflection. Never carry the suspect action."""
    seat.setdefault("working", {})["unconfirmed_trip"] = words
    seat.pop("travelling", None)
    seat.pop("act_next", None)


def retain_follow_up(seat: Data, view: Data, context: Data, words: str) -> None:
    """Called only after an exact speech receipt. Never interpret third-party prose."""
    choice = context.get("selected_next")
    if not choice or choice not in context.get("possible_next_actions", ()):
        return
    current = travel_context(view)
    if choice not in travel_choices(view) or current["danger"]:
        return
    declared = commitment(view, words)
    # An unrecognized line (including a group suggestion or an unseen place)
    # gives no evidence that the player intended this particular journey.
    if choice.startswith("GO ") and declared != choice:
        _recheck_trip(seat, words)
        return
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
        speech_revision=view.get("speech_revision"),
        words=words,
        heard=[line for line in current["heard"] if line.get("speaker") != context["name"]],
    )


def track_promise(seat: Data, oil: Data, turn: int) -> None:
    """Number only promises backed by a confirmed speech receipt."""
    plan = seat["follow_up"]
    seat["promise_serial"] = seat.get("promise_serial", 0) + 1
    plan.update(serial=seat["promise_serial"], offered=turn)
    oil["promised"] = oil.get("promised", 0) + 1


def resolve_promise(seat: Data, oil: Data, turn: int, outcome: str) -> None:
    """Keep a bounded private record. Never retain RPC tokens or dialogue in the audit."""
    plan = seat.pop("reviewing", None)
    if not plan:
        return
    goal = plan.get("goal")
    record = dict(
        serial=plan.get("serial"),
        offered=plan.get("offered"),
        resolved=turn,
        action="GO " + goal["name"] if goal else plan.get("choice", "unknown"),
        reason=plan.get("reason"),
        outcome=outcome,
    )
    seat["promise_history"] = [*seat.get("promise_history", ()), record][-64:]
    key = "promise_" + outcome
    oil[key] = oil.get(key, 0) + 1
    if outcome in ("direct", "reselected"):
        oil["fulfilled"] = oil.get("fulfilled", 0) + 1


def reconsider(
    seat: Data, view: Data, context: Data, choices: list[str], *, outing: Data | None = None
) -> str | None:
    """Automatic authority lasts one observation. A reminder can survive a failed turn."""
    plan = seat.pop("follow_up", None)
    first = bool(plan)
    if outing is not None:
        if plan:
            seat["reviewing"] = plan
        else:
            plan = seat.get("reviewing")
    if not plan:
        return None

    def retire(reason: str) -> None:
        if outing is not None:
            resolve_promise(seat, outing["oil"], outing["turn"], reason)

    ctx = travel_context(view)
    if view["scene"]["identity"]["name"] != plan["name"]:
        retire("identity_changed")
        return None
    escort = view["scene"].get("escort") or {}
    if (plan.get("escort_stage"), plan.get("mustering")) != (
        escort.get("stage"),
        escort.get("mustering"),
    ):
        retire("leg_changed")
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
            retire("route_changed")
            return None
        choice = matches[0]
        # Recheck older checkpoints too. A route number can now mean another
        # landmark, so compare against the rebound choice on this observation.
        if commitment(view, plan.get("words", "")) != choice:
            _recheck_trip(seat, plan.get("words", ""))
            context["unconfirmed_trip"] = plan.get("words", "")
            retire("unconfirmed_destination")
            return None
    if choice not in choices or choice not in travel_choices(view):
        retire("unavailable")
        return None
    context["prior_promise"] = plan["words"]
    context["available_promise"] = choice
    context["reconsider"] = "Check your earlier plan against the situation now. You can change it."
    # Our own receipt may have displaced older speech from the bounded window.
    others = [line for line in ctx["heard"] if line.get("speaker") != plan["name"]]
    if not first:
        plan.setdefault("reason", "interrupted")
    elif ctx["danger"] or any(
        k.startswith(("Try a basic melee", "Try an arcane bolt", "Take a defensive"))
        for k in view["actions"]
    ):
        plan["reason"] = "danger"
    elif ctx["position"] != plan["position"] or ctx["health"] != plan["health"]:
        plan["reason"] = "condition"
    elif others and others != plan["heard"][-len(others) :]:
        plan["reason"] = "conversation"
    elif (
        ctx["heard"]
        and ctx["heard"][-1].get("speaker") != plan["name"]
        and view.get("speech_revision") != plan.get("speech_revision")
    ):
        # The speaker's own announcement is expected. Another occurrence
        # of the very same warning from a companion is new information.
        plan["reason"] = "conversation"
    elif choice.startswith("GO ") and (
        context.get("job", {}).get("at_gathering")
        or context.get("journey_memory", {}).get("stage") == "closed"
    ):
        # An earlier promise is still visible. The player must decide whether
        # to begin a new trip after reaching the meeting or entering closing.
        plan["reason"] = "arrival"
    elif (
        choice.startswith("GO ")
        and "responsibility" in context
        and context.get("escort_distance", 3) >= 2
    ):
        plan["reason"] = "spacing"
    else:
        return choice
    return None
