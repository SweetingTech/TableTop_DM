"""Bounded, seat-local conversation history and travel commitments for the outing."""

from __future__ import annotations

import re

from cognition.expedition import declared_destination, operation, travel_choices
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
