"""Route preferences from perceived options, a pinned card, and human play."""

from __future__ import annotations

import re
import uuid
from math import hypot
from typing import Literal

from domains.tabletop.spatial.scene import PerceivedScene, SceneCoordinate

RouteApproach = Literal["NEGOTIATE", "WITHDRAW", "ENGAGE", "WALK_AWAY", "UNCLASSIFIED"]

_APPROACH_WORDS: dict[RouteApproach, frozenset[str]] = {
    "NEGOTIATE": frozenset(
        {
            "bargain",
            "deal",
            "diplomacy",
            "mediate",
            "negotiate",
            "negotiation",
            "peace",
            "peaceful",
            "talk",
            "terms",
            "truce",
        }
    ),
    "WITHDRAW": frozenset({"escape", "evacuate", "flee", "leave", "retreat", "safety", "withdraw"}),
    "ENGAGE": frozenset(
        {"attack", "confront", "defend", "discover", "explore", "fight", "investigate", "protect"}
    ),
    "WALK_AWAY": frozenset({"disengage", "ignore", "uninvolved", "walk away", "stay out"}),
}
_COMMON_WORDS = frozenset(
    {
        "about",
        "after",
        "from",
        "have",
        "only",
        "should",
        "that",
        "their",
        "them",
        "then",
        "there",
        "they",
        "this",
        "want",
        "when",
        "will",
        "with",
    }
)


def route_action_name(offer: int, choice: int) -> str:
    return f"Choose option {choice} for opportunity {offer}"


def departure_name(offer: int) -> str:
    return f"Walk away from opportunity {offer}"


def _tokens(text: str) -> frozenset[str]:
    return frozenset(re.findall(r"[^\W\d_]+", text.casefold()))


def _expresses(approach: RouteApproach, text: str, tokens: frozenset[str]) -> bool:
    words = _APPROACH_WORDS.get(approach, frozenset())
    return bool(words & tokens or any(" " in word and word in text.casefold() for word in words))


def route_approach(label: str) -> RouteApproach:
    tokens = _tokens(label)
    return next(
        (
            approach
            for approach in _APPROACH_WORDS
            if approach != "WALK_AWAY" and _expresses(approach, label, tokens)
        ),
        "UNCLASSIFIED",
    )


def authored_weight(label: str, approach: RouteApproach, identity_text: str) -> float:
    positive = re.sub(
        r"\b(?:never|not|refus(?:e|es|ed) to|avoid(?:s|ed)?)\s+"
        r".*?(?=[,.!?;]|\b(?:but|instead)\b|$)",
        "",
        identity_text.casefold(),
    )
    tokens = _tokens(positive)
    if approach == "WALK_AWAY":
        return 1.9 if _expresses(approach, positive, tokens) else 0.0
    overlap = {word for word in tokens & _tokens(label) - _COMMON_WORDS if len(word) >= 4}
    shared_approach = _expresses(approach, positive, tokens)
    return 1.5 * shared_approach + min(2, len(overlap)) * 0.2


def departure_distance(
    scene: PerceivedScene,
    informants: frozenset[uuid.UUID],
    origin: SceneCoordinate,
    dx: int,
    dy: int,
) -> float | None:
    return min(
        (
            hypot(row.position.x - origin.x - dx, row.position.y - origin.y - dy)
            for row in scene.perceived_entities
            if row.entity_id in informants and row.position is not None
        ),
        default=None,
    )
