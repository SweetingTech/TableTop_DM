"""A speaker's estimate, based only on their own view. Never a delivery receipt."""

from __future__ import annotations

import math
import re
from collections import Counter

from cognition.expedition import travel_context
from domains.tabletop.dialogue import unobstructed_range
from kernel.lantern.game import CAST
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


def reach(view: Data) -> dict[str, str]:
    """Quiet, level ground and typical acuity. DIRECT starts at confidence .75."""
    origin = travel_context(view)["position"]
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
        result[row["name"]] = next(
            (v for v in VOICES if distance <= unobstructed_range(v.upper()) / 4), "uncertain"
        )
    return result


def add_hearing(view: Data, seat: Data, ctx: Data) -> None:
    estimates = reach(view)
    ctx["likely_clear_at"] = estimates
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
