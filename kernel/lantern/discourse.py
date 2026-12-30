"""Private, per-controller conversation state. No text drafts or command authority."""

from __future__ import annotations

from dataclasses import dataclass

from cognition.dialogue_generation import fiction
from kernel.lantern.conversation_memory import handles
from kernel.lantern.duplex import Fragment
from kernel.lantern.hearing import VOICES, addressee, reach
from kernel.lantern.speaking import FairSpeakingTurns, Reading
from kernel.lantern.transport import Data

ACTS = ("ask", "reply", "share", "warn", "coordinate", "social", "sing")
PLANS = ("new", "resume", "defer", "withdraw")
LISTEN = ("continue", "defer", "withdraw")


def plans(ctx: Data) -> tuple[str, ...]:
    options: tuple[str, ...] = PLANS if ctx.get("pending_intent") else ("new",)
    if ctx.get("can_hold"):
        options += ("hold",)
    if ctx.get("interrupt_options"):
        options += ("interrupt",)
    return options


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
    if plan not in plans(ctx):
        return False
    if not speaking:
        if plan in ("withdraw", "defer"):
            ctx["intent_choice"] = plan
        return True
    if type(result.get("unfinished", False)) is not bool:
        return False
    if result.get("return_to_story") is True:
        if not ctx.get("can_return") or plan == "hold" or not result.get("text"):
            return False
        ctx["return_to_story"] = True
    response = result.get("respond_to", "")
    options = ctx.get("reply_options", {})
    if not isinstance(response, str) or (response and response not in options):
        return False
    selected = options.get(response)
    if plan == "interrupt" and (
        not selected or response not in ctx.get("interrupt_options", ()) or not result.get("text")
    ):
        return False
    if purpose == "reply" and options and not selected:
        # A resumed question may differ from the seat's first pending question,
        # even when only one label is currently available.
        return False
    if selected and (
        target != selected["speaker"] or (purpose == "reply" and not selected["question"])
    ):
        return False
    if (
        plan not in ("new", "resume", "hold", "interrupt")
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
            and not selected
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
    if ctx.get("can_hold") and plan != "hold" and result.get("unfinished"):
        ctx["unfinished"] = True
    if response:
        ctx["respond_to"] = response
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


def reply_options(view: Data, seat: Data, ctx: Data, original: str | None) -> dict[str, str]:
    """Keep occurrence IDs private, even when several voices overlap."""
    visible = recipients(ctx, ctx["name"])
    pending = {
        q["occurrence"]: q
        for q in seat.get("pending_replies", ())
        if q.get("occurrence")
        and q.get("source")
        and q["speaker"] in visible
        and identity(view, q["speaker"]) == q["source"]
    }
    heard = view["scene"].get("heard_speech", [])
    rows = handles(view, heard)
    eligible: dict[str, Data] = {}
    for line, row in zip(heard, rows, strict=False):
        who = line["speaker"]
        event = row.get("occurrence")
        if (
            event
            and not row.get("own")
            and who in visible
            and row.get("speaker")
            and row["speaker"] == identity(view, who)
            and event not in seat.get("settled_occurrences", ())
        ):
            eligible[event] = line
    first = original or seat.get("focused_occurrence")
    ids: dict[str, str] = {}
    if first and (first in pending or first in eligible):
        ids["original"] = first
    elif len(eligible) > 1:
        ids["original"] = list(eligible)[-2]
    if eligible and (latest := next(reversed(eligible))) != ids.get("original"):
        ids["latest"] = latest
    if ctx.get("can_hold"):
        for event in list(reversed(eligible))[:6]:
            if event not in ids.values():
                ids[f"also_{len(ids)}"] = event
    options = {}
    for label, event in ids.items():
        item = pending[event] if event in pending else eligible[event]
        options[label] = dict(speaker=item["speaker"], text=item["text"], question=event in pending)
    ctx["reply_options"] = options
    return ids


def focus_question(seat: Data, ctx: Data, event: str, handle: str | None) -> bool:
    for q in seat.get("pending_replies", ()):
        if handle and q.get("occurrence") == event and q.get("source") == handle:
            ctx.update(asked_by=q["speaker"], question_for_you=q["text"])
            seat["focused_occurrence"] = event
            return True
    return False


@dataclass(frozen=True)
class Purpose:
    kind: str
    target: str
    subject: str
    listener: str | None
    question: str | None
    stage: str | None
    response: str | None = None

    @property
    def independent_voice(self) -> bool:
        # A performance or an open remark has no exclusive addressee. Hearing
        # still depends on the acoustic kernel, including competing voices.
        return self.kind == "sing" or (not self.target and self.kind in ("share", "social"))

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

    def __init__(self, *, selectable: bool = False) -> None:
        self.selectable = selectable
        self.pending: dict[Purpose, int] = {}
        self.offered: Purpose | None = None
        self.active: Purpose | None = None
        self.repair = False
        self.openings: dict[str, Reading] = {}
        self.cut_in: Reading | None = None
        self.fragments: dict[Purpose, Fragment] = {}
        self.returning: Purpose | None = None
        self.unfinished = False
        self.previous: str | None = None
        self.wake_at: float | None = None
        self.last_input: str | None = None

    def fresh_input(self, view: Data) -> bool:
        rows = handles(view, view["scene"].get("heard_speech", []))
        latest = next(
            (
                r.get("occurrence")
                for r in reversed(rows)
                if r.get("own") is False and r.get("speaker")
            ),
            None,
        )
        if not latest or latest == self.last_input:
            return False
        self.last_input = latest
        return True

    def close(self, oil: Data, reason: str) -> None:
        count = len(self.pending) + int(self.active is not None)
        if count:
            bump(oil, reason, count)
        self.pending.clear()
        self.fragments.clear()
        self.last_input = None
        self.returning = None
        self.wake_at = None
        self.unfinished = False
        self.active = self.offered = None
        self.openings.clear()
        self.cut_in = None

    def timing(
        self, view: Data, ctx: Data, ids: dict[str, str], turns: FairSpeakingTurns, observed: float
    ) -> None:
        """Only match masked, identity-checked options from this player's own observation."""
        latest = {
            row["speaker"]: row["occurrence"]
            for row in handles(view, view["scene"].get("heard_speech", []))
            if row.get("speaker") and row.get("occurrence") and not row.get("own")
        }
        self.openings = {
            label: line
            for label, item in ctx.get("reply_options", {}).items()
            if latest.get(identity(view, item["speaker"])) == ids[label]
            if (
                line := turns.opening(
                    ctx["name"], observed, item["speaker"], item["text"], ids[label]
                )
            )
        }
        if self.openings:
            ctx["interrupt_options"] = list(self.openings)

    def listening(self, view: Data, ctx: Data, turns: FairSpeakingTurns, observed: float) -> bool:
        """One private choice if words reached this speaker before the next breath."""
        if self.active or ctx.get("danger"):
            return False
        for goal, fragment in reversed(self.fragments.items()):
            if fragment.considered or goal not in self.pending:
                continue
            if not turns.voicing(ctx["name"], fragment.spoken, observed):
                continue
            cue = fragment.context(view)
            if not cue["since_then"]:
                continue
            if goal.target and identity(view, goal.target) != goal.listener:
                continue
            self.offered = goal
            ctx.update(
                listening_during_phrase=True,
                unfinished_turn=cue,
                pending_intent=dict(purpose=goal.kind, to=goal.target, subject=goal.subject),
            )
            return True
        return False

    def offer(
        self,
        view: Data,
        seat: Data,
        ctx: Data,
        oil: Data,
        *,
        turns: FairSpeakingTurns | None = None,
        observed: float = 0.0,
    ) -> None:
        ctx["conversation_mode"] = True
        self.fresh_input(view)
        if self.selectable and turns:
            ctx["can_hold"] = True
        self.offered = None
        job = ctx.get("job") or view["scene"].get("escort") or {}
        for goal, attempts in list(self.pending.items()):
            if (
                (attempts >= 3 and goal not in self.fragments)
                or (goal.stage and goal.stage != job.get("stage"))
                or (goal.question and goal.question in seat.get("settled_occurrences", ()))
            ):
                self.pending.pop(goal)
                self.fragments.pop(goal, None)
                bump(oil, "expired")
                continue
            if self.offered or ctx.get("danger"):
                continue
            if goal.target and (
                identity(view, goal.target) != goal.listener
                or goal.target not in recipients(ctx, ctx["name"])
            ):
                continue
            if turns:
                keys = {"actor:" + ctx["name"]}
                if goal.target:
                    keys.add("actor:" + goal.target)
                if turns.remaining(keys, observed):
                    # Travelling or addressing someone else before an opening
                    # must not spend this topic's limited reconsideration offers.
                    continue
            ids: dict[str, str] = {}
            if self.selectable and goal.response:
                ids = reply_options(view, seat, ctx, goal.response)
                if ids.get("original") != goal.response and (
                    goal.question or goal not in self.fragments
                ):
                    continue
            elif goal not in self.fragments and goal.question != source(
                seat, ctx, identity(view, ctx.get("asked_by", ""))
            ):
                continue
            self.offered = goal
            ctx["pending_intent"] = dict(purpose=goal.kind, to=goal.target, subject=goal.subject)
            if goal in self.fragments:
                ctx["unfinished_turn"] = self.fragments[goal].context(view)
                ctx["unfinished_turn"]["was_response"] = bool(
                    goal.response and ids.get("original") == goal.response
                )
                # A public story can be picked back up while reacting to a
                # different speaker. Never transfer a private reply this way.
                if self.fragments[goal].paused and goal.independent_voice and not goal.target:
                    ctx["can_return"] = True
                if ctx["unfinished_turn"]["since_then"]:
                    bump(oil, "heard_mid_thought")
            bump(oil, "offered")
        if self.selectable:
            ids = reply_options(view, seat, ctx, self.offered.response if self.offered else None)
            if turns:
                ctx["can_hold"] = True
                self.timing(view, ctx, ids, turns, observed)

    def choose(self, view: Data, seat: Data, ctx: Data, words: str, oil: Data) -> bool:
        """Consume a proposal only after the controller made a choice. No provider-failure path."""
        plan = ctx.get("intent_choice")
        old, self.offered = self.offered, None
        if ctx.get("invalid_speech_plan"):
            return False
        if ctx.get("listening_during_phrase"):
            if not old or old not in self.fragments or plan not in LISTEN or words:
                return False
            self.fragments[old].considered = True
            bump(oil, "listening_" + plan)
            if plan == "continue":
                return True
        if old in self.fragments and plan in ("defer", "withdraw", "resume"):
            fragment = self.fragments[old]
            if fragment.paused and plan == "withdraw":
                bump(oil, "paused_" + plan)
            elif plan == "defer" and not fragment.paused:
                fragment.paused = True
                bump(oil, "paused")
        if old and plan == "withdraw" and not words:
            self.pending.pop(old)
            self.fragments.pop(old, None)
            bump(oil, "withdrawn")
        elif old and plan != "resume":
            # The first pause happened mid-phrase, before there was an opening.
            # Offer it once at the next opening. Subsequent deferrals rotate.
            if plan == "defer":
                if not ctx.get("listening_during_phrase"):
                    self.pending.pop(old)
                self.pending[old] = 0
            else:
                self.pending[old] += 1
            bump(oil, "deferred")
        if not words and not ctx.get("plan_only"):
            return True
        target = ctx.get("intended", "")
        recipient = addressee(view, words)
        handle = identity(view, target) if target else None
        act = ctx.get("speech_act")
        response = None
        cut_in = self.openings.get(ctx.get("respond_to", "")) if plan == "interrupt" else None
        if plan == "interrupt" and (not cut_in or cut_in.speaker != target or not words):
            bump(oil, "unbound")
            return False
        if label := ctx.get("respond_to"):
            # Resolve against the same observation, never the latest global ledger.
            ids = reply_options(view, seat, ctx, old.response if old else None)
            response = ids.get(label)
            if not response or ctx["reply_options"][label]["speaker"] != target:
                bump(oil, "unbound")
                return False
            if act == "reply" and not focus_question(seat, ctx, response, handle):
                bump(oil, "unbound")
                return False
            ctx["reacting"] = act != "reply"
        question = source(seat, ctx, handle) if act == "reply" else None
        if self.selectable and question:
            response = question
        if plan == "resume" and old and old in self.fragments and not old.question and not response:
            # Continue one's own committed phrase after the reply scrolls out.
            # This preserves its provenance without re-offering old words as live.
            response = old.response
        if (
            act not in ACTS
            or (target and not handle)
            or (recipient and recipient != target)
            or (act == "reply" and not question)
            or self.active
        ):
            bump(oil, "unbound")
            return False
        job = ctx.get("job") or view["scene"].get("escort") or {}
        stage = job.get("stage") if act in ("warn", "coordinate") else None
        self.repair = plan == "resume"
        if self.repair:
            if not old or (old.kind, old.target, old.listener, old.question, old.response) != (
                act,
                target,
                handle,
                question,
                response,
            ):
                bump(oil, "unbound")
                return False
            self.pending.pop(old)
            self.active = old
            bump(oil, "resumed")
        else:
            self.active = Purpose(act, target, ctx["subject"], handle, question, stage, response)
            bump(oil, "admitted")
        if response:
            bump(oil, "target_" + ctx.get("respond_to", "original"))
        self.cut_in = cut_in
        self.returning = (
            old
            if old in self.fragments
            and ctx.get("can_return")
            and ctx.get("return_to_story")
            and words
            else None
        )
        self.unfinished = ctx.get("unfinished") is True
        rows = handles(view, view["scene"].get("heard_speech", []))
        self.previous = rows[-1].get("occurrence") if rows else None
        if plan == "hold":
            self._retain(oil, "held")
        return True

    def current(self, view: Data, seat: Data, ctx: Data) -> bool:
        goal = self.active
        if goal and goal.response and not goal.question and goal not in self.fragments:
            if not any(
                row.get("occurrence") == goal.response
                and row.get("speaker") == goal.listener
                and not row.get("own")
                for row in view.get("hearing_window", ())
            ):
                return False
        if goal and goal.response and goal.question:
            if identity(view, goal.target) != goal.listener or not focus_question(
                seat, ctx, goal.question, goal.listener
            ):
                return False
        return bool(
            goal
            and (not goal.target or identity(view, goal.target) == goal.listener)
            and (not goal.question or goal.question == source(seat, ctx, goal.listener))
        )

    def interrupt(self, oil: Data) -> None:
        self._retain(oil, "interrupted")

    def _retain(self, oil: Data, reason: str) -> None:
        goal, self.active = self.active, None
        self.returning = None
        self.cut_in = None
        if not goal:
            return
        if goal in self.pending:
            bump(oil, "superseded")
        elif len(self.pending) >= 6:
            displaced = next(
                (item for item in self.pending if item not in self.fragments),
                next(iter(self.pending)),
            )
            self.pending.pop(displaced)
            self.fragments.pop(displaced, None)
            bump(oil, "displaced")
        self.pending[goal] = 0
        bump(oil, reason)

    def receipt(self, oil: Data, words: str = "") -> bool:
        """Only an accepted speech command may settle the speaker's reply obligation."""
        if self.active:
            returned = self.active if self.repair else self.returning
            if returned in self.fragments and self.fragments[returned].paused:
                bump(oil, "paused_resume")
                self.pending.pop(returned, None)
                self.fragments.pop(returned, None)
            self.returning = None
        if self.active and self.unfinished and words:
            fragment_goal = self.active
            self._retain(oil, "phrase")
            self.pending = {fragment_goal: 0, **self.pending}
            self.fragments[fragment_goal] = Fragment(words, self.previous)
            self.unfinished = False
            return False
        goal, self.active = self.active, None
        self.cut_in = None
        if not goal:
            return False
        # The speaker can also choose the same purpose anew instead of resume.
        self.pending.pop(goal, None)
        self.fragments.pop(goal, None)
        bump(oil, "delivered")
        if self.repair:
            bump(oil, "repaired")
        if goal.question:
            bump(oil, "linked_reply")
        elif goal.response:
            bump(oil, "linked_reaction")
        return bool(goal.question)

    def settle_turn(self, oil: Data, queued: bool) -> None:
        if not self.active or queued:
            return
        if any(
            oil.get("speech_" + k)
            for k in ("uncertain", "cancelled", "repeat", "obsolete", "invalid", "mismatch")
        ):
            if self.active in self.fragments and not oil.get("speech_uncertain"):
                self._retain(oil, "interrupted")
                return
            self.fragments.pop(self.active, None)
            self.returning = None
            self.active = None
            self.cut_in = None
            bump(oil, "cancelled")
        else:
            self.interrupt(oil)
