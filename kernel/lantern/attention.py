"""Private, short-lived conversation state. No action, turn token or transcript writes."""

from __future__ import annotations

import re
import time
from dataclasses import dataclass, replace

from kernel.lantern.conversation_check import addresses_self
from kernel.lantern.coordination import obsolete_draft
from kernel.lantern.exchanges import independent_exchange, social_target
from kernel.lantern.game import CAST
from kernel.lantern.hearing import addressee, personal_line
from kernel.lantern.transport import Data


@dataclass(frozen=True)
class Thought:
    listener: str | None
    purpose: str
    topic: tuple[str, ...]
    question: str | None
    objective: tuple[str, bool, bool]
    social: bool
    until: float
    offers: int = 0

    def eligible(self, ctx: Data) -> bool:
        if self.listener:
            if ctx.get("likely_clear_at", {}).get(self.listener) not in ("normal", "loud", "shout"):
                return False
        elif not any(
            who in CAST and volume == "normal"
            for who, volume in ctx.get("likely_clear_at", {}).items()
        ):
            return False
        # A different question takes priority. Do not answer from an abandoned thread.
        if self.question or ctx.get("question_for_you"):
            return self.question == ctx.get("question_for_you") and self.listener == ctx.get(
                "asked_by"
            )
        return True


def objective(job: Data) -> tuple[str, bool, bool]:
    # A crossing can already have a settled negotiation while the party
    # still has to muster, travel and regroup. Bind to the observed phase.
    return job.get("stage", ""), bool(job.get("mustering")), bool(job.get("scouted"))


def independent_aside(view: Data, ctx: Data) -> bool:
    """An optional second choice, never inferred from a movement proposal."""
    words = ctx.get("step_line")
    target = ctx.get("personal_to")
    if not words or ctx.get("also_if_blocked") is not True or not target:
        return False
    scene = view["scene"]
    line = dict(speaker=scene["identity"]["name"], text=words)
    return (
        (not ctx.get("asked_by") or ctx["asked_by"] == target)
        and not ctx.get("selected_next")
        and social_target(line, scene["escort"]) == target
        and personal_line(view, words, ctx.get("selected_voice", "normal"), target)
    )


def topic(words: str, listener: str | None) -> tuple[str, ...]:
    """Retain the speaker's subjects, including negation, without a playable draft."""
    parts = re.findall(r"[\w’'-]+", words.casefold())
    ignore = {"a", "the", "an", "to", "and", "of", "is", "it", "you", "i", "for", "in", "at"}
    if listener:
        ignore.add(listener.casefold())
    return tuple(word[:36] for word in parts if word not in ignore)[:16]


class Attention:
    """Owned by one seat worker at a time. Pause/restart discards unfinished thoughts."""

    def __init__(self) -> None:
        self.owner: tuple[object, ...] = ()
        self.pending: list[Thought] = []
        self.last_hearing: Data | None = None
        self.check_listener = False

    def bind(self, seat: Data) -> bool:
        owner = (*seat["mind_owner"], seat.get("character_ref"), seat.get("control_ref"))
        changed = bool(self.owner and owner != self.owner)
        if changed:
            self.pending.clear()
            self.last_hearing = None
            self.check_listener = False
        self.owner = owner
        return changed

    def observe_road(self, view: Data, seat: Data) -> bool:
        """Only a proven aside between other people can leave travel uninterrupted."""
        previous = self.last_hearing
        scene = view["scene"]
        self.last_hearing = dict(
            speech_revision=view.get("speech_revision"),
            **({"hearing_window": view["hearing_window"]} if "hearing_window" in view else {}),
            scene={k: scene.get(k) for k in ("escort", "identity", "heard_speech") if k in scene},
        )
        if (
            not previous
            or not seat.get("travelling")
            or "trip_revision" not in seat
            or seat["trip_revision"] != previous.get("speech_revision")
            or seat["trip_revision"] == view.get("speech_revision")
            or previous["scene"].get("escort") != scene.get("escort")
            or previous["scene"]["identity"] != scene["identity"]
        ):
            return False
        return independent_exchange(
            previous, view, None, walking=True, own_receipt=seat.pop("trip_echo", None)
        )

    def interrupt(self, view: Data, ctx: Data, words: str, oil: Data) -> None:
        if not words or ctx.get("danger") or obsolete_draft(view, words):
            return
        job = view["scene"].get("escort") or {}
        speaker = view["scene"]["identity"]["name"]
        if addresses_self(speaker, words):
            return
        target = addressee(view, words) or ctx.get("asked_by")
        subject = topic(words, target)
        if not subject:
            return
        question = ctx.get("question_for_you") if target == ctx.get("asked_by") else None
        kind = "reply" if question else "ask" if "?" in words else "share"
        social = bool(social_target(dict(speaker=speaker, text=words), job))
        if question:
            social = social and social_target(dict(speaker=target, text=question), job) == speaker
        # One unfinished exchange per listener. A third conversation displaces the oldest.
        other = [t for t in self.pending if t.listener != target]
        self.pending = [
            Thought(target, kind, subject, question, objective(job), social, time.monotonic() + 90),
            *other[:1],
        ]
        oil["thought_retained"] = oil.get("thought_retained", 0) + 1

    def interrupted_step(self, view: Data, ctx: Data, oil: Data) -> None:
        if line := ctx.get("step_line"):
            self.interrupt(view, ctx, line, oil)

    def offer(self, ctx: Data, oil: Data, *, walking: bool = False) -> Thought | None:
        job = ctx.get("job", {})
        stage = job.get("stage", "")
        now = time.monotonic()
        self.pending = [
            t
            for t in self.pending
            if now < t.until and t.offers < 3 and (t.social or t.objective == objective(job))
        ]
        if ctx.get("danger") or stage in {"standoff", "lost", "surrendered", "declined"}:
            return None
        for thought in self.pending:
            if (not walking or thought.social) and thought.eligible(ctx):
                ctx["private_thought"] = dict(
                    to=thought.listener, purpose=thought.purpose, subjects=list(thought.topic)
                )
                oil["thought_offered"] = 1
                if job.get("settled") and not thought.social:
                    oil["thought_after_settlement"] = 1
                return thought
        return None

    def decide(self, thought: Thought, ctx: Data, action: str, oil: Data) -> None:
        """Called only on a real decision. Moving silently can leave the topic open."""
        if thought not in self.pending:
            return
        if action == "PASS" or ctx.get("thought_choice") == "drop":
            self.pending.remove(thought)
            oil["thought_declined"] = 1
        else:
            self.pending[self.pending.index(thought)] = replace(thought, offers=thought.offers + 1)
            if action != "say" and not ctx.get("step_line"):
                oil["thought_deferred"] = 1

    def spoke(self, view: Data, ctx: Data, words: str, oil: Data) -> None:
        """Resolve only a matching exchange after an actual speech receipt."""
        listener = addressee(view, words) or ctx.get("asked_by")
        for thought in self.pending:
            if thought.listener != listener:
                continue
            if thought.question and thought.question != ctx.get("question_for_you"):
                continue
            if not thought.question and not set(thought.topic).intersection(topic(words, listener)):
                continue
            self.pending.remove(thought)
            oil["thought_spoken"] = 1
            break
