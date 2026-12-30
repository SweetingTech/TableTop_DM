"""Private, per-controller conversation state. No text drafts or command authority."""

from __future__ import annotations

from dataclasses import dataclass

from cognition.dialogue_generation import fiction
from kernel.lantern.hearing import VOICES, addressee, reach
from kernel.lantern.transport import Data

ACTS = ("ask", "reply", "share", "warn", "coordinate", "social")
PLANS = ("new", "resume", "defer", "withdraw")


def recipients(ctx: Data, actor: str) -> list[str]:
    return sorted(
        n
        for n, reach in ctx.get("likely_clear_at", {}).items()
        if n != actor and reach in ("normal", "loud", "shout")
    )


def read_plan(ctx: Data, actor: str, result: Data, speaking: bool) -> bool:
    """Validate a model's private proposal. No permissions, IDs or outcomes are model supplied."""
    if not ctx.get("conversation_mode"):
        return True
    plan = result.get("intent_choice", "new")
    target = result.get("intended", "")
    purpose, subject = result.get("speech_act"), result.get("subject")
    pending = ctx.get("pending_intent")
    if plan not in PLANS or (plan != "new" and not pending):
        return False
    if not speaking:
        if not purpose and not target and not subject and plan in ("withdraw", "defer"):
            ctx["intent_choice"] = plan
        return True
    if (
        plan not in ("new", "resume")
        or purpose not in ACTS
        or not isinstance(subject, str)
        or not subject.strip()
        or len(subject) > 96
        or not subject.isprintable()
        or fiction(subject) != subject
        or target not in ["", *recipients(ctx, actor)]
        or (result.get("personal_to") and result["personal_to"] != target)
        or (
            purpose == "reply"
            and (not target or target != ctx.get("asked_by") or not ctx.get("question_for_you"))
        )
        or (
            plan == "resume"
            and (
                not pending
                or purpose != pending["purpose"]
                or target != pending["to"]
                or subject.strip().casefold() != pending["subject"].casefold()
            )
        )
    ):
        return False
    ctx.update(intent_choice=plan, speech_act=purpose, intended=target, subject=subject.strip())
    return True


def bump(counts: Data, key: str, amount: int = 1) -> None:
    counts["intent_" + key] = counts.get("intent_" + key, 0) + amount


def identity(view: Data, who: str) -> str | None:
    refs = view.get("speech_references", {})
    found = [
        refs.get(r["reference"])
        for r in view["scene"]["surroundings"]
        if r.get("name") == who and r["reference"] != "self"
    ]
    return found[0] if len(found) == 1 else None


def source(seat: Data, ctx: Data, handle: str | None) -> str | None:
    selected = seat.get("focused_occurrence")
    if (
        selected
        and handle
        and any(
            q.get("occurrence") == selected
            and q.get("source") == handle
            and q["speaker"] == ctx.get("asked_by")
            and q["text"] == ctx.get("question_for_you")
            for q in seat.get("pending_replies", ())
        )
    ):
        return selected
    return None


@dataclass(frozen=True)
class Purpose:
    kind: str
    target: str
    subject: str
    listener: str | None
    question: str | None
    stage: str | None

    def audible(self, view: Data, voice: str) -> bool:
        if not self.target:
            return True
        return (
            voice in VOICES
            and identity(view, self.target) == self.listener
            and reach(view).get(self.target) in VOICES[: VOICES.index(voice) + 1]
        )


class Conversation:
    """Only the seat worker owns a thread. Eligibility comes from its current observation."""

    def __init__(self) -> None:
        self.pending: dict[Purpose, int] = {}
        self.offered: Purpose | None = None
        self.active: Purpose | None = None
        self.repair = False

    def close(self, oil: Data, reason: str) -> None:
        count = len(self.pending) + int(self.active is not None)
        if count:
            bump(oil, reason, count)
        self.pending.clear()
        self.active = self.offered = None

    def offer(self, view: Data, seat: Data, ctx: Data, oil: Data) -> None:
        ctx["conversation_mode"] = True
        self.offered = None
        job = ctx.get("job", {})
        for goal, attempts in list(self.pending.items()):
            if (
                attempts >= 3
                or (goal.stage and goal.stage != job.get("stage"))
                or (goal.question and goal.question in seat.get("settled_occurrences", ()))
            ):
                self.pending.pop(goal)
                bump(oil, "expired")
                continue
            if self.offered or ctx.get("danger"):
                continue
            if goal.target and (
                identity(view, goal.target) != goal.listener
                or goal.target not in recipients(ctx, ctx["name"])
            ):
                continue
            if goal.question != source(seat, ctx, identity(view, ctx.get("asked_by", ""))):
                continue
            self.offered = goal
            ctx["pending_intent"] = dict(purpose=goal.kind, to=goal.target, subject=goal.subject)
            bump(oil, "offered")

    def choose(self, view: Data, seat: Data, ctx: Data, words: str, oil: Data) -> bool:
        """Consume a proposal only after the controller made a choice. No provider-failure path."""
        plan = ctx.get("intent_choice")
        old, self.offered = self.offered, None
        if ctx.get("invalid_speech_plan"):
            return False
        if old and plan == "withdraw" and not words:
            self.pending.pop(old)
            bump(oil, "withdrawn")
        elif old and plan != "resume":
            self.pending[old] += 1
            bump(oil, "deferred")
        if not words and not ctx.get("plan_only"):
            return True
        target = ctx.get("intended", "")
        recipient = addressee(view, words)
        handle = identity(view, target) if target else None
        act = ctx.get("speech_act")
        question = source(seat, ctx, handle) if act == "reply" else None
        if (
            act not in ACTS
            or (target and not handle)
            or (recipient and recipient != target)
            or (act == "reply" and not question)
            or self.active
        ):
            bump(oil, "unbound")
            return False
        stage = ctx.get("job", {}).get("stage") if act in ("warn", "coordinate") else None
        self.repair = plan == "resume"
        if self.repair:
            if not old or (old.kind, old.target, old.listener, old.question) != (
                act,
                target,
                handle,
                question,
            ):
                bump(oil, "unbound")
                return False
            self.pending.pop(old)
            self.active = old
            bump(oil, "resumed")
        else:
            self.active = Purpose(act, target, ctx["subject"], handle, question, stage)
            bump(oil, "admitted")
        return True

    def current(self, view: Data, seat: Data, ctx: Data) -> bool:
        goal = self.active
        return bool(
            goal
            and (not goal.target or identity(view, goal.target) == goal.listener)
            and (not goal.question or goal.question == source(seat, ctx, goal.listener))
        )

    def interrupt(self, oil: Data) -> None:
        goal, self.active = self.active, None
        if not goal:
            return
        if goal in self.pending:
            bump(oil, "superseded")
        elif len(self.pending) >= 6:
            self.pending.pop(next(iter(self.pending)))
            bump(oil, "displaced")
        self.pending[goal] = 0
        bump(oil, "interrupted")

    def receipt(self, oil: Data) -> bool:
        """Only an accepted speech command may settle the speaker's reply obligation."""
        goal, self.active = self.active, None
        if not goal:
            return False
        bump(oil, "delivered")
        if self.repair:
            bump(oil, "repaired")
        if goal.question:
            bump(oil, "linked_reply")
        return bool(goal.question)

    def settle_turn(self, oil: Data, queued: bool) -> None:
        if not self.active or queued:
            return
        if any(
            oil.get("speech_" + k)
            for k in ("uncertain", "cancelled", "repeat", "obsolete", "invalid", "mismatch")
        ):
            self.active = None
            bump(oil, "cancelled")
        else:
            self.interrupt(oil)
