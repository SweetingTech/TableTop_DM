"""Conservative tests for independent exchanges in a masked escort observation."""

from __future__ import annotations

import re

from kernel.lantern.game import CAST
from kernel.lantern.transport import Data

_DIRECT = re.compile(r"^\s*([^,!:—]{1,64}?)\s*[,!:—]\s*(.+)$")
_NAMES = {name.casefold(): name for name in CAST}
_SHARED = re.compile(
    r"!|\b(?:everyone|everybody|anyone|friends|companions|all|we|us|our|together|"
    r"stop|halt|run|duck|help|careful|look|beware|listen|warning|trap\w*|danger\w*|"
    r"ambush\w*|attack\w*|enem\w*|fight\w*|weapon\w*|behind|ahead|watch\w*|"
    r"guard\w*|cover\w*|protect\w*|flank\w*|shield\w*|escort\w*|princess|captain|"
    r"travell?er|quay|causeway|cross\w*|passage|route|arriv\w*|gather\w*|meet\w*|"
    r"move\w*|relie\w*|wait\w*|stay\w*|follow\w*|join\w*|hold\w*|rally\w*|"
    r"negotiat\w*|scout\w*|defen\w*|block\w*|stand\w*|signal\w*|surrender\w*|"
    r"north|south|east|west|now|safe\w*|hurry|fall|back|go|come|"
    r"get|bring|keep|fire|kill|threat\w*|retreat\w*|armed|"
    r"turn|wrong|lost|close|clear|ready|rush|report\w*|check)\b",
    re.I,
)


def social_target(line: Data, job: Data) -> str | None:
    """Only a single, named companion. Ambiguous calls stay on the shared floor."""
    match = _DIRECT.match(line["text"])
    if not match or line.get("speaker") not in CAST:
        return None
    target = _NAMES.get(match[1].casefold())
    if not target or target == line["speaker"] or _SHARED.search(match[2]):
        return None
    people = [*CAST, *job.get("route", ()), *str(job.get("traveller", "")).split()]
    if any(n and re.search(rf"\b{re.escape(n)}\b", match[2], re.I) for n in people):
        return None
    return target


def appended(old: Data, now: Data) -> list[Data] | None:
    """Find the observed suffix by occurrence, even with repeated or expired lines."""
    before = old["scene"].get("heard_speech", [])
    after = now["scene"].get("heard_speech", [])
    if not after:
        return None
    if "hearing_window" in old or "hearing_window" in now:
        left, right = old.get("hearing_window", []), now.get("hearing_window", [])
        if len(left) != len(before) or len(right) != len(after):
            return None
        keys = [row["occurrence"] for row in right]
        if len(set(keys)) != len(keys):
            return None
        if not left:
            if len(after) >= 16 or old.get("speech_revision"):
                return None
            start = 0
        else:
            if left[-1]["occurrence"] not in keys:
                return None
            start = keys.index(left[-1]["occurrence"]) + 1
            if left[-start:] != right[:start] or before[-start:] != after[:start]:
                return None
        return [
            dict(line, own=ref["own"], known=bool(ref["speaker"]), aside=ref.get("aside"))
            for line, ref in zip(after[start:], right[start:], strict=True)
        ]
    if after == before or len(after) < len(before):
        return None
    if len(after) == 16:
        overlaps = [i for i in range(1, min(len(before) + 1, 16)) if before[-i:] == after[:i]]
        return after[overlaps[0] :] if len(overlaps) == 1 else None
    return after[len(before) :] if after[: len(before)] == before else None


def ambient(line: Data, job: Data) -> bool:
    """A third party's ordinary remark. Holds, questions and changes of plan get attention."""
    return bool(line.get("known") and line.get("aside") and casual_remark(line["text"], job))


def casual_remark(text: str, job: Data) -> bool:
    """An untargeted remark independent of the company, its plans and nearby landmarks."""
    if not text.strip() or "?" in text or _SHARED.search(text):
        return False
    people = [*CAST, *job.get("route", ()), *str(job.get("traveller", "")).split()]
    return not any(n and re.search(rf"\b{re.escape(n)}\b", text, re.I) for n in people)


def independent_exchange(
    old: Data,
    now: Data,
    partner: str | None,
    *,
    walking: bool,
    own_receipt: str | None = None,
    public_remark: bool = False,
) -> bool:
    """Require a provable append. Never excuse a changed revision alone or a lost window."""
    job = old["scene"].get("escort") or {}
    actor = old["scene"]["identity"].get("name")
    if (
        actor not in CAST
        or job.get("stage") not in ("outbound", "crossing", "returning", "safe", "withdrawn")
        or (not walking and partner not in CAST and not public_remark)
    ):
        return False
    added = appended(old, now)
    if not added:
        return False
    for line in added:
        if walking and line.get("own") and line["speaker"] == actor and line["text"] == own_receipt:
            own_receipt = None
            continue
        if (
            line["speaker"] in CAST
            and line["speaker"] not in {actor, partner}
            and ambient(line, job)
        ):
            continue
        target = social_target(line, job)
        if not target or {actor, partner}.intersection((line["speaker"], target)):
            return False
    return bool(added)
