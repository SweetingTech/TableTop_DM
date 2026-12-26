"""Bounded personal context for a hosted seat. Nothing here authorizes an action."""

from __future__ import annotations

import re

from kernel.lantern.game import CAST, INN
from kernel.lantern.transport import Data


def addressed(text: str, name: str, traveller: str | None = None) -> bool:
    """A leading address takes precedence over third parties mentioned in a question."""
    first = re.match(r"\s*([^,!:—]{1,64}?)\s*[,!:—]", text)
    if first:
        to = first[1].casefold()
        if to in {n.casefold() for n in CAST}:
            return to == name.casefold()
        # The player can hear a request about themselves directed at the
        # traveller. Use only the name in their own observed assignment.
        if traveller and to == traveller.casefold():
            return to == name.casefold()
    return bool(re.search(r"\b" + re.escape(name) + r"\b", text, re.I))


def remember_reply(seat: Data, ctx: Data, words: str) -> None:
    """Only pair a spoken reply with the question that was actually on the floor."""
    if words and ctx.get("asked_by") and ctx.get("question_for_you"):
        pair = dict(speaker=ctx["asked_by"], asked=ctx["question_for_you"], you_said=words)
        seat["answered"] = [*seat.get("answered", []), pair][-12:]


def conversation_context(ctx: Data, seat: Data) -> None:
    """Bring this seat's own social context to the foreground without inventing a topic."""
    if not ctx.get("job", {}).get("traveller") or ctx.get("danger"):
        return
    card = ctx.get("card") or {}
    if not any(card.get(k) for k in ("backstory", "motives", "bonds", "values")):
        return
    listeners = sorted(
        n
        for n, volume in ctx.get("likely_clear_at", {}).items()
        if n in CAST and n != ctx["name"] and volume == "normal"
    )
    if not listeners:
        return
    social: Data = {"can_talk_with": listeners}
    # A one-sided bond is neither reciprocal nor known to the other person.
    linked = [
        n
        for n in listeners
        if any(re.search(r"\b" + re.escape(n) + r"\b", b, re.I) for b in card.get("bonds", ()))
    ]
    if linked:
        social["in_your_bonds"] = linked
    if not ctx.get("question_for_you"):
        # A milestone can retire a directive without erasing whom we spoke to.
        # Recall only a reply we actually gave, never revive the old request.
        previous = next(
            (pair for pair in reversed(seat.get("answered", ())) if pair["speaker"] in listeners),
            None,
        )
        if previous and previous not in ctx.get("earlier_exchange", ()):
            social["past_reply"] = dict(to=previous["speaker"], you_said=previous["you_said"])
        # Work is already masked for this actor. A settled issue can matter
        # socially even when it is no longer an action for the party to take.
        for work in reversed(ctx["job"].get("witnessed_work", ())):
            if work.get("worker") in listeners and work.get("completed"):
                social["you_saw"] = {k: work[k] for k in ("worker", "completed")}
                break
    ctx["conversation"] = social


def focus(ctx: Data, seat: Data) -> str:
    """Retrieve by speaker from masked exchanges, by subject from the private index."""
    exchanges = [
        pair for pair in seat.get("answered", []) if pair not in seat.get("exchange_start", ())
    ]
    speaker = ctx.get("asked_by")
    if speaker:
        ctx["earlier_exchange"] = [pair for pair in exchanges if pair["speaker"] == speaker][-2:]
        return str(ctx["question_for_you"])
    if ctx.get("discussion"):
        nearby = ctx.get("companions_nearby", [])
        ctx["earlier_exchange"] = [pair for pair in exchanges if pair["speaker"] in nearby][-2:]
        ctx["said_to_you"] = [
            line
            for line in ctx["heard"]
            if line["speaker"] in nearby
            and "?" not in line["text"]
            and addressed(line["text"], ctx["name"], ctx.get("job", {}).get("traveller"))
        ][-2:]
    return " ".join([ctx.get("destination", ""), *ctx["here"], *ctx.get("recent_actions", [])[-1:]])


def for_model(ctx: Data) -> Data:
    """Keep the full observation for revalidation, but separate old leads from live work."""
    if "journey_memory" not in ctx:
        return ctx
    scene = dict(ctx)
    if ctx["job"].get("settled"):
        # A former scout report or failed check is history. Leave the receipts
        # in the ledger, and give active planning the current resolution.
        job = dict(ctx["job"])
        job.pop("scouted", None)
        if "witnessed_work" in job:
            job["witnessed_work"] = [
                work
                for work in job["witnessed_work"]
                if "safe passage" in work["completed"] or "Regrouped" in work["completed"]
            ]
        scene["job"] = job
    if speaker := ctx.get("asked_by"):
        scene["heard"] = [
            line
            for line in ctx["heard"]
            if line["speaker"] == speaker
            and ("?" not in line["text"] or line["text"] == ctx["question_for_you"])
        ]
        scene["older_memories"] = [
            row for row in ctx.get("older_memories", []) if "?" not in row["text"]
        ]
        scene.pop("your_last_lines", None)
        scene.pop("overheard_lead", None)
    if ctx["journey_memory"]["stage"] in ("return", "closed"):
        job = dict(scene["job"])
        job.pop("notice", None)
        if not speaker:
            for key in ("witness", "discovery"):
                job.pop(key, None)
        scene["job"] = job
        scene.pop("overheard_lead", None)
        if not speaker:
            scene["heard"] = ctx["heard"][-2:]
    if ctx["journey_memory"]["stage"] == "closed" and ctx.get("discussion"):
        # The inn is a possible destination, never evidence that we got there.
        for key in ("destination", "suggested_route", "current_trip", "places"):
            scene.pop(key, None)
        scene["current_location"] = {
            "landmarks_here": ctx["here"],
            "at_the_hearth": INN in ctx["here"],
        }
        where = ", ".join(ctx["here"]) or "between landmarks"
        if ctx["job"].get("traveller"):
            scene["goal"] = (
                f"The outing is ending. Your present location is {where}. Reflect on what you "
                "witnessed."
            )
            return scene
        scene["goal"] = f"The delivery is over. Your present location is {where}."
        if INN not in ctx["here"]:
            scene["goal"] += " You are away from the hearth, even though the oil has arrived."
    return scene


def remember_crossings(ctx: Data, seat: Data) -> None:
    """Keep actual stops across loss of sight, new work and changes of leg."""
    pos = ctx["position"]
    trail = seat.setdefault("working", {}).setdefault("stops", [])
    level = [pos.get("area"), pos.get("z", 0)]
    if trail and trail[-1][:2] != level:
        trail.clear()
    if len(ctx["here"]) == 1:
        stop = [*level, pos["x"], pos["y"], ctx["here"][0]]
        if not trail or trail[-1] != stop:
            trail.append(stop)
            del trail[:-8]
    if len(trail) < 3 or trail[-3] != trail[-1]:
        return
    for p in ctx["places"]:
        if [*level, p["x"], p["y"], p["name"]] != trail[-2]:
            continue
        if p["action"] == ctx["suggested_route"] or p.get("toward_waypoint"):
            continue
        p["repeat_crossing"] = True
        ctx["journey_memory"]["recent_stops"] = [s[-1] for s in trail]
        ctx["goal"] += (
            f" You already went from {trail[-1][-1]} to {p['name']} and back. "
            "Check what changed and where you want to go before repeating that trip."
        )


def orient(ctx: Data, seat: Data, closing: bool, options: list[str]) -> None:
    """Compare reached places with the current leg. Route keys change between observations."""
    job = ctx["job"]
    stage = job.get("stage", "search")
    if closing:
        stage = "closed"
    elif job.get("carrying") or job.get("returned") or job.get("saw_empty_shelter"):
        stage = "return"
    elif job.get("discovery"):
        stage = "recovery"
    # A new objective or our own successful work starts a new leg. A different
    # passer-by in the scene does not erase the trail.
    pos = ctx["position"]
    leg = [pos.get("area"), pos.get("z", 0), stage, ctx["destination"], job.get("carrying")]
    if leg != seat.get("leg"):
        seat["leg"] = leg
        seat.pop("arrivals", None)
        seat.pop("route_check", None)
        seat.pop("footprints", None)
    arrivals = seat.get("arrivals", [])
    for place in ctx["here"]:
        if not arrivals or arrivals[-1] != place:
            arrivals = [*arrivals, place][-8:]
    seat["arrivals"] = arrivals
    steps = seat.get("footprints", [])
    ctx["recent_steps"] = steps[-6:]
    point = [pos["x"], pos["y"]]
    memory = dict(stage=stage, reached_in_order=arrivals, revisiting=point in steps)
    ctx["journey_memory"] = memory
    if closing or ctx["danger"]:
        seat.pop("route_check", None)
        return
    via = next((p for p in ctx["places"] if p["action"] == ctx["suggested_route"]), None)
    if ctx["destination"] in ctx["here"]:
        via = pos
    if via:

        def distance(p: Data) -> int:
            return abs(p["x"] - via["x"]) + abs(p["y"] - via["y"])

        for place in ctx["places"]:
            place["toward_waypoint"] = distance(place) < distance(pos)
            if place["name"] in arrivals and not place["toward_waypoint"]:
                place["retrace"] = True
        retracing = []
        for direction, dx, dy in (
            ("west", -1, 0),
            ("east", 1, 0),
            ("north", 0, -1),
            ("south", 0, 1),
        ):
            if "MOVE " + direction not in options:
                continue
            x, y = pos["x"] + dx, pos["y"] + dy
            if [x, y] in steps and distance(dict(x=x, y=y)) > distance(pos):
                retracing.append("MOVE " + direction)
        if retracing:
            memory["away_over_old_ground"] = retracing
    check = seat.get("route_check")
    if check and check["origin"] == point:
        memory["reconsider"] = check["place"]
    else:
        seat.pop("route_check", None)


def reconsider_return(seat: Data, ctx: Data, action: str) -> bool:
    """Offer one fresh choice before repeating a completed leg. Never choose a replacement."""
    if "journey_memory" not in ctx or not action.startswith(("GO ", "MOVE ")):
        return False
    if seat.pop("route_check", None):
        return False
    place = next((p for p in ctx["places"] if p["action"] == action), None)
    if place and (place.get("retrace") or place.get("repeat_crossing")):
        back = place["name"]
    elif action in ctx["journey_memory"].get("away_over_old_ground", []):
        back = action
    else:
        return False
    pos = ctx["position"]
    seat["route_check"] = dict(origin=[pos["x"], pos["y"]], place=back)
    return True


def departure(ctx: Data, action: str) -> Data | None:
    """Identify an outward choice at a completed gathering, independent of route keys."""
    if not ctx.get("job", {}).get("at_gathering") or ctx.get("danger"):
        return None
    origin = ctx["position"]
    meeting = ctx["job"].get("traveller_here") or origin
    if action.startswith("GO "):
        place = next((p for p in ctx["places"] if p["action"] == action), None)
        if not place:
            return None
        name, x, y = place["name"], place["x"], place["y"]
    elif action.startswith("MOVE "):
        dx, dy = {
            "MOVE north": (0, -1),
            "MOVE south": (0, 1),
            "MOVE west": (-1, 0),
            "MOVE east": (1, 0),
        }[action]
        name, x, y = action, origin["x"] + dx, origin["y"] + dy
    else:
        return None
    if abs(x - meeting["x"]) + abs(y - meeting["y"]) <= 1:
        return None
    return dict(origin=origin, target=name, x=x, y=y, stage=ctx["journey_memory"]["stage"])
