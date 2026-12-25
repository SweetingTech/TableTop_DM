"""What one observer can verify at a gathering, independent of hearing and host timers."""

from __future__ import annotations

import re

from kernel.lantern.game import CAST
from kernel.lantern.transport import Data


def attendance(view: Data) -> Data:
    scene = view["scene"]
    job = scene.get("escort") or {}
    rows = scene["surroundings"]
    here = next(r["position"] for r in rows if r["reference"] == "self")
    observer = scene["identity"].get("name")
    guest = job.get("traveller_here")
    radius = 1 if job.get("stage") in ("safe", "withdrawn") else 2
    seen: dict[str, int] = {}
    ambiguous = set()
    for row in rows:
        name = observer if row["reference"] == "self" else row.get("name")
        pos = row.get("position") or {}
        if (
            name not in CAST
            or row.get("landmark")
            or row.get("status") not in (None, "ACTIVE")
            or pos.get("area") != here.get("area")
            or pos.get("z", 0) != here.get("z", 0)
            or "x" not in pos
            or "y" not in pos
        ):
            continue
        if name in seen:
            ambiguous.add(name)
        anchor = guest or here
        seen[name] = sum(abs(pos[k] - anchor[k]) for k in ("x", "y"))
    for name in ambiguous:
        del seen[name]
    together = sorted(n for n, d in seen.items() if d <= radius)
    return dict(
        around="traveller" if guest else "you",
        within_group=together,
        visible_outside=sorted(n for n, d in seen.items() if d > radius),
        unconfirmed_count=len(CAST) - len(seen),
        all_six_confirmed=bool(guest and len(together) == len(CAST)),
    )


_GROUP = re.compile(
    r"\b(?:(?:we're all|we are all|all six of us are|everyone's|everyone is|"
    r"everybody's|everybody is|all six are) (?:here|gathered|together|present|accounted for)"
    r"|(?:we(?:'ve)? all|everyone(?:'s| has)?|all six(?: of us)?(?: have)?) "
    r"(?:made it|arrived|reached the quay))\b"
)
_PERSON = re.compile(r"^(\w+)(?:'s| is) (?:here|with us|at the quay)\b")
_NEXT_QUESTION = re.compile(
    r"(?:[,;:—–]|\s-\s)\s*(?=(?:shall|should|can|could|will|would|what|where|how|why)\b)"
)


def unsupported_arrival(view: Data, line: str) -> bool:
    """Check straightforward hosted assertions, leaving reports and questions alone."""
    job = view["scene"]["escort"]
    if job.get("stage") not in ("safe", "withdrawn") and not job.get("mustering"):
        return False
    for sentence in re.findall(r"[^.?!]+[.?!]*", line):
        # A factual preface can be followed by an independent question.
        # Keep direct and tag questions about attendance intact.
        if "?" in sentence:
            sentence = _NEXT_QUESTION.split(sentence, maxsplit=1)[0]
        if "?" in sentence or re.search(
            r'\b(?:if|when|once|unless|until|said|asked|heard|hope|remember|thought|before)\b|["“]',
            sentence,
        ):
            continue
        if _GROUP.search(sentence) and not attendance(view)["all_six_confirmed"]:
            return True
        person = _PERSON.match(sentence.strip())
        if person and person[1].title() in CAST:
            group = attendance(view)
            if group["around"] == "traveller" and person[1].title() not in group["within_group"]:
                return True
    return False
