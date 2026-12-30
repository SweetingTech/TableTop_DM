"""Non-queuing, audience-local speaking turns for a single live escort."""

from __future__ import annotations

import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from threading import Lock


def duration(words: str) -> float:
    """Bound the reading interval. Keep the live map's word reveal on the same scale."""
    return min(4.0, max(1.2, len(words.split()) * 0.22))


@dataclass
class Turn:
    spoken: str = ""


class SpeakingTurns:
    """No waiting list. A loser needs an observation made after the winner finishes."""

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self.clock = clock
        self.lock = Lock()
        self.pending: set[str] = set()
        self.finished: dict[str, float] = {}

    def _remaining(self, audience: set[str], observed: float) -> float:
        if not audience.isdisjoint(self.pending):
            return 0.25
        end = max((self.finished.get(k, 0.0) for k in audience), default=0.0)
        if observed < end:
            return max(0.05, end - self.clock())
        return 0.0

    def remaining(self, audience: set[str], observed: float) -> float:
        with self.lock:
            return self._remaining(audience, observed)

    @contextmanager
    def claim(self, audience: set[str], observed: float) -> Iterator[Turn | None]:
        # Check and claim atomically. No lock is held during network or kernel work.
        with self.lock:
            turn = None if self._remaining(audience, observed) else Turn()
            if turn:
                self.pending.update(audience)
        try:
            yield turn
        finally:
            if turn:
                with self.lock:
                    self.pending.difference_update(audience)
                    if turn.spoken:
                        end = self.clock() + duration(turn.spoken)
                        self.finished.update(dict.fromkeys(audience, end))
