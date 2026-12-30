"""Private validation of hosted players' utterances. No delivery or knowledge grants."""

from __future__ import annotations

import re
import threading
import time

from domains.tabletop.dialogue import unobstructed_range
from kernel.lantern.discourse import identity
from kernel.lantern.exchanges import casual_remark, social_target
from kernel.lantern.game import CAST
from kernel.lantern.hearing import (
    VOICES,
    addressee,
    clear_companion,
    formation_words,
    personal_line,
    reach,
)
from kernel.lantern.transport import Data


def addresses_self(name: str, words: str) -> bool:
    """Recognize a direct call, including a name set off inside a sentence."""
    if name not in CAST:
        return False
    # Leave quoted dialogue, introductions and ordinary references alone.
    unquoted = re.sub(r'"[^"]*"|“[^”]*”|‘[^’]*’', " ", words)
    return bool(
        re.search(
            rf"(?:^|[,!?:;.—–]|\b(?:hey|listen|oi))\s*{re.escape(name)}"
            r"(?=\s*(?:[,!?:;.—–]|$))",
            unquoted,
            re.I,
        )
    )


def audience_delta(before: Data, after: Data) -> str:
    if before.keys() == after.keys():
        return "changed"
    if before.keys() < after.keys():
        return "gained"
    if after.keys() < before.keys():
        return "lost"
    return "mixed"


def independent_listener(view: Data, ctx: Data, words: str, voice: str) -> str | None:
    """A public, personal remark can be independent of unrelated guards changing places."""
    if (
        ctx.get("company_ok") is not True
        or ctx.get("personal_to")
        or ctx.get("selected_next")
        or ctx.get("asked_by")
        or ctx.get("question_for_you")
    ):
        return None
    return _social_listener(view, words, voice)


def _social_listener(view: Data, words: str, voice: str) -> str | None:
    scene = view["scene"]
    line = dict(speaker=scene["identity"]["name"], text=words)
    listener = social_target(line, scene.get("escort") or {})
    if listener and personal_line(view, words, voice, listener):
        return listener
    return None


def social_continuity(old: Data, now: Data, words: str, voice: str) -> bool:
    """Require the same unique, recognized listener on both sides of a social aside."""
    listener = _social_listener(old, words, voice)
    if not listener or _social_listener(now, words, voice) != listener:
        return False

    def identity(view: Data) -> str | None:
        matches = [
            row
            for row in view["scene"]["surroundings"]
            if row.get("name") == listener and not row.get("landmark")
        ]
        if len(matches) != 1:
            return None
        who = matches[0]
        if who.get("status") not in (None, "ACTIVE") or (
            who.get("health") is not None and who["health"] <= 0
        ):
            return None
        return view.get("speech_references", {}).get(who["reference"])

    return bool((source := identity(old)) and source == identity(now))


def public_topic(view: Data, words: str) -> bool:
    """A broadcast to the present company cannot authorize a tactical report or a promise."""
    job = view["scene"].get("escort") or {}
    return (
        bool(job.get("traveller_here"))
        and job.get("stage") in {"outbound", "crossing", "returning", "safe", "withdrawn"}
        and not formation_words(words)
        and not re.search(
            r"\b(?:will|shall|promise\w*|[Ii]['’]ll|here|there|alone|flank\w*)\b", words, re.I
        )
        # A speaker can ask the company a question. That never makes it
        # background noise for someone who hears it.
        and casual_remark(words.rstrip().removesuffix("?"), job)
    )


def public_continuity(
    old: Data,
    now: Data,
    before: Data,
    after: Data,
    words: str,
    voice: str,
    *,
    open_air: bool = False,
    intended: str | None = None,
) -> bool:
    """Same check for volunteered social speech at rest and during a step."""
    if social_continuity(old, now, words, voice):
        return True
    return (
        public_topic(old, words)
        and public_topic(now, words)
        and (
            company_only_change(old, now, before, after, words, voice, open_air=open_air)
            or (open_air and same_public_address(old, now, intended, words, voice))
        )
    )


def distant_bystanders(view: Data, words: str, voice: str) -> set[str]:
    """Per-view exclusions for a public call. Never correlate unidentified people."""
    scene = view["scene"]
    origin = next(row["position"] for row in scene["surroundings"] if row["reference"] == "self")
    refs = view.get("speech_references", {})
    traveller = (scene.get("escort") or {}).get("traveller")
    edge = unobstructed_range(voice.upper()) / 2
    result = set()
    for row in scene["surroundings"]:
        pos = row.get("position") or {}
        name = row.get("name")
        if (
            row["reference"] == "self"
            or row.get("landmark")
            or row.get("status") not in (None, "ACTIVE")
            or (row.get("health") is not None and row["health"] <= 0)
            or (name and (name == traveller or name.casefold() in words.casefold()))
            or pos.get("area") != origin.get("area")
            or pos.get("z", 0) != origin.get("z", 0)
            or "x" not in pos
            or "y" not in pos
            or sum((pos[k] - origin[k]) ** 2 for k in ("x", "y")) <= edge**2
        ):
            continue
        ref = row["reference"]
        result.add(refs.get(ref, ref) if name else ref)
    return result


def same_public_address(old: Data, now: Data, target: str | None, words: str, voice: str) -> bool:
    """An explicitly public, directed call can tolerate incidental foot traffic.

    Never match anonymous references across observations, or use a name
    alone as identity. This check grants neither a floor reservation nor hearing.
    """
    if target is None or not words or voice not in VOICES:
        return False
    job = old["scene"].get("escort") or {}
    if not job or (target and target not in (*CAST, job.get("traveller"))):
        return False
    # An empty intended field explicitly addresses the group. Require a
    # continuing participant. Never substitute someone for a named listener.
    candidates = (target,) if target else CAST
    clear = VOICES[: VOICES.index(voice) + 1]
    earlier, latest = reach(old), reach(now)
    if not any(
        earlier.get(who) in clear
        and latest.get(who) in clear
        and (handle := identity(old, who))
        and handle == identity(now, who)
        for who in candidates
    ):
        return False
    names = set(CAST) | {job.get("traveller")}
    for view in (old, now):
        if addressee(view, words) not in (None, target):
            return False
        rows = view["scene"]["surroundings"]
        origin = next(row["position"] for row in rows if row["reference"] == "self")
        for row in rows:
            if row["reference"] == "self" or row.get("landmark"):
                continue
            name = row.get("name")
            names.add(name)
            pos = row.get("position") or {}
            hp = row.get("health")
            if (
                "x" not in pos
                or "y" not in pos
                or pos.get("area") != origin.get("area")
                or pos.get("z", 0) != origin.get("z", 0)
                or row.get("status") not in (None, "ACTIVE")
                or (hp is not None and (hp <= 0 or hp < (row.get("max_health") or hp)))
            ):
                return False
    return not any(
        name and name != target and re.search(rf"\b{re.escape(name)}\b", words, re.I)
        for name in names
    )


def company_only_change(
    old: Data,
    now: Data,
    before: Data,
    after: Data,
    words: str,
    voice: str,
    *,
    open_air: bool = False,
) -> bool:
    """An opted-in public remark can follow known companions across the sound boundary."""
    edge_only = open_air and before != after
    if edge_only:
        if company_only_change(old, now, before, after, words, voice):
            return True
        # Filter each observation independently. A silhouette may cease to be
        # anonymous with one step. Do not infer that the two bodies are the same.
        left = distant_bystanders(old, words, voice)
        right = distant_bystanders(now, words, voice)
        before = {k: v for k, v in before.items() if k not in left}
        after = {k: v for k, v in after.items() if k not in right}
    common = before.keys() & after.keys()
    if not words or any(before[k] != after[k] for k in common):
        return False
    candidates = common
    if edge_only:
        candidates = common.intersection(
            old.get("speech_references", {}).values(), now.get("speech_references", {}).values()
        )
    if not any(
        before[k][0] in CAST
        and clear_companion(old, before[k][0], voice)
        and clear_companion(now, before[k][0], voice)
        for k in candidates
    ):
        return False

    def known(view: Data) -> dict[str, tuple]:
        refs = view.get("speech_references", {})
        return {
            refs[row["reference"]]: (row["name"], p.get("area"), p.get("z", 0))
            for row in view["scene"]["surroundings"]
            if row.get("reference") in refs
            and row.get("name") in CAST
            and not row.get("landmark")
            and (row.get("health") is None or row["health"] > 0)
            and row.get("status") in (None, "ACTIVE")
            and (p := row.get("position"))
            and "x" in p
            and "y" in p
        }

    earlier, later = known(old), known(now)
    for key in before.keys() ^ after.keys():
        if key not in earlier or earlier[key] != later.get(key):
            return False
        name = earlier[key][0]
        if re.search(rf"\b{re.escape(name)}\b", words, re.I):
            return False
    return True


_URGENT = re.compile(
    r"\b(?:stop|halt|run|duck|help|beware|warning|danger|ambush|attack|retreat|look out)\b", re.I
)


class ConversationPace:
    """Only an accepted line starts a beat. Never reserve movement or a room here."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._recent: dict[str, tuple[str, float]] = {}

    def forget(self, name: str) -> None:
        with self._lock:
            self._recent.pop(name, None)

    def delivered(self, name: str, words: str) -> None:
        seconds = min(2.5, 1.2 + len(words.split()) * 0.065)
        with self._lock:
            self._recent[name] = words, time.monotonic() + seconds

    def remaining(self, name: str, view: Data, words: str, ctx: Data) -> float:
        if (
            ctx.get("danger")
            or ctx.get("job", {}).get("stage") == "standoff"
            or _URGENT.search(words)
        ):
            return 0.0
        partner = addressee(view, words) or ctx.get("asked_by")
        with self._lock:
            now = time.monotonic()
            until = self._recent.get(name, ("", 0.0))[1]
            for line in reversed(view["scene"].get("heard_speech", [])):
                who = line.get("speaker")
                if who not in CAST or who == name or (partner and who != partner):
                    continue
                previous, end = self._recent.get(who, ("", 0.0))
                if end > now and previous == line.get("text"):
                    # A separate exchange in the same area can proceed independently.
                    target = addressee(view, previous)
                    if not target or target == name:
                        until = max(until, end)
            return max(0.0, until - now)
