"""Single-owner activity scheduling. Signals are hints, never authority to act."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass

from cognition.activities import ActivityWindow


@dataclass(frozen=True)
class DispatchPlan:
    ready: tuple[str, ...]
    deadline: float


class ActivityScheduler:
    """Time and grants come from the host or the deterministic lab."""

    def __init__(self, names: Iterable[str], counters: dict[str, int], through: int = 0):
        self.due = dict.fromkeys(names, 0.0)
        self.through = through
        self.counters = counters
        self.heard: set[str] = set()
        self.resting: set[str] = set()
        self.blocked: set[str] = set()
        self.projecting: set[str] = set()

    def count(self, key: str) -> None:
        self.counters[key] = self.counters.get(key, 0) + 1

    def wake(self, name: str, now: float) -> None:
        if name in self.resting and name in self.heard:
            self.resting.remove(name)
            if self.due[name] > now:
                self.due[name] = now
                self.count("hearing_wakeups")

    def observe(
        self,
        now: float,
        witnesses: Mapping[int, set[str]],
        speakers: Mapping[int, str],
        pending: set[str],
    ) -> None:
        for seq in sorted(witnesses):
            if seq <= self.through:
                continue
            self.through = seq
            for name in sorted(witnesses[seq]):
                if name not in self.due or name == speakers.get(seq):
                    continue
                if name in pending:
                    self.count("hearing_during_work")
                if name in self.heard:
                    self.count("hearing_coalesced")
                self.heard.add(name)
                self.wake(name, now)

    def finish(self, name: str, now: float, delay: float, resting: bool) -> None:
        self.due[name] = now + delay
        if resting:
            self.resting.add(name)
            self.wake(name, now)
        else:
            self.resting.discard(name)

    def plan(
        self,
        now: float,
        windows: Mapping[str, ActivityWindow],
        *,
        capacity: int,
        voice: set[str],
        projecting: set[str],
        measure: Callable[[str, float], None],
    ) -> DispatchPlan:
        deadline = now + 0.25
        ready: list[str] = []
        for name in sorted(windows, key=self.due.__getitem__):
            if not windows[name].eligible(voice_work=name in voice or name in self.heard):
                self.blocked.add(name)
                continue
            if name in projecting:
                if name not in self.projecting and self.due[name] <= now:
                    deadline = min(deadline, now + 0.075)
                continue
            due = self.due[name]
            if name in self.blocked:
                self.blocked.remove(name)
                if due and due <= now:
                    measure("recovery_wait", now - due)
                    self.due[name] = due = now
            if len(ready) >= capacity:
                continue
            if due > now:
                deadline = min(deadline, due)
            else:
                ready.append(name)
        self.projecting = projecting.copy()
        return DispatchPlan(tuple(ready), deadline)

    def dispatched(self, name: str, now: float) -> float | None:
        self.resting.discard(name)
        if name in self.heard:
            self.count("hearing_dispatches")
            self.heard.remove(name)
        due = self.due[name]
        return max(0.0, now - due) if due else None
