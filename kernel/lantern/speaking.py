"""Non-queuing, audience-local speaking turns for a single live escort."""

from __future__ import annotations

import hashlib
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from threading import Condition, Event, Lock

from domains.tabletop.spatial.acoustics import duration as duration


@dataclass
class Turn:
    spoken: str = ""
    speaker: str = ""
    cut_in: bool = False
    occurrence: str | None = None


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

    def _finish(self, audience: set[str], turn: Turn) -> None:
        self.finished.update(dict.fromkeys(audience, self.clock() + duration(turn.spoken)))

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
                        self._finish(audience, turn)


@dataclass(frozen=True)
class Reading:
    """One committed line's local speaking interval. Never a permission to hear it."""

    speaker: str
    signature: bytes
    started: float
    until: float
    occurrence: str | None = None
    repeated: bool = False


@dataclass(frozen=True)
class History:
    audience: frozenset[str]
    at: float
    credit: int


class FairSpeakingTurns(SpeakingTurns):
    """Allow a recent loser to finish thinking. Never queue words or order players."""

    def __init__(self, clock: Callable[[], float] = time.monotonic, *, seed: str = "") -> None:
        super().__init__(clock)
        self.seed = seed
        self.bids: dict[str, tuple[set[str], float]] = {}
        self.counts: dict[str, int] = {}
        self.changed = Condition(self.lock)
        self.thinking: dict[str, tuple[set[str], float]] = {}
        self.history: dict[str, History] = {}
        self.readings: dict[str, Reading] = {}
        self.signatures: set[tuple[str, bytes]] = set()

    def _finish(self, audience: set[str], turn: Turn) -> None:
        now = self.clock()
        end = now + duration(turn.spoken)
        for key in audience:
            # A short interruption cannot truncate the first speaker's interval.
            self.finished[key] = max(end, self.finished.get(key, 0.0))
        if turn.speaker:
            key_digest = (turn.speaker, hashlib.sha256(turn.spoken.encode()).digest())
            # The live host has observer-local occurrence handles. If an
            # earlier identical phrase could be the source, do not guess.
            repeated = key_digest in self.signatures or len(self.signatures) >= 4096
            if not repeated:
                self.signatures.add(key_digest)
            reading = Reading(*key_digest, now, end, turn.occurrence, repeated)
            # Listeners may hear several people at once. Only the owner of a
            # voice can replace it. No other reader can silence a performer.
            self.readings["actor:" + turn.speaker] = reading

    def _matches(self, name: str, observed: float, reading: Reading) -> bool:
        speaker = "actor:" + reading.speaker
        own = "actor:" + name
        prior = self.readings.get(own)
        return (
            own != speaker
            and self.readings.get(speaker) is reading
            and reading.started <= observed < reading.until
            and own not in self.pending
            and (not prior or prior.until <= observed)
        )

    def opening(
        self, name: str, observed: float, speaker: str, heard: str, occurrence: str | None = None
    ) -> Reading | None:
        """Match an already heard line. No floor, clock or other speaker is sent to a model."""
        with self.lock:
            reading = self.readings.get("actor:" + speaker)
            if (
                reading
                and reading.speaker == speaker != name
                and (not reading.occurrence or reading.occurrence == occurrence)
                and (not occurrence or not reading.repeated or reading.occurrence == occurrence)
                and reading.signature == hashlib.sha256(heard.encode()).digest()
                and self._matches(name, observed, reading)
                and self.clock() < reading.until
            ):
                return reading
        return None

    def voicing(self, name: str, words: str, observed: float) -> bool:
        with self.lock:
            current = self.readings.get("actor:" + name)
            return bool(
                current
                and current.started <= observed < current.until
                and current.signature == hashlib.sha256(words.encode()).digest()
            )

    def forget(self, name: str) -> None:
        with self.changed:
            self.history.pop(name, None)
            self.readings.pop("actor:" + name, None)
            self.changed.notify_all()

    def _credit(self, name: str, audience: set[str]) -> int:
        note = self.history.get(name)
        if note and self.clock() - note.at < 35 and (note.audience & audience) - {"actor:" + name}:
            return note.credit
        return 0

    def _yield(self, name: str, audience: set[str]) -> None:
        credit = min(2, max(0, self._credit(name, audience)) + 1)
        self.history[name] = History(frozenset(audience), self.clock(), credit)

    def missed(self, name: str, audience: set[str]) -> None:
        with self.changed:
            self._yield(name, audience)
            self.changed.notify_all()

    @contextmanager
    def considering(self, name: str, audience: set[str], observed: float) -> Iterator[None]:
        """Only a controller currently considering speech can create a short grace period."""
        with self.changed:
            self.thinking[name] = (audience.copy(), observed)
        try:
            yield
        finally:
            with self.changed:
                self.thinking.pop(name, None)
                self.changed.notify_all()

    def _rank(self, name: str, audience: set[str]) -> tuple[int, bytes]:
        # The draw is independent of model, words and completion order.
        round_id = sum(self.counts.get(key, 0) for key in audience)
        nonce = f"{self.seed}|{round_id}|{name}"
        return self._credit(name, audience), hashlib.sha256(nonce.encode()).digest()

    def _admit(self, name: str, audience: set[str], observed: float, stop: Event) -> bool:
        # Only submitted speech can win. A still-thinking seat can delay a
        # lower-ranked bid briefly, but cannot take or reserve the floor.
        start = time.monotonic()
        deadline = start + 0.7
        for group, until in self.bids.values():
            if not group.isdisjoint(audience):
                deadline = min(deadline, until)
        if deadline <= start:
            return False
        self.bids[name] = audience, deadline
        self.changed.notify_all()
        try:
            while not stop.is_set() and not self._remaining(audience, observed):
                rank = self._rank(name, audience)
                if any(
                    other != name
                    and not group.isdisjoint(audience)
                    and self._rank(other, group) > rank
                    for other, (group, _) in self.bids.items()
                ):
                    return False
                left = deadline - time.monotonic()
                if left <= 0 or not any(
                    other != name
                    and other not in self.bids
                    and not group.isdisjoint(audience)
                    and not self._remaining(group, started)
                    and self._rank(other, group) > rank
                    for other, (group, started) in self.thinking.items()
                ):
                    return True
                self.changed.wait(min(left, 0.05))
            return False
        finally:
            del self.bids[name]
            self.thinking.pop(name, None)
            self.changed.notify_all()

    @contextmanager
    def compete(
        self,
        name: str,
        audience: set[str],
        observed: float,
        stop: Event,
        *,
        urgent: bool = False,
        interrupt: Reading | None = None,
        performance: bool = False,
    ) -> Iterator[Turn | None]:
        # No physical or audience reservation is held while collecting bids.
        participants = audience
        with self.changed:
            turn = None
            if not stop.is_set() and (
                not interrupt
                or (
                    "actor:" + interrupt.speaker in audience
                    and self._matches(name, observed, interrupt)
                )
            ):
                if interrupt:
                    if self.clock() < interrupt.until:
                        audience = {"actor:" + name}
                        turn = Turn(speaker=name, cut_in=True)
                    else:
                        # The selected line ended during deliberation. Compete
                        # normally, preserving every later speaker's boundary.
                        observed = interrupt.until
                if performance and not turn:
                    audience = {"actor:" + name}
                    prior = self.readings.get("actor:" + name)
                    if self.pending.isdisjoint(audience) and (not prior or prior.until <= observed):
                        turn = Turn(speaker=name)
                if (
                    not turn
                    and not self._remaining(audience, observed)
                    and (urgent or self._admit(name, audience, observed, stop))
                ):
                    turn = Turn(speaker=name)
            if turn:
                self.pending.update(audience)
            elif not stop.is_set():
                self._yield(name, audience)
            self.changed.notify_all()
        try:
            yield turn
        finally:
            if turn:
                with self.changed:
                    self.pending.difference_update(audience)
                    if turn.spoken:
                        if turn.cut_in and interrupt:
                            self._yield(interrupt.speaker, participants)
                        self._finish(audience, turn)
                        self.history[name] = History(frozenset(audience), self.clock(), -1)
                        for key in audience:
                            self.counts[key] = self.counts.get(key, 0) + 1
                    self.changed.notify_all()
