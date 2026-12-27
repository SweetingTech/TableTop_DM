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


def independent_exchange(old: Data, now: Data, partner: str | None, *, walking: bool) -> bool:
    """Require a provable append. Never excuse a changed revision alone or a lost window."""
    job = old["scene"].get("escort") or {}
    actor = old["scene"]["identity"].get("name")
    if (
        actor not in CAST
        or job.get("stage") not in ("outbound", "crossing", "returning", "safe", "withdrawn")
        or (not walking and partner not in CAST)
    ):
        return False
    before = old["scene"].get("heard_speech", [])
    after = now["scene"].get("heard_speech", [])
    if not after or after == before or len(after) < len(before):
        return False
    # The player API supplies the last 16 observations. With a full window,
    # only a unique overlap can identify which lines were actually added.
    if len(after) == 16:
        overlaps = [i for i in range(1, min(len(before) + 1, 16)) if before[-i:] == after[:i]]
        if len(overlaps) != 1:
            return False
        added = after[overlaps[0] :]
    elif after[: len(before)] == before:
        added = after[len(before) :]
    else:
        return False
    for line in added:
        target = social_target(line, job)
        if not target or {actor, partner}.intersection((line["speaker"], target)):
            return False
    return bool(added)
