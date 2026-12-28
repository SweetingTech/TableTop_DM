"""Availability of independently scheduled activities. No authority to submit a command."""

from dataclasses import dataclass


@dataclass(frozen=True)
class ActivityWindow:
    """Controller suspension blocks both channels. A busy body only blocks physical work."""

    controlled: bool
    recovering: bool

    @property
    def physical(self) -> bool:
        return self.controlled and not self.recovering

    def eligible(self, *, voice_work: bool) -> bool:
        return self.physical or (self.controlled and voice_work)


@dataclass(frozen=True)
class Formation:
    """One volunteer following a known companion, never a command to the companion."""

    anchor: str
    area: str
    level: int
    leg: str
    heard_through: str | None

    def next_step(
        self, origin: tuple[int, int], target: tuple[int, int], options: list[str]
    ) -> str | None:
        dx, dy = target[0] - origin[0], target[1] - origin[1]
        if abs(dx) + abs(dy) <= 1:
            return None
        # Return the decision when a fork needs a real choice.
        closer = [
            name
            for name, x, y in (
                ("MOVE east", 1, 0),
                ("MOVE west", -1, 0),
                ("MOVE north", 0, -1),
                ("MOVE south", 0, 1),
            )
            if name in options and abs(dx - x) + abs(dy - y) < abs(dx) + abs(dy)
        ]
        return closer[0] if len(closer) == 1 else None
