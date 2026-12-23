"""A reversible presentation of this observation's authorized routes for a hosted player."""

from __future__ import annotations

from collections import Counter

from kernel.lantern.transport import Data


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
    for key in ("suggested_route", "available_promise"):
        if scene.get(key):
            shown[key] = translate(scene[key])
    if "possible_next_actions" in scene:
        shown["possible_next_actions"] = [translate(a) for a in scene["possible_next_actions"]]
    return shown, [translate(a) for a in actions], {v: k for k, v in labels.items()}
