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
