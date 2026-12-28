"""Personal reports and coordination. No party member can read another seat's memory."""

from __future__ import annotations

import re

from cognition.activities import Formation
from cognition.expedition import PARTY_ACTIONS, travel_choices, travel_context
from domains.tabletop.convoy import ACTIONS, PREFIX
from kernel.lantern.attendance import attendance, unsupported_arrival
from kernel.lantern.conversation_memory import handles, questions
from kernel.lantern.exchanges import social_target
from kernel.lantern.game import CAST
from kernel.lantern.recall import addressed, orient, remember_crossings
from kernel.lantern.shipment import conversation
from kernel.lantern.transport import Data

INTENTIONS = ("stay alongside", "go ahead", "bring people together", "act independently")


def formation_option(view: Data, ctx: Data, options: list[str]) -> tuple[Formation, str] | None:
    """Offer continuing contact only with a unique, observed, live partner on this leg."""
    job = ctx["job"]
    guest = job.get("traveller_here")
    if (
        not guest
        or "join" not in job.get("own", ())
        or ctx["danger"]
        or job.get("stage") not in ("outbound", "crossing", "returning")
        or job.get("mustering")
        or job.get("waiting")
        or ctx.get("rally")
        or ctx.get("question_for_you")
        or ctx.get("discussion")
        or ctx.get("prior_promise")
        or ctx.get("available_promise")
        or ctx.get("recent_return")
        or ctx.get("personal_destination")
        or view["scene"].get("physical_wait")
    ):
        return None
    matches = [
        row
        for row in view["scene"]["surroundings"]
        if row.get("name") == job["traveller"] and row["reference"] != "self"
    ]
    if len(matches) != 1:
        return None
    row = matches[0]
    identity = view.get("speech_references", {}).get(row["reference"])
    origin = ctx["position"]
    pos = row.get("position") or {}
    if (
        not identity
        or row.get("landmark")
        or row.get("status") not in (None, "ACTIVE")
        or (row.get("health") is not None and row["health"] <= 0)
        or pos.get("area") != origin["area"]
        or pos.get("z", 0) != origin.get("z", 0)
        or any(pos.get(k) != guest[k] for k in ("x", "y"))
    ):
        return None
    formation = Formation(
        identity, origin["area"], origin.get("z", 0), job["stage"], view.get("speech_revision")
    )
    step = formation.next_step((origin["x"], origin["y"]), (guest["x"], guest["y"]), options)
    return (formation, step) if step else None


def remember_intention(seat: Data, ctx: Data) -> None:
    """Accept private intent only with a confirmed choice. Never enqueue an action."""
    if (meeting := ctx.get("rendezvous")) and ctx.get("meeting_choice") in ("meet", "separate"):
        seat.setdefault("working", {})["meeting"] = dict(
            place=meeting["place"], choice=ctx["meeting_choice"]
        )
    if "responsibility" in ctx and ctx.get("selected_intention") in INTENTIONS:
        seat["escort_intention"] = ctx["selected_intention"]


def company_in_reach(ctx: Data, traveller: Data) -> list[str]:
    """Presence near the visible traveller, without assigning anyone a role."""
    names = [row["name"] for row in ctx["nearby"]]
    return sorted(
        row["name"]
        for row in ctx["nearby"]
        if row["name"] in CAST
        and names.count(row["name"]) == 1
        and not row.get("unavailable")
        and row["position"].get("z", 0) == ctx["position"].get("z", 0)
        and sum(abs(row["position"][k] - traveller[k]) for k in ("x", "y")) <= 2
    )


def responsibility(ctx: Data, seat: Data, closing: bool) -> None:
    """Reconstruct a volunteer's duty from their own deeds and witnessed work."""
    job = ctx["job"]
    stage = job.setdefault("stage", "separated")
    if stage in {"safe", "withdrawn", "lost", "declined", "surrendered"}:
        for key in ("escort_intention", "seen_volunteers", "contact"):
            seat.pop(key, None)
        return
    if closing or "join" not in job["own"]:
        return

    seen = set(seat.get("seen_volunteers", []))
    for work in job.get("witnessed_work", []):
        if (
            work["worker"] in CAST
            and work["worker"] != ctx["name"]
            and work["completed"]
            in {
                "Joined the escort.",
                "Took a protective position beside the traveller.",
                "Prepared to assist another escort.",
                "Asked the traveller to wait for the others.",
                "Scouted an armed roadblock at the crossing.",
                "Regrouped with the traveller for the last leg.",
            }
        ):
            seen.add(work["worker"])
    seat["seen_volunteers"] = sorted(seen)
    duty = ctx["responsibility"] = dict(
        volunteered_for=job["traveller"],
        your_intention=seat.get("escort_intention", "undecided"),
        witnessed_volunteers=sorted(seen),
        last_contact=seat.get("contact", "unknown"),
    )
    traveller = job.get("traveller_here")
    if not traveller:
        duty["contact"] = "out of sight"
    else:
        gap = sum(abs(ctx["position"][k] - traveller[k]) for k in ("x", "y"))
        duty["contact"] = "in reach" if gap <= 2 else "out of reach"
        nearby = company_in_reach(ctx, traveller)
        duty["visible_companions_in_reach"] = nearby
        duty["visible_volunteers_in_reach"] = [name for name in nearby if name in seen]
        if gap >= 2 and not duty["visible_volunteers_in_reach"]:
            ctx["goal"] += (
                " You cannot confirm another volunteer is in reach. Leaving may strand "
                "the traveller. Consider a handoff, waiting or closing the gap."
            )
        if stage in ("crossing", "outbound", "returning") and not job.get("mustering"):
            # The destination belongs to the traveller. Keep every legal route
            # available without recommending a race to the end of the leg.
            ctx["suggested_route"] = None
            ctx["goal"] += (
                " The destination is the traveller's goal. Your responsibility continues "
                "on the road even after a rally or reaching the destination yourself."
            )
    seat["contact"] = duty["contact"]


def alongside(ctx: Data) -> list[str]:
    """Only named companions the observer sees on their own tile."""
    here = ctx["position"]
    return sorted(
        row["name"]
        for row in ctx["nearby"]
        if row["name"] in CAST
        and all(row["position"].get(k) == here[k] for k in ("area", "x", "y"))
        and row["position"].get("z", 0) == here.get("z", 0)
    )


def escort_spacing(ctx: Data, options: list[str]) -> None:
    """Give a volunteer the geometry of their own choice, including a one-step return."""
    job = ctx["job"]
    traveller = job.get("traveller_here")
    if (
        not traveller
        or "join" not in job["own"]
        or job.get("stage") not in ("outbound", "crossing", "returning")
    ):
        return
    pos = ctx["position"]
    dx, dy = traveller["x"] - pos["x"], traveller["y"] - pos["y"]
    steps = abs(dx) + abs(dy)
    closer = []
    if dx:
        closer.append("MOVE east" if dx > 0 else "MOVE west")
    if dy:
        closer.append("MOVE south" if dy > 0 else "MOVE north")
    ctx["escort_distance"] = steps
    ctx["steps_toward_traveller"] = [k for k in closer if k in options]
    if steps > 2:
        ctx["goal"] += (
            f" You are {steps} steps from {job['traveller']}, outside escort range. "
            "Your arrival does not bring the traveller with you. If you want to close "
            "the gap, steps_toward_traveller offers individual steps. You can also "
            "coordinate with someone nearby or pursue your own plan."
        )
    elif steps == 2:
        ctx["goal"] += (
            " You are at the edge of escort range. Another step away breaks contact. "
            "You can wait for the traveller, stay alongside or go ahead independently."
        )


def obsolete_draft(view: Data, words: str) -> bool:
    """Catch unambiguous present-tense coordination mistakes on the fresh menu.

    Applies only to hosted drafts. Reports, questions about other destinations,
    reminiscences and human or peer-authored speech remain available.
    """
    job = view["scene"].get("escort")
    if not job:
        return False
    line = words.strip().casefold().replace("’", "'")
    if unsupported_arrival(view, line):
        return True
    if (
        job.get("stage") == "crossing"
        and job.get("mustering") is False
        and re.search(
            r"\b(?:before we (?:start the crossing|set out)|"
            r"princess\b[^?!.]*\bwhenever you're ready to walk)\b"
            r"(?:[.!?,—]|$)",
            line,
        )
        and not re.search(r"\b(?:said|asked|was|were|had|remember)\b", line)
    ):
        return True
    if job.get("stage") in ("crossing", "safe") and re.match(
        r"^(?:captain[,!]?\s+)?(?:name your (?:toll|price|terms)\b|"
        r"what (?:is|are) your (?:toll|terms)\?|"
        r"we (?:still )?(?:must|need to) (?:secure|negotiate|ensure) safe passage[.!]?$)",
        line,
    ):
        return True
    match = re.match(
        r"^(\w+(?:(?:,\s*(?:and\s+)?|\s+and\s+)\w+)*)\s+(?:is|are)\s+"
        r"(?:still\s+)?(?:on (?:the|their|his|her) way|missing|not here yet)"
        r"(?=$|[.!,—;]|\s+[—-])",
        line,
    )
    if not match:
        return False
    names = set(re.findall(r"\w+", match[1])) - {"and"}
    present = {name.casefold() for name in alongside(travel_context(view))}
    return bool(names) and names <= present


def share(ctx: Data, seat: Data) -> None:
    """Keep speaker attribution even after an older line leaves the immediate window."""
    reports = seat.setdefault("reports", [])
    for line in ctx["heard"]:
        if line.get("speaker") not in CAST or line["speaker"] == ctx["name"]:
            continue
        report = dict(speaker=line["speaker"], text=line["text"])
        if report not in reports:
            reports.append(report)
    del reports[:-24]
    # A useful remark from a separated scout survives more recent chatter.
    latest = {r["speaker"]: r for r in reports}
    ctx["companion_reports"] = list(latest.values())
    if "responsibility" in ctx:
        # Preserve the paired conversation even after the immediate window
        # rolls over. A reply can be a refusal, and never transfers authority.
        ctx["exchanges_this_leg"] = [
            pair for pair in seat.get("answered", []) if pair not in seat.get("exchange_start", [])
        ][-3:]
        if reports:
            ctx["heard_plans"] = [
                line
                for line in reports
                if "?" in line["text"]
                or re.search(
                    r"\b(?:I['’]ll|I will|let['’]s|we can|I can|I won't)\b", line["text"], re.I
                )
            ][-4:]
    ctx["goal"] += " Companion reports are fallible. Compare them with your own observations."
    if not ctx.get("job", {}).get("traveller"):
        ctx["goal"] += (
            " Consider covering a gap or agreeing where to regroup. A role is voluntary. "
            "Avoid duplicating completed work unless you have a reason to doubt the report."
        )


def advance_topic(ctx: Data, seat: Data, stage: str, view: Data) -> None:
    """Retire old exchanges only when this seat learns a new objective."""
    # The peer supplies a rolling window, sometimes with a now-unidentified
    # speaker. Track the overlap so a fresh question on the new leg survives.
    earlier = seat.get("escort_window", [])
    refs = handles(view, ctx["heard"])
    window = (
        [row["occurrence"] for row in refs] if refs else [line["text"] for line in ctx["heard"]]
    )
    overlap = next(
        (n for n in range(min(len(earlier), len(window)), 0, -1) if earlier[-n:] == window[:n]),
        0,
    )
    expired = max(0, seat.get("expired_prefix", 0) - (len(earlier) - overlap))
    if stage != "separated":
        previous = seat.get("escort_stage")
        if previous and previous != stage:
            expired = overlap
            # The old mission window expires, but an unanswered personal question
            # is still the same exchange. conversation() checks presence anew.
            pending = [
                q
                for q in seat.pop("pending_replies", [])
                if "?" in q["text"] and social_target(q, ctx.get("job", {}))
            ]
            if pending:
                seat["pending_replies"] = pending
            for key in ("seen_questions", "reports", "defer_discussion"):
                seat.pop(key, None)
            seat["exchange_start"] = list(seat.get("answered", []))
            seat["line_start"] = list(seat.get("recent_lines", []))
            seat.pop("travelling", None)
            ctx["current_trip"] = None
        seat["escort_stage"] = stage
    seat.update(escort_window=window, expired_prefix=expired)
    ctx["heard"] = ctx["heard"][expired:]


def escort_plan(
    view: Data, seat: Data, name: str, closing: bool
) -> tuple[Data, list[str], tuple[str, str]]:
    ctx = travel_context(view)
    job = dict(view["scene"].get("escort", {}))
    if not job:
        raise ValueError("Missing escort observation")
    for field in ("your_tasks", "opportunities", "nearby_offers"):
        ctx.pop(field, None)
    stage = job.get("stage", "separated")
    # Losing sight cannot undo a resolution this player already observed.
    # Do not reconstruct the traveller's current position or other witnesses.
    if stage == "separated" and seat.get("escort_stage") in ("safe", "withdrawn"):
        stage = job["stage"] = seat["escort_stage"]
    if stage != "separated" and seat.get("escort_stage") != (
        "muster" if job.get("mustering") else stage
    ):
        seat.pop("revisit_exchange", None)
        seat.pop("departure", None)
    advance_topic(ctx, seat, "muster" if job.get("mustering") else stage, view)
    if job.get("traveller_here"):
        seat["last_sighting"] = dict(position=job["traveller_here"], stage=stage)
    elif seat.get("last_sighting"):
        job["last_sighting"] = seat["last_sighting"]
    start, checkpoint, destination = job["route"]
    muster = stage == "crossing" and job.get("mustering") and destination not in ctx["here"]
    target = {
        "returning": start,
        "crossing": checkpoint if muster else destination,
        "safe": destination,
        "withdrawn": start,
    }.get(stage, checkpoint)
    if stage == "separated":
        target = (
            destination if job.get("last_sighting", {}).get("stage") == "crossing" else checkpoint
        )
    options = [
        action
        for action in travel_choices(view)
        if action.startswith(
            (PREFIX, "GO ", "MOVE ", "Try to mend", "Take a defensive", *PARTY_ACTIONS)
        )
    ]
    if (
        seat.get("act_next")
        and not closing
        and view["speech_actions"]
        and not ctx["danger"]
        and not seat.get("follow_up")
        and stage != "standoff"
    ):
        # The one-action gap prevents monologues. A new question from a
        # present companion is a different turn, not a second monologue.
        present = {
            row["name"]
            for row in ctx["nearby"]
            if row["name"] in CAST
            and row["name"] != name
            and row["position"].get("z", 0) == ctx["position"].get("z", 0)
            and sum((row["position"][k] - ctx["position"][k]) ** 2 for k in ("x", "y")) <= 64
        }
        if any(
            q.get("speaker") in present
            and "?" in q["text"]
            and addressed(q["text"], name, job.get("traveller"))
            and q not in seat.get("seen_questions", ())
            and q not in seat.get("pending_replies", ())
            and (q.get("occurrence") or q["text"] != seat.get("last_question"))
            for q in questions(view, dict(ctx, name=name, job=job))
        ):
            seat.pop("act_next", None)
            ctx["incoming_question"] = True
    if view["speech_actions"] and (closing or not seat.get("act_next")):
        options.append("say")
    options.append("WAIT")
    route = next((p["action"] for p in ctx["places"] if p["name"] == target), None)
    goal = f"{job['traveller']} travels via {checkpoint} to {destination}. "
    if "decline" in job["own"]:
        goal += "You declined. You are free to go your own way. "
    elif "join" in job["own"]:
        goal += "You volunteered. You may stay with the traveller or act independently. "
    elif (join := PREFIX + ACTIONS["join"]) in options:
        goal += (
            "You have not joined. Saying you will help does not join the escort. "
            f"Compare your own words with your actions. You can choose {join}, "
            "decline or remain independent. "
        )
    else:
        goal += "Participation is voluntary. "
    if stage not in ("safe", "withdrawn", "lost", "declined", "surrendered"):
        goal += "The traveller walks with a volunteer within two steps. GO travels. WAIT stays. "
    goal += " " + {
        "outbound": f"The first meeting point is {checkpoint}. Compare roles with those here.",
        "standoff": "An armed band demands the traveller. Guard and scouting reduce risk. "
        "Assistance helps another's roll. Repeated failures risk capture. Withdrawal or "
        "surrender takes a majority.",
        "crossing": "Passage is secured. The confrontation is over. "
        + (
            f"Regroup at {checkpoint}. A volunteer within two steps can Rally. "
            "Once rallied, WAIT beside the traveller for the others or choose to go ahead."
            if muster
            else (
                f"The traveller has left {checkpoint}. The last leg is underway. "
                if job.get("mustering") is False
                else ""
            )
            + f"The final meeting point is {destination}. Allow others to catch up."
        ),
        "lost": "The escort has failed.",
        "surrendered": "The company surrendered.",
        "declined": "The invitation has closed.",
        "returning": "The group voted to withdraw. The traveller needs company going back.",
        "separated": "You have lost sight of the traveller. Check reports and where you last "
        "saw them before deciding where to meet.",
    }.get(stage, "")
    if stage in ("safe", "withdrawn"):
        # The itinerary is historical. Keep all movement choices without
        # presenting a completed leg as the next job or proposing a new one.
        job.pop("route", None)
        goal = (
            f"The escort is over. {job['traveller']} has reached {target}. "
            f"The final gathering is at {target}. "
            "Do not direct the party back to earlier waypoints to finish this escort."
        )
        if traveller := job.get("traveller_here"):
            distance = sum(abs(traveller[k] - ctx["position"][k]) for k in ("x", "y"))
            job["gathering"] = {"place": target, "your_distance": distance}
            # Hearing a companion is not evidence of their arrival. Include
            # only party members the player can currently see on this level.
            job["visible_steps_to_gathering"] = {
                row["name"]: sum(abs(row["position"][k] - traveller[k]) for k in ("x", "y"))
                for row in ctx["nearby"]
                if row["name"] in CAST
                and row["position"].get("z", 0) == ctx["position"].get("z", 0)
            }
            if distance > 1:
                goal += (
                    f" You are still {distance} steps from {target}. You can join the others "
                    "or go your own way. Speak from your actual position."
                )
            else:
                where = "one step from" if distance else "at"
                goal += (
                    f" You are {where} {target}. Check who is beside you before naming arrivals."
                )
    if closing:
        goal = "The outing is ending. Reflect only on what you know from here."
    if stage in ("safe", "withdrawn") and (
        job.get("gathering", {}).get("your_distance", 2) <= 1 or target in ctx["here"]
    ):
        job["at_gathering"] = True
        goal += (
            " You are within the gathering area. WAIT lets you stay with the others. "
            "Travel is optional and may take you away from them."
        )
        # No outstanding direction is implied by reaching a destination.
        route = None
        options.remove("WAIT")
        options.insert(0, "WAIT")
    if stage in ("crossing", "safe", "returning", "withdrawn"):
        job["settled"] = (
            "The company chose retreat."
            if stage in ("returning", "withdrawn")
            else "Passage secured. No further negotiation, scouting or defence is needed."
        )
    job.update(
        notice=True,
        topic="end"
        if closing
        else "muster"
        if muster
        else "scout"
        if stage == "outbound" and job.get("scouted")
        else stage,
    )
    ctx.update(
        name=name,
        attendance=attendance(view),
        beside_you_now=alongside(ctx),
        job=job,
        card=view["scene"]["identity"],
        goal=goal,
        your_last_lines=[
            line for line in seat.get("recent_lines", []) if line not in seat.get("line_start", [])
        ],
        recent_actions=[] if stage in ("safe", "withdrawn") else seat.get("recent_work", []),
        work_here=[o for o in options if o.startswith(PREFIX)],
        suggested_route=route,
        destination=target,
        announce_trip=False,
    )
    # A chosen onward journey and the traveller's own muster can coexist.
    # Present the latter as group context, never as a route back.
    trip = seat.get("working", {}).get("trip")
    if (
        muster
        and trip
        and trip["name"] == destination
        and trip["area"] == ctx["position"].get("area")
        and trip["z"] == ctx["position"].get("z", 0)
    ):
        ctx["suggested_route"] = None
        ctx["destination"] = destination
        ctx["goal"] = (
            f"The traveller is waiting at {checkpoint}. You already set out toward "
            f"{destination}. Returning to {checkpoint} reverses your trip. Decide whether "
            "to keep going, wait here, or change plans."
        )
    responsibility(ctx, seat, closing)
    orient(ctx, seat, closing, options)
    if not closing:
        escort_spacing(ctx, options)
        early = stage == "outbound" and checkpoint in ctx["here"]
        mustering = stage == "crossing" and job.get("mustering")
        if (
            (early or mustering)
            and job.get("traveller_here")
            and "decline" not in job["own"]
            and not ctx["danger"]
        ):
            if checkpoint in ctx["here"]:
                options.remove("WAIT")
                options.insert(0, "WAIT")
                ctx["suggested_route"] = None
                ctx["goal"] += (
                    " You are on the meeting tile. WAIT holds this position."
                    " MOVE leaves it. You do not need to patrol to stay here."
                )
                if seat.get("escort_intention") == "go ahead":
                    ctx["goal"] += (
                        " You chose to go ahead. Moving back toward the traveller now"
                        " would change that plan. You may change it deliberately."
                    )
            ctx["rally"] = dict(
                before_crossing=early,
                meeting=checkpoint,
                already_here=checkpoint in ctx["here"],
                already_rallied="rally" in job["own"],
                onward=destination,
            )
            if early:
                ctx["goal"] += (
                    " You are already at the first meeting point. The traveller is still"
                    " on the way. The final destination comes after the crossing."
                    " You can wait, talk, go ahead or leave on your own."
                )
            elif "rally" in job["own"]:
                ctx["goal"] += (
                    " You already rallied. The traveller is still at the checkpoint."
                    " WAIT keeps your position. The onward leg leads to " + destination + "."
                    " Other destinations are separate trips."
                )
            check = seat.get("rally_check")
            if check and check["origin"] == ctx["position"] and check["rally"] == ctx["rally"]:
                ctx["rally"]["considering_departure"] = check["target"]
                ctx["goal"] += (
                    " Your proposed departure takes you away from the meeting point."
                    " Choose it again if intended or choose freely."
                )
            else:
                seat.pop("rally_check", None)
        else:
            seat.pop("rally_check", None)
        # A shared destination can matter even to someone who never took
        # a formal guard role. Only offer a meeting this player knows about.
        if (
            not ctx["danger"]
            and not job.get("mustering")
            and stage in ("crossing", "returning", "safe", "withdrawn")
            and job.get("traveller_here")
        ):
            previous = seat.get("working", {}).get("meeting", {})
            ctx["rendezvous"] = dict(
                place=target,
                your_plan=previous.get("choice") if previous.get("place") == target else None,
                gathered=bool(job.get("at_gathering")),
            )
            if job.get("visible_steps_to_gathering"):
                ctx["rendezvous"]["visible_still_travelling"] = sorted(
                    who for who, steps in job["visible_steps_to_gathering"].items() if steps > 1
                )
        if not ctx["danger"] and stage not in ("standoff", "lost", "declined", "surrendered"):
            remember_crossings(ctx, seat)
        # Backtracking toward a separated traveller can be intentional even
        # when the volunteer is standing on the final destination.
        trail = ctx["journey_memory"]
        if "away_over_old_ground" in trail and ctx.get("steps_toward_traveller"):
            trail["away_over_old_ground"] = [
                step
                for step in trail["away_over_old_ground"]
                if step not in ctx["steps_toward_traveller"]
            ]
    if "say" in options and (topic := conversation(ctx, seat, closing=closing, view=view)):
        ctx["discussion"] = topic
    elif "say" in options and not ctx["danger"]:
        # The actor can respond to an addressed comment even after the
        # milestone discussion. The ordinary action menu stays available.
        nearby = {
            row["name"]
            for row in ctx["nearby"]
            if row["name"] in CAST
            and sum(
                (row["position"].get(k, 0) - ctx["position"].get(k, 0)) ** 2
                for k in ("x", "y", "z")
            )
            <= 64
        }
        recent = []
        for line in reversed(ctx["heard"]):
            if line["speaker"] == name:
                break
            if line["speaker"] in nearby and addressed(line["text"], name, job.get("traveller")):
                recent.append(line)
        if recent:
            ctx["said_to_you"] = list(reversed(recent[:2]))
    # Provider-free seats may wait. No default assigns a role or accepts the mission.
    return ctx, options, ("WAIT", "")
