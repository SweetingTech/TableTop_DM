"""A reversible presentation of this observation's authorized routes for a hosted player."""

from __future__ import annotations

import re
from collections import Counter

from kernel.lantern.transport import Data


def bearing(origin: Data, place: Data) -> list[str]:
    """Cardinal components of the displacement, independent of traversability."""
    dx, dy = place["x"] - origin["x"], place["y"] - origin["y"]
    axes = []
    if dy:
        axes.append("south" if dy > 0 else "north")
    if dx:
        axes.append("east" if dx > 0 else "west")
    return axes


def recheck_heading(view: Data, seat: Data, words: str) -> bool:
    """Offer one private second look at a direct, personal compass claim.

    Never infer a target for movement. Reports, questions, indirect travel
    and unknown or ambiguous names have no reliable contradiction to check.
    """
    match = re.fullmatch(
        r"(?:i(?:'ll| will) (?:head|go|walk|run|travel|ride)"
        r"|i(?:'m| am) (?:heading|going|walking|running|travelling|traveling|riding))"
        r" (north|south|east|west)(?:wards?)? (?:to|towards?|for) ([^.!?;,]+)[.!]?",
        words.strip().casefold().replace("’", "'"),
    )
    if not match:
        return False
    direction, name = match.groups()
    rows = [
        p
        for p in view["scene"].get("destinations", [])
        if p["name"].casefold().replace("’", "'").removeprefix("the ") == name.removeprefix("the ")
    ]
    if len(rows) != 1:
        return False
    origin = next(p["position"] for p in view["scene"]["surroundings"] if p["reference"] == "self")
    row = rows[0]
    axes = bearing(origin, row)
    if not axes or direction in axes:
        return False
    check = dict(
        origin=origin,
        place=row["name"],
        target=[row["x"], row["y"]],
        claimed=direction,
        actual=axes,
    )
    working = seat.setdefault("working", {})
    if working.get("heading_check") == check:
        # The speaker saw the discrepancy and may intentionally say it anyway.
        return False
    working["heading_check"] = check
    seat.pop("travelling", None)
    return True


def named_menu(scene: Data, actions: list[str]) -> tuple[Data, list[str], dict[str, str]]:
    """Use names at the model boundary. Keep the original keys for dispatch and receipts.

    Only rewrite structured action fields. In particular, never translate words heard
    from someone else, even when they happen to contain an action label.
    """
    places = scene.get("places", [])
    if not places:
        return scene, actions, {}
    counts = Counter(p["name"].casefold() for p in places)
    labels: dict[str, str] = {}
    used: set[str] = set()
    for p in places:
        label = "GO " + p["name"]
        if counts[p["name"].casefold()] > 1:
            label += f" ({p['x']}, {p['y']})"
        if label.casefold() in used:
            # Even identified places can share a tile. Keep both choices distinct.
            suffix = 2
            while f"{label} [{suffix}]".casefold() in used:
                suffix += 1
            label += f" [{suffix}]"
        labels[p["action"]] = label
        used.add(label.casefold())

    def translate(action: str) -> str:
        return labels.get(action, action)

    shown = dict(scene)
    shown["places"] = [dict(p, action=translate(p["action"])) for p in places]
    if scene.get("position"):
        for place in shown["places"]:
            place["bearing"] = bearing(scene["position"], place)
    for key in ("suggested_route", "available_promise"):
        if scene.get(key):
            shown[key] = translate(scene[key])
    if "possible_next_actions" in scene:
        shown["possible_next_actions"] = [translate(a) for a in scene["possible_next_actions"]]
    return shown, [translate(a) for a in actions], {v: k for k, v in labels.items()}
