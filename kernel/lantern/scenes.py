"""Short-lived ordering of overlapping host requests. The kernel still owns time and legality."""

from __future__ import annotations

import threading
from collections import Counter
from collections.abc import Iterator
from contextlib import contextmanager

from cognition.expedition import travel_choices, travel_context
from domains.tabletop.dialogue import unobstructed_range
from kernel.lantern.game import FOE
from kernel.lantern.shipment import key
from kernel.lantern.transport import Data


def resources(name: str, view: Data, action: str, voice: str = "normal") -> set[str]:
    """Use the private view to identify the interaction, never a party-wide turn."""
    ctx = travel_context(view)
    pos = ctx["position"]
    locks = {"actor:" + name}
    if ctx["danger"] or action.startswith(
        ("Try a basic melee", "Try an arcane bolt", "Take a defensive guard")
    ):
        locks.add("combat")
    if target := ctx["targets"].get(action):
        locks.add("actor:" + target)
    step = travel_choices(view).get(action, "")
    if step.startswith("Try to take one step "):
        dx, dy = {"north": (0, -1), "south": (0, 1), "east": (1, 0), "west": (-1, 0)}.get(
            step.split()[-1], (0, 0)
        )
        for x, y in ((pos["x"], pos["y"]), (pos["x"] + dx, pos["y"] + dy)):
            locks.add(f"tile:{pos.get('area')}:{x}:{y}:{pos.get('z', 0)}")
    elif action == "say":
        # Every voice is a broadcast. Nobody has invented a private
        # addressee from the text. Serialize intersecting conversations.
        radius = unobstructed_range(voice.upper())
        for row in ctx["nearby"]:
            gap = sum((row["position"].get(k, 0) - pos.get(k, 0)) ** 2 for k in ("x", "y", "z"))
            if gap <= radius**2:
                locks.add("actor:" + row["name"])
    elif action.startswith("Escort · "):
        locks.add("convoy")
        if "Strike" in action:
            locks.add("combat")
    elif action == key("ask"):
        locks.add("actor:" + FOE)
    elif action.startswith("Shipment · ") and action != key("volunteer"):
        locks.add("cargo")
        if action in (key("deliver"), key("settle")):
            locks.add("actor:Mira")
    elif action.startswith(("Accept quest ", "Claim quest ")):
        locks.add("quest:" + action.split(" ", 2)[-1])
    elif "party" in action or "Invite nearby" in action:
        locks.add("party")
    return locks


class Interactions:
    """FIFO only for shared resources. No locks held across unrelated I/O or reasoning."""

    def __init__(self) -> None:
        self.changed = threading.Condition()
        self.exchanges: set[str] = set()
        self.considering: Counter[str] = Counter()
        self.waiting: list[tuple[object, set[str]]] = []
        self.version = 0
        self.last: dict[str, int] = {}
        self.spoken: dict[str, int] = {}

    def snapshot(self) -> int:
        with self.changed:
            return self.version

    def changed_since(self, keys: set[str], since: int) -> bool:
        """A hint for speculative reads only. Never authorizes an action."""
        with self.changed:
            return any(self.last.get(k, 0) > since for k in keys)

    @property
    def talking(self) -> set[str]:
        """All current audiences, including seats still choosing an action."""
        with self.changed:
            return self.exchanges.union(self.considering)

    def spoke(self, audience: set[str]) -> None:
        """Invalidate overlapping drafts without distributing words or granting hearing."""
        with self.changed:
            self.version += 1
            for name in audience:
                self.spoken[name] = self.version

    def speech_since(self, name: str, since: int) -> bool:
        with self.changed:
            return self.spoken.get(name, 0) > since

    @contextmanager
    def discussion(
        self,
        audience: set[str],
        stop: threading.Event,
        *,
        optional: bool = False,
        mixed: bool = False,
        limit: int | None = None,
    ) -> Iterator[str]:
        """Only a dedicated conversation holds the floor during deliberation.

        Several players can weigh speech alongside actions. Their chosen
        broadcasts still serialize at reserve() and require a current view.
        """

        def available() -> bool:
            return self.exchanges.isdisjoint(audience) and (
                not mixed
                or limit is None
                or all(self.considering[name] < limit for name in audience)
            )

        with self.changed:
            if available():
                if mixed:
                    self.considering.update(audience)
                else:
                    self.exchanges.update(audience)
                state = "ready"
            elif optional:
                # A player with ordinary actions can keep thinking and acting
                # while someone nearby drafts speech. No discussion is consumed.
                state = "occupied"
            else:
                released = self.changed.wait_for(lambda: stop.is_set() or available(), timeout=4)
                state = "refresh" if released else "busy"
        try:
            yield state
        finally:
            if state == "ready" and audience:
                with self.changed:
                    if mixed:
                        for name in audience:
                            self.considering[name] -= 1
                            if not self.considering[name]:
                                del self.considering[name]
                    else:
                        self.exchanges.difference_update(audience)
                    self.changed.notify_all()

    @contextmanager
    def reserve(self, keys: set[str], since: int) -> Iterator[bool]:
        ticket = (object(), keys)
        with self.changed:
            self.waiting.append(ticket)
            self.changed.wait_for(
                lambda: all(
                    keys.isdisjoint(other)
                    for _, other in self.waiting[: self.waiting.index(ticket)]
                )
            )
            changed = any(self.last.get(k, 0) > since for k in keys)
        try:
            yield changed
        finally:
            with self.changed:
                self.version += 1
                for k in keys:
                    self.last[k] = self.version
                self.waiting.remove(ticket)
                self.changed.notify_all()
