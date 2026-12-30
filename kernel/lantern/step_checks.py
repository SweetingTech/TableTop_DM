"""Verify the few position changes that can leave a chosen step intact.

The comparison copy is never a turn, a speech observation or a command input.
All identities come from the two private views of the same actor.
"""

from __future__ import annotations

from collections import Counter

from cognition.expedition import travel_choices, travel_context
from domains.tabletop.dialogue import unobstructed_range
from kernel.lantern.coordination import company_in_reach
from kernel.lantern.game import CAST
from kernel.lantern.memory import STEPS
from kernel.lantern.transport import Data

_HORIZON = unobstructed_range("NORMAL") ** 2
_DETAIL = {"health", "max_health", "guarded", "status"}


def interrupted_step(oil: Data, old: Data, now: Data, reason: str) -> None:
    """Record one diagnostic per dropped paired move, never a position, name or text."""
    if not oil.get("step_line_selected"):
        return
    a, b = old["scene"], now["scene"]
    cause = reason
    if reason == "escort":
        before, after = a.get("escort") or {}, b.get("escort") or {}
        field = next(
            (
                k
                for k in (
                    "stage",
                    "outcome",
                    "waiting",
                    "mustering",
                    "near",
                    "traveller_here",
                    "witnessed_work",
                )
                if before.get(k) != after.get(k)
            ),
            "other",
        )
        cause = "escort_" + field
    elif reason == "local_scene":
        left = {p["reference"]: p for p in a["surroundings"]}
        right = {p["reference"]: p for p in b["surroundings"]}
        changes = [k for k in left if left[k] != right.get(k)]
        if left.keys() != right.keys() or any(
            left[k].get("name") != right[k].get("name") for k in changes
        ):
            cause = "visibility"
        elif any(left[k].get("name") not in CAST for k in changes):
            cause = "other_body"
        elif changes:
            cause = "party_body"
        else:
            cause = "scene_fields"
    oil["paired_refusal_" + cause] = 1


def _distance(a: Data, b: Data) -> int:
    return abs(a["x"] - b["x"]) + abs(a["y"] - b["y"])


def _ordinary(row: Data) -> bool:
    hp = row.get("health")
    return (
        not row.get("landmark")
        and not row.get("guarded")
        and row.get("status") in (None, "ACTIVE")
        and (hp is None or (hp > 0 and hp == row.get("max_health")))
    )


def _same_body(before: Data, after: Data, origin: Data) -> bool:
    a, b = before.get("position") or {}, after.get("position") or {}
    if not all(
        "x" in p
        and "y" in p
        and p.get("area") == origin["area"]
        and p.get("z", 0) == origin.get("z", 0)
        for p in (a, b)
    ):
        return False
    if _distance(a, b) != 1 or not (_ordinary(before) and _ordinary(after)):
        return False
    # A body at the inspection boundary can gain or lose all four fields.
    # Never excuse an actual change between two inspected bodies.
    if before.keys() & _DETAIL and after.keys() & _DETAIL:
        return dict(before, position=b) == after
    return all(
        before.get(k) == after.get(k)
        for k in before.keys() | after.keys()
        if k not in _DETAIL and k != "position"
    )


def comparable_step(
    old: Data, now: Data, choice: str, reply_to: str | None, *, travelling: bool = False
) -> tuple[Data, str] | None:
    """Prove a one-tile move by a known bystander or a traveller we are approaching."""
    first, last = old["scene"], now["scene"]
    job, fresh = first.get("escort") or {}, last.get("escort") or {}
    if (
        job.get("stage") not in ("outbound", "crossing", "returning", "safe", "withdrawn")
        or not old.get("speech_references")
        or not now.get("speech_references")
        or any(
            a.startswith(("Try a basic melee", "Try an arcane bolt", "Take a defensive"))
            for a in (*old["actions"], *now["actions"])
        )
    ):
        return None
    step = travel_choices(old).get(choice, "")
    if not step.startswith("Try to take one step "):
        return None
    vector = STEPS.get("MOVE " + step.split()[-1])
    if not vector:
        return None
    earlier, later = travel_context(old), travel_context(now)
    origin = earlier["position"]
    if origin != later["position"]:
        return None
    target = dict(origin, x=origin["x"] + vector[0], y=origin["y"] + vector[1])
    guest, current = job.get("traveller_here"), fresh.get("traveller_here")
    moving = job != fresh
    # Closing the gap cannot relinquish the mover's own coverage. A companion
    # already walking with us may vacate our square or step alongside us.
    # Never discount entry into the reserved origin or landing square.
    approaching = bool(
        travelling
        and not moving
        and guest
        and job.get("stage") in ("outbound", "crossing", "returning")
        and "join" in job.get("own", ())
        and not job.get("waiting")
        and not job.get("mustering")
        and guest.get("z", 0) == origin.get("z", 0)
        and _distance(target, guest) < _distance(origin, guest)
    )
    if travelling and guest and not moving:
        guards = set(company_in_reach(earlier, guest))
        present = set(company_in_reach(later, guest))
        if guards != present and (not approaching or not guards < present):
            return None
    if moving and (
        not guest
        or not current
        or guest == current
        or job.get("stage") not in ("outbound", "crossing", "returning")
        or "join" not in job.get("own", ())
        or dict(job, traveller_here=current) != fresh
        or _distance(guest, current) != 1
        or any(
            _distance(origin, p) <= 2 or _distance(target, p) >= _distance(origin, p)
            for p in (guest, current)
        )
        or company_in_reach(earlier, guest) != company_in_reach(later, current)
    ):
        return None

    busy = {q["speaker"] for q in earlier["heard"] if "?" in q["text"]}
    rows = first["surroundings"]
    counts = Counter(row.get("name") for row in rows)
    others = last["surroundings"]
    names = Counter(row.get("name") for row in others)
    keyed = {row["reference"]: row for row in others}
    adjusted = []
    guest_seen = companion = False
    for row in rows:
        ref, name = row["reference"], row.get("name")
        ident = old["speech_references"].get(ref)
        other = keyed.get(ref)
        if (
            not name
            or name in busy
            or name == reply_to
            or ref == "self"
            or counts[name] != 1
            or names[name] != 1
            or not ident
            or ident != now["speech_references"].get(ref)
            or not other
            or not _same_body(row, other, origin)
        ):
            adjusted.append(row)
            continue
        a, b = row["position"], other["position"]
        if (
            moving
            and guest
            and current
            and name == job.get("traveller")
            and all(p[k] == q[k] for p, q in ((a, guest), (b, current)) for k in ("x", "y"))
        ):
            guest_seen = True
        elif (
            name in CAST
            and (choice in STEPS or approaching)
            and all(
                p["x"] != tile["x"] or p["y"] != tile["y"]
                for p in ((b,) if approaching else (a, b))
                for tile in (origin, target)
            )
            and (
                (approaching and guest and _distance(b, guest) < _distance(a, guest))
                or not (_distance(a, origin) > 1 and _distance(b, origin) <= 1)
            )
            and (sum((a[k] - origin[k]) ** 2 for k in ("x", "y")) <= _HORIZON)
            == (sum((b[k] - origin[k]) ** 2 for k in ("x", "y")) <= _HORIZON)
        ):
            companion = True
        else:
            adjusted.append(row)
            continue
        adjusted.append(other)
    if (moving and not guest_seen) or not (guest_seen or companion):
        return None
    scene = dict(first, surroundings=adjusted, escort=fresh)
    return dict(old, scene=scene), "traveller" if guest_seen else "companion"
