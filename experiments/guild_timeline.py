"""Private, serializable schedules. This module has no authority to change TTDM."""

from __future__ import annotations

import math
from collections.abc import Iterable
from typing import Any, Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field

from domains.tabletop.continuity import Body, Intent
from experiments.guild_intentions import Journal, Moment

Data = dict[str, Any]
Mode = Literal["routine", "authored", "generated", "hybrid", "principal"]


class Voice(BaseModel):
    """Keep the words in the owner's private checkpoint until a fragment is due."""

    model_config = ConfigDict(validate_assignment=True)
    sequence: str = Field(default_factory=lambda: uuid4().hex)
    words: list[str] = Field(repr=False, min_length=1)
    call: str
    start: int = Field(ge=0)
    wpm: int = Field(gt=0)
    volume: Literal["whisper", "normal", "loud", "shout"] = "normal"
    target: str = "room"
    reply: str | None = None
    sent: int = 0
    pause_at: int | None = None
    delay: int = 0
    breaks: dict[int, int] = Field(default_factory=dict)
    cut_in: bool = False
    previous: str | None = None
    intention: str = ""
    origin: Moment | None = None
    reply_label: str = ""
    intended_start: int = 0
    read_version: int = 0
    checked: bool = False
    review_offered: bool = False

    def end(self, count: int) -> float:
        return (
            self.start
            + self.delay
            + count * 60 / self.wpm
            + sum(seconds for i, seconds in self.breaks.items() if i < count)
        )

    def suspend(self, now: int) -> None:
        if self.pause_at is None:
            self.pause_at = now

    def resume(self, now: int) -> None:
        if self.pause_at is not None:
            self.review_offered = False
            self.delay += max(0, now - max(self.start, self.pause_at))
            self.pause_at = None

    def fragment(self, now: int, span: int) -> tuple[str, int] | None:
        if self.pause_at is not None or self.sent == len(self.words):
            return None
        # Quantize to the wall-independent delivery sample. Flush at each explicit breath.
        last = min(len(self.words), self.sent + span)
        for j in range(self.sent + 1, last + 1):
            if j in self.breaks or self.words[j - 1].endswith((".", "?", "!", "…")):
                last = j
                break
        if self.end(last) > now:
            return None
        return " ".join(self.words[self.sent : last]), last


class Route(BaseModel):
    blocked: bool = False
    direction: str
    left: int
    expected: tuple[int, int]
    call: str
    follow: str | None = None


class Mind(BaseModel):
    """No shared model conversation. These fields belong to exactly one body."""

    mode: Mode = "principal"
    voice: Voice | None = None
    route: Route | None = None
    sleeping_until: int | None = None
    signals: dict[str, str] = Field(default_factory=dict)
    questions: dict[str, str] = Field(default_factory=dict)
    remembered: dict[str, str] = Field(default_factory=dict)
    topics: list[str] = Field(default_factory=list)
    waiting: set[str] = Field(default_factory=lambda: {"arrived"})
    seen: set[str] = Field(default_factory=set)
    commitments: list[str] = Field(default_factory=list)
    routine: list[Intent] = Field(default_factory=list)
    dialogue: list[str] = Field(default_factory=list)
    last_heard: dict[str, str] = Field(default_factory=dict)
    closed: bool = False
    silence: bool = False
    deadline: int | None = None
    ready_at: int = 0
    trigger: str = "any"
    decisions: int = 0
    unread: int = 0
    journal: Journal = Field(default_factory=Journal)
    blocked: str = ""
    trigger_at: int | None = None
    summary: str = ""
    salient: set[str] = Field(default_factory=set)

    def notify(self, event: str, now: int, *, important: bool = False) -> None:
        if self.closed and not important:
            if event == "speech":
                return
            self.closed = False
        if self.silence and not important and self.trigger not in ("any", event):
            return
        if important:
            self.closed = False
            self.silence = False
            self.ready_at = now
        if not self.waiting:
            self.trigger_at = now
        self.waiting.add(event)

    def due(self, now: int) -> bool:
        if self.deadline is not None and now >= self.deadline:
            self.deadline = None
            self.closed = False
            self.silence = False
            self.waiting.add("chosen time")
        return bool(self.waiting) and now >= self.ready_at and not self.closed

    def quiet(self, now: int, seconds: int | None, trigger: str) -> None:
        # Perceptions may have arrived during inference. Filter notifications
        # consistently without deleting any observation or suppressing danger.
        if trigger != "any":
            self.waiting.intersection_update({trigger, "threat"})
        self.silence = True
        self.deadline = now + seconds if seconds else None
        self.trigger = trigger


def routine(
    body: Body, now: int, offers: Iterable[Intent], weights: dict[str, float]
) -> Intent | None:
    """The caller supplies available routines, priorities and the actual environment."""
    for item in sorted(offers, key=lambda p: -weights.get(p.kind, 0)):
        try:
            body.change(now, item)
        except ValueError:
            continue
        return item
    return None


def schedule_speed(
    base: float,
    quiet: float,
    minds: Iterable[Mind],
    jobs: Iterable[str],
    *,
    safe: bool,
    pending: bool,
    intervention: bool,
) -> float:
    if not safe or pending or intervention:
        return base
    if any(
        m.voice
        or m.waiting
        or m.questions
        or m.deadline is not None
        or (m.silence and m.trigger != "travel")
        for m in minds
    ):
        return base
    active = set(jobs)
    if not active or active - {"sleep", "walk", "wait"}:
        return base
    return max(base, quiet)


def playback(rows: Iterable[Data], speed: float = 1, observer: str | None = None) -> Iterable[Data]:
    """Host events or the exact frozen receipt channel, never a current position query."""
    if not math.isfinite(speed) or speed <= 0:
        raise ValueError("positive speed required")
    for r in rows:
        if "world" not in r:
            continue
        if observer is None:
            yield dict(r, play_at=r["world"] / speed)
        elif r["kind"] == "received" and r["actor"] == observer:
            yield dict(r, play_at=r["world"] / speed)


def opportunity(
    mode: Mode, body: Body, m: Mind, now: int, weights: dict[str, float]
) -> Data | None:
    """Local autonomy never supplies a principal character's choices."""
    if mode == "principal":
        return None
    if mode in ("authored", "generated") and "speech" in m.waiting:
        if mode == "generated":
            return None
        if m.dialogue:
            return dict(action="say", text=m.dialogue.pop(0))
    if mode == "hybrid" and m.waiting - {"arrived", "finished"}:
        return None
    task = routine(body, now, m.routine, weights)
    if task:
        m.routine.remove(task)
        return dict(action="do", activity=task.model_dump(mode="json", exclude_none=True))
    if mode == "authored" and m.dialogue:
        return dict(action="say", text=m.dialogue.pop(0))
    return None if mode in ("generated", "hybrid") else dict(action="listen")
