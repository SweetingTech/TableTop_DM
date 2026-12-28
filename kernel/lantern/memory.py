"""Private, checkpointed knowledge. A recollection is never a command or a sighting."""

from __future__ import annotations

from collections import Counter

from cognition.expedition import travel_context
from kernel.lantern.transport import Data

STEPS = {"MOVE north": (0, -1), "MOVE south": (0, 1), "MOVE east": (1, 0), "MOVE west": (-1, 0)}
ENDED = {"safe", "withdrawn", "lost", "declined", "surrendered"}


def retire(seat: Data) -> None:
    """Retain the biography, private credentials and counters, not an earlier conversation."""
    for key in (
        "working",
        "travelling",
        "trip_revision",
        "trip_echo",
        "control_ref",
        "departure",
        "rally_check",
        "confirmed_exit",
        "walking_topic",
        "escort_stage",
        "escort_window",
        "expired_prefix",
        "escort_intention",
        "seen_volunteers",
        "last_sighting",
        "contact",
        "reviewing",
        "follow_up",
        "blocked",
        "act_next",
        "footprints",
        "recent_lines",
        "recent_work",
        "exchanges",
        "discussion_attempts",
        "last_question",
        "pending_replies",
        "focused_occurrence",
        "settled_occurrences",
        "seen_questions",
        "answered",
        "leg",
        "arrivals",
        "route_check",
        "saw_empty_shelter",
        "reports",
        "revisit_exchange",
        "recheck_company",
        "defer_discussion",
        "exchange_start",
        "line_start",
    ):
        seat.pop(key, None)


def bind(s: Data, name: str, view: Data | None = None) -> None:
    """A saved identity is local to its table, body and lineage, independent of model."""
    seat = s["seats"][name]
    scope = s.get("scope", {})
    owner = [
        s.get("id"),
        name,
        seat.get("entity"),
        *(scope.get(k) for k in ("world_id", "branch_id", "run_id")),
    ]
    character = (view or {}).get("character_ref")
    if "mind_owner" in seat and (
        seat["mind_owner"] != owner
        or (character and seat.get("character_ref", character) != character)
    ):
        retire(seat)
        for key in (
            "long_term",
            "promise_history",
            "promise_serial",
            "visited",
            "at",
            "character_ref",
        ):
            seat.pop(key, None)
    seat["mind_owner"] = owner
    if character:
        seat["character_ref"] = character
    if control := (view or {}).get("control_ref"):
        # A returning character knows the trip and the conversation. The new
        # controller has to choose whether to act on any of those memories.
        if seat.get("control_ref") != control:
            for field in (
                "travelling",
                "trip_revision",
                "trip_echo",
                "follow_up",
                "reviewing",
                "confirmed_exit",
                "act_next",
                "blocked",
                "walking_topic",
            ):
                seat.pop(field, None)
            seat.get("working", {}).pop("formation", None)
        seat["control_ref"] = control


def _place(pos: Data, row: Data) -> Data:
    return dict(area=pos.get("area"), z=pos.get("z", 0), name=row["name"], x=row["x"], y=row["y"])


def _distance(pos: Data, goal: Data) -> int:
    return abs(goal["x"] - pos["x"]) + abs(goal["y"] - pos["y"])


def _closer(pos: Data, goal: Data, options: list[str]) -> list[str]:
    return [
        label
        for label, (dx, dy) in STEPS.items()
        if label in options
        and _distance(dict(x=pos["x"] + dx, y=pos["y"] + dy), goal) < _distance(pos, goal)
    ]


def observe_memory(seat: Data, view: Data, ctx: Data, options: list[str], *, closing: bool) -> None:
    """Only an identified private landmark can teach a coordinate, including a visit."""
    if "position" not in ctx:
        return
    pos = ctx["position"]
    long = seat.setdefault("long_term", {})
    known = long.setdefault("places", [])
    working = seat.setdefault("working", {})
    local = [p for p in known if p["area"] == pos.get("area") and p["z"] == pos.get("z", 0)]
    rows = view["scene"].get("destinations", [])
    if check := working.get("heading_check"):
        matches_heading = [r for r in rows if r["name"] == check["place"]]
        if (
            not closing
            and pos == check["origin"]
            and len(matches_heading) == 1
            and [matches_heading[0]["x"], matches_heading[0]["y"]] == check["target"]
        ):
            ctx["heading_check"] = check
        else:
            working.pop("heading_check")
    names = Counter(r["name"] for r in rows)
    for r in rows:
        fact = _place(pos, r)
        if fact not in known:
            known.append(fact)
            local.append(fact)
    job = ctx.get("job", {})
    stage = job.get("stage")
    if job.get("traveller") and not closing:
        trail = working.setdefault("visited_tiles", [])
        if trail and (
            trail[-1].get("area") != pos.get("area") or trail[-1].get("z", 0) != pos.get("z", 0)
        ):
            trail.clear()
        if not trail or trail[-1] != pos:
            trail.append(dict(pos))
            del trail[:-12]
        if len(trail) >= 3 and trail[-3] == pos and not ctx.get("danger"):
            ctx["recent_return"] = {
                "visits": trail.count(pos),
                "came_back_from": [trail[-2]["x"], trail[-2]["y"]],
                "would_repeat": [
                    k
                    for k, (dx, dy) in STEPS.items()
                    if k in options
                    and (pos["x"] + dx, pos["y"] + dy) == (trail[-2]["x"], trail[-2]["y"])
                ],
            }
    if traveller := job.get("traveller_here"):
        working["contact_position"] = _place(pos, dict(traveller, name=job["traveller"]))
    if "unconfirmed_trip" in working and not closing:
        ctx["unconfirmed_trip"] = working["unconfirmed_trip"]
    if stage in ENDED and job.get("traveller"):
        outcome = dict(traveller=job["traveller"], outcome=stage)
        if outcome not in long.setdefault("outcomes", []):
            long["outcomes"].append(outcome)
        working.pop("assignment", None)
    elif job.get("traveller") and "join" in job.get("own", []) and stage != "separated":
        working["assignment"] = dict(traveller=job["traveller"], stage=stage)
    if long.get("outcomes"):
        ctx["past_outcomes"] = long["outcomes"][-3:]
    if "assignment" in working:
        ctx["last_known_assignment"] = dict(working["assignment"])
    if closing:
        return
    plan = working.get("trip")
    if plan and (
        any(r["here"] and _place(pos, r) == plan for r in rows)
        or (
            job.get("at_gathering")
            and ctx.get("destination") == plan["name"]
            and plan in local
            and _distance(pos, plan) <= 1
        )
    ):
        previous = working.pop("last_step_from", None)
        if (
            previous
            and job.get("traveller")
            and _distance(pos, plan) == 0
            and previous.get("area") == pos.get("area")
            and previous.get("z", 0) == pos.get("z", 0)
        ):
            delta = (pos["x"] - previous["x"], pos["y"] - previous["y"])
            step = next((k for k, offset in STEPS.items() if offset == delta), None)
            if step:
                working["arrival"] = dict(place=plan, step=step)
        working.pop("trip")
        working.pop("diversion", None)
        plan = None
    arrival = working.get("arrival")
    if arrival:
        if plan or not any(r["here"] and _place(pos, r) == arrival["place"] for r in rows):
            working.pop("arrival")
        else:
            ctx["just_reached"] = arrival
    # Talking, waiting and an NPC completing their leg cannot silently abandon our trip.
    if plan:
        ctx["personal_destination"] = plan["name"]
    if ctx.get("danger") or stage in {"standoff", "lost", "declined", "surrendered"}:
        return
    if (meeting := ctx.get("rendezvous")) and not meeting["gathered"]:
        # An old personal trip must not be the only set of directions in
        # the menu. A known meeting point is an option, never a command.
        spots = [p for p in local if p["name"] == meeting["place"]]
        if len(spots) == 1 and names[meeting["place"]] <= 1:
            meeting["steps_away"] = _distance(pos, spots[0])
            meeting["closer_steps"] = _closer(pos, spots[0], options)
        if plan and plan["name"] != meeting["place"]:
            meeting["different_personal_trip"] = plan["name"]
    target = plan["name"] if plan else ctx.get("destination")
    if not target or (not plan and job.get("at_gathering")):
        return
    matches = [p for p in local if p["name"] == target]
    if not matches and job.get("traveller") and not plan:
        # Knowing the itinerary is different from knowing where each stop is.
        # A witness can approach the traveller even before volunteering.
        ctx["unknown_destination"] = target
        contact = working.get("contact_position")
        if (
            contact
            and contact["name"] == job["traveller"]
            and contact["area"] == pos.get("area")
            and contact["z"] == pos.get("z", 0)
        ):
            ctx["contact_bearing"] = dict(
                person=job["traveller"],
                visible=bool(traveller),
                steps_toward_last_sighting=_closer(pos, contact, options),
            )
        return
    if len(matches) != 1 or names[target] > 1 or plan and matches[0] != plan:
        return
    goal = matches[0]
    distance = _distance(pos, goal)
    if distance == 0 and names[target]:
        return
    ctx["wayfinding"] = dict(
        place=target,
        last_seen=[goal["x"], goal["y"]],
        in_sight=bool(names[target]),
        steps_away=distance,
        closer_steps=_closer(pos, goal, options),
    )
    if working.get("diversion"):
        ctx["wayfinding"]["considered_detour"] = working["diversion"]["step"]


def reconsider_rally(seat: Data, ctx: Data, action: str) -> bool:
    """Give someone at a meeting one chance to notice a side trip over new ground."""
    previous = seat.pop("rally_check", None)
    if not (rally := ctx.get("rally")) or ctx.get("danger"):
        return False
    if ctx.get("selected_intention", seat.get("escort_intention")) == "act independently":
        return False
    pos = ctx["position"]
    meeting = pos if rally["before_crossing"] else ctx["job"]["traveller_here"]
    if action.startswith("GO "):
        place = next((p for p in ctx["places"] if p["action"] == action), None)
        if not place or place["name"] == rally["meeting"]:
            return False
        if not rally["before_crossing"] and place["name"] == rally["onward"]:
            return False
        target = _place(pos, place)
    elif action in STEPS:
        dx, dy = STEPS[action]
        target = dict(pos, name=action, x=pos["x"] + dx, y=pos["y"] + dy)
        onward = [p for p in ctx["places"] if p["name"] == rally["onward"]]
        if (
            not rally["before_crossing"]
            and len(onward) == 1
            and _distance(target, onward[0]) < _distance(pos, onward[0])
        ):
            return False
    else:
        return False
    if _distance(target, meeting) <= _distance(pos, meeting):
        return False
    mark = dict(
        origin=pos,
        target=target,
        rally={k: v for k, v in rally.items() if k != "considering_departure"},
    )
    if previous == mark:
        seat.pop("route_check", None)
        return False
    seat["rally_check"] = mark
    return True


def reconsider_detour(seat: Data, ctx: Data, action: str) -> bool:
    """Ask once about an unexplained reversal. A second choice is entirely the player's."""
    working = seat.get("working", {})
    prior = working.pop("diversion", None)
    guide = ctx.get("wayfinding")
    arrival = ctx.get("just_reached")
    if (
        arrival
        and action == arrival["step"]
        and not ctx.get("danger")
        and ctx["job"].get("stage") not in {"standoff", "lost", "declined", "surrendered"}
        and not ctx["job"].get("at_gathering")
        and action not in ctx.get("steps_toward_traveller", ())
        and action not in (guide or {}).get("closer_steps", ())
    ):
        if arrival.get("rechecked"):
            return False
        working["arrival"] = dict(arrival, rechecked=True)
        return True
    if (
        not guide
        or not working.get("trip")
        or action not in STEPS
        or action in ctx.get("steps_toward_traveller", ())
        or ctx.get("danger")
        or ctx.get("job", {}).get("at_gathering")
        or not guide["closer_steps"]
        or action in guide["closer_steps"]
    ):
        return False
    mark = dict(step=action, from_tile=ctx["position"], destination=working["trip"])
    if mark == prior:
        # The same voluntary reversal has already had its second look.
        seat["route_check"] = {
            "origin": [ctx["position"]["x"], ctx["position"]["y"]],
            "place": action,
        }
        return False
    working["diversion"] = mark
    return True


def accepted_trip(seat: Data, view: Data, action: str) -> None:
    """Record the destination bound to an accepted move, never its transient route key."""
    if not action.startswith("GO "):
        return
    ctx = travel_context(view)
    row = next((r for r in ctx["places"] if r["action"] == action), None)
    if row:
        seat.setdefault("working", {})["trip"] = _place(ctx["position"], row)
