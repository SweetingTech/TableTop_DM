"""A speaker's estimate, based only on their own view. Never a delivery receipt."""

from __future__ import annotations

import math
import re
from collections import Counter

from cognition.expedition import travel_choices, travel_context
from domains.tabletop.dialogue import unobstructed_range
from kernel.lantern.game import CAST
from kernel.lantern.memory import STEPS
from kernel.lantern.transport import Data

VOICES = ("normal", "loud", "shout")


def voices(view: Data) -> list[str]:
    return [
        voice
        for voice in VOICES
        if all(
            f"Say {intent} in a {voice} voice" in view.get("speech_actions", ())
            for intent in ("ask", "greet")
        )
    ]


def reach(view: Data, *, at: Data | None = None) -> dict[str, str]:
    """Estimate steady noise on level ground. Transient voices can still mask a word."""
    origin = at or travel_context(view)["position"]
    people = [
        row
        for row in view["scene"]["surroundings"]
        if row.get("name")
        and row["reference"] != "self"
        and not row.get("landmark")
        and row.get("status") in (None, "ACTIVE")
        and (pos := row.get("position"))
        and pos.get("area") == origin.get("area")
        and pos.get("z", 0) == origin.get("z", 0)
        and "x" in pos
        and "y" in pos
    ]
    counts = Counter(row["name"] for row in people)
    result = {}
    for row in people:
        if counts[row["name"]] != 1:
            continue
        pos = row["position"]
        distance = math.hypot(pos["x"] - origin["x"], pos["y"] - origin["y"])
        scale = max(0.05, 1 - view.get("ambient_noise", 0.0))
        result[row["name"]] = next(
            (v for v in VOICES if distance <= unobstructed_range(v.upper()) * scale / 4),
            "uncertain",
        )
    return result


def step_forecast(view: Data, ctx: Data, options: list[str]) -> None:
    """Only what the speaker can predict from their own step and visible bodies."""
    choices = travel_choices(view)
    origin = ctx["position"]
    guest = ctx["job"].get("traveller_here")
    changes: Data = {}
    checked = set()
    for action in options:
        if not action.startswith(("GO ", "MOVE ")):
            continue
        step = choices.get(action, "")
        if not step.startswith("Try to take one step "):
            continue
        direction = step.split()[-1]
        if direction in checked:
            continue
        checked.add(direction)
        dx, dy = STEPS["MOVE " + direction]
        pos = dict(origin, x=origin["x"] + dx, y=origin["y"] + dy)
        estimates = reach(view, at=pos)
        difference: Data = {
            n: v for n, v in estimates.items() if ctx["likely_clear_at"].get(n) != v
        }
        if guest and "near" in ctx["job"]:
            near = sum(abs(pos[k] - guest[k]) for k in ("x", "y")) <= 2
            if near != ctx["job"]["near"]:
                difference["near_traveller"] = near
        if difference:
            changes[direction] = difference
    if changes:
        ctx["after_step_changes"] = changes
        ctx["places"] = [
            dict(p, first_step=choices[p["action"]].split()[-1]) if p["action"] in choices else p
            for p in ctx["places"]
        ]
        ctx["voice_options"] = voices(view)


def add_hearing(view: Data, seat: Data, ctx: Data) -> None:
    estimates = reach(view)
    ctx["likely_clear_at"] = estimates
    if view.get("ambient_noise") or view.get("overlapping_voices"):
        ctx["background_noise"] = (
            "Voices overlap here. A louder voice may carry farther, including to bystanders."
            if view.get("overlapping_voices")
            else "Range estimates account for local noise."
        )
        ctx["voice_options"] = voices(view)
    companions = {n: v for n, v in estimates.items() if n in CAST}
    if "normal" not in companions.values():
        ctx["group_call"] = (
            "No visible companion is likely to catch ordinary words here."
            " Check volume before calling to the group or get closer."
        )
    if any(value != "normal" for value in estimates.values()):
        ctx["voice_options"] = voices(view)
    working = seat.get("working", {})
    if call := working.get("uncertain_call"):
        if call["leg"] == seat.get("escort_stage") and call["remaining"] > 0:
            ctx["possibly_missed"] = dict(to=call["to"], you_said=call["words"])
        else:
            working.pop("uncertain_call")


def addressee(view: Data, words: str) -> str | None:
    """Only recognize an explicit opening address, never an incidental mention."""
    first = re.match(r"\s*([^,!:—]{1,64}?)\s*[,!:—]", words)
    if first and view["scene"].get("escort"):
        people = [*CAST, view["scene"]["escort"].get("traveller", "")]
        target = next((n for n in people if n and first[1].casefold() == n.casefold()), None)
        if target and target != view["scene"]["identity"].get("name"):
            return target
    return None


def clear_companion(view: Data, target: str, voice: str) -> bool:
    """Require an unambiguous visible companion at the chosen volume."""
    return target in CAST and reach(view).get(target) in VOICES[: VOICES.index(voice) + 1]


def formation_words(words: str) -> bool:
    """A suggested handoff still depends on coverage even if marked personal."""
    return bool(
        re.search(
            r"\b(?:take over|swap|replace|position|place|post|shift|duty|rotation|formation|"
            r"centre|center|middle|rear|front|point|vanguard|rearguard|perimeter|reserve)\b",
            words,
            re.I,
        )
    )


def personal_line(view: Data, words: str, voice: str, target: str | None) -> bool:
    """A social aside may survive changes in formation, never a change of listener."""
    if (
        not target
        or addressee(view, words) != target
        or not clear_companion(view, target, voice)
        or formation_words(words)
    ):
        return False
    job = view["scene"].get("escort") or {}
    if not job.get("traveller_here") or job.get("stage") not in {
        "outbound",
        "crossing",
        "returning",
        "safe",
        "withdrawn",
    }:
        return False
    # A model cannot opt a promise, report or handoff out of tactical checks.
    references = [job.get("traveller"), *job.get("route", ()), *(n for n in CAST if n != target)]
    if any(name and re.search(r"\b" + re.escape(name) + r"\b", words, re.I) for name in references):
        return False
    return not re.search(
        r"\b(?:guard\w*|escort\w*|cover\w*|relie\w*|protect\w*|watch\w*|shield\w*|"
        r"beside|flank\w*|alone|ahead|behind|together|left|right|here|there|"
        r"princess|travell?er|join\w*|rally|wait\w*|arriv\w*|stay\w*|hold\w*|"
        r"move\w*|follow\w*|danger|stop|everyone|we|us|they|she|he|her|him|"
        r"will|shall|promise\w*|[Ii]['’]ll)\b",
        words,
        re.IGNORECASE,
    )


def missed_address(view: Data, words: str, voice: str) -> str | None:
    if target := addressee(view, words):
        needed = reach(view).get(target)
        if needed not in VOICES or VOICES.index(needed) > VOICES.index(voice):
            return target
    elif view["scene"].get("escort") and re.search(
        r"\b(?:anyone|anybody|everyone|everybody|friends|companions|all of you)\b",
        words,
        re.I,
    ):
        clear = VOICES[: VOICES.index(voice) + 1]
        if not any(n in CAST and v in clear for n, v in reach(view).items()):
            return "companions"
    return None


def remember_call(seat: Data, view: Data, words: str, voice: str, oil: Data) -> None:
    """Remember our own words only on success. Silence never proves delivery or failure."""
    if target := missed_address(view, words, voice):
        seat.setdefault("working", {})["uncertain_call"] = dict(
            to=target, words=words[:220], leg=seat.get("escort_stage"), remaining=2
        )
        oil["speech_maybe_missed"] = oil.get("speech_maybe_missed", 0) + 1
    if voice != "normal":
        oil["speech_" + voice] = oil.get("speech_" + voice, 0) + 1
