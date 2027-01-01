"""Personal recollection and revocable plans. No world events or other minds are read here."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

Data = dict[str, Any]
Relevance = Literal["open", "still relevant", "changed", "settled", "uncertain"]


class Moment(BaseModel, frozen=True):
    at: int
    participants: tuple[str, ...]
    position: tuple[int, int]
    scene: tuple[str, ...]
    cursor: int


class Recollection(BaseModel, frozen=True):
    original: str = Field(repr=False)
    target: str = "room"
    reply: str = ""
    when: Moment
    category: Literal["voice", "idea", "commitment", "draft"]


class Intention(BaseModel):
    memory: Recollection
    relevance: Relevance = "open"
    commitment: Literal[
        "undecided", "postponed", "committed", "abandoned", "expressed", "fulfilled"
    ] = "undecided"
    revision: str = Field(default="", repr=False)
    considered: int | None = None

    @property
    def open(self) -> bool:
        return self.commitment not in ("abandoned", "expressed", "fulfilled")

    def assess(self, now: int, choice: str, relevance: Relevance | None, wording: str = "") -> None:
        self.considered = now
        if relevance:
            self.relevance = relevance
        if choice == "drop":
            self.commitment = "abandoned"
        elif choice == "settle":
            self.commitment = "fulfilled"
        elif choice in ("pause", "hold", "postpone", "revise"):
            self.commitment = "postponed"
        elif choice in ("resume", "say", "replace", "interrupt", "commit"):
            self.commitment = "committed"
        if wording:
            self.revision = wording


class Journal(BaseModel):
    items: dict[str, Intention] = Field(default_factory=dict)
    # Already masked listener text is kept separately in Mind.remembered.
    changes: list[tuple[int, str, str]] = Field(default_factory=list)
    focus: str = ""
    revision: int = 0

    def observe(self, at: int, kind: str, value: str) -> None:
        self.changes.append((at, kind, value))
        if kind == "heard":
            self.revision += 1

    def add(self, memory: Recollection) -> str:
        key = "T" + str(len(self.items) + 1)
        self.items[key] = Intention(memory=memory)
        return key

    def context(self, now: Moment, heard: dict[str, str], voice: str) -> Data:
        details = {}
        archive = {}
        relevant: dict[int, tuple[int, str, str]] = {}
        # Compress the invitation, never the private history. Any indexed thought
        # can be inspected again without reopening its commitment.
        for key, item in self.items.items():
            memory = item.memory
            then = memory.when
            if not item.open and key not in (self.focus, voice):
                archive[key] = [item.commitment, now.at - then.at, memory.original[:64]]
                continue
            for cursor in range(max(then.cursor, now.cursor - 12), now.cursor):
                relevant[cursor] = self.changes[cursor]
            if memory.reply:
                anchor = heard.get(memory.reply)
            else:
                anchor = None
            details[key] = dict(
                original=memory.original,
                revision=item.revision or None,
                intended_for=memory.target,
                original_question=anchor,
                age_seconds=now.at - then.at,
                relevance=item.relevance,
                commitment=item.commitment,
                kind=memory.category,
                left=sorted(set(then.participants) - set(now.participants)),
                joined=sorted(set(now.participants) - set(then.participants)),
                was_at=then.position,
                prior_options=then.scene if then.scene != now.scene else None,
                changes=now.cursor - then.cursor,
                since=then.at,
            )
        # Share one lookup table per invitation. Do not duplicate a conversation
        # once for every outstanding thought.
        recent = [
            [at, kind, value, heard.get(value)] if kind == "heard" else [at, kind, value]
            for at, kind, value in relevant.values()
        ]
        return dict(intentions=details, past_intentions=archive, intervening=recent)


def moment(
    at: int,
    participants: set[str],
    position: tuple[int, int],
    offers: dict[str, str],
    journal: Journal,
) -> Moment:
    return Moment(
        at=at,
        participants=tuple(sorted(participants)),
        position=position,
        scene=tuple(sorted(offers)),
        cursor=len(journal.changes),
    )
