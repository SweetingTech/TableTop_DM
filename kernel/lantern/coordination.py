"""Personal reports and coordination. No party member can read another seat's memory."""

from __future__ import annotations

from cognition.expedition import travel_choices, travel_context
from domains.tabletop.convoy import PREFIX
from kernel.lantern.game import CAST
from kernel.lantern.recall import orient
from kernel.lantern.shipment import conversation
from kernel.lantern.transport import Data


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
    ctx["goal"] += " Companion reports are fallible. Compare them with your own observations."
    if not ctx.get("job", {}).get("traveller"):
        ctx["goal"] += (
            " Consider covering a gap or agreeing where to regroup. A role is voluntary. "
            "Avoid duplicating completed work unless you have a reason to doubt the report."
        )


def advance_topic(ctx: Data, seat: Data, stage: str) -> None:
    """Retire old exchanges only when this seat learns a new objective."""
    # The peer supplies a rolling window, sometimes with a now-unidentified
    # speaker. Track the overlap so a fresh question on the new leg survives.
    earlier = seat.get("escort_window", [])
    window = [line["text"] for line in ctx["heard"]]
    overlap = next(
        (n for n in range(min(len(earlier), len(window)), 0, -1) if earlier[-n:] == window[:n]),
        0,
    )
    expired = max(0, seat.get("expired_prefix", 0) - (len(earlier) - overlap))
    if stage != "separated":
        previous = seat.get("escort_stage")
        if previous and previous != stage:
            expired = overlap
            for key in ("pending_replies", "seen_questions", "reports", "defer_discussion"):
                seat.pop(key, None)
            seat["exchange_start"] = list(seat.get("answered", []))
            seat["line_start"] = list(seat.get("recent_lines", []))
            seat.pop("travelling", None)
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
    advance_topic(ctx, seat, "muster" if job.get("mustering") else stage)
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
        if action.startswith((PREFIX, "GO ", "MOVE ", "Try to mend", "Take a defensive"))
    ]
    if view["speech_actions"] and (closing or not seat.get("act_next")):
        options.append("say")
    options.append("WAIT")
    route = next((p["action"] for p in ctx["places"] if p["name"] == target), None)
    goal = f"{job['traveller']} travels via {checkpoint} to {destination}. "
    if "decline" in job["own"]:
        goal += "You declined. You are free to go your own way. "
    elif "join" in job["own"]:
        goal += "You volunteered. You may stay with the traveller or act independently. "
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
            else f"The final meeting point is {destination}. Allow others to catch up."
        ),
        "safe": f"The traveller has arrived safely. The final gathering is at {destination}. "
        "If you are already there, you may WAIT for companions or speak to those present.",
        "withdrawn": f"The retreat is over. The meeting point is {start}.",
        "lost": "The escort has failed.",
        "surrendered": "The company surrendered.",
        "declined": "The invitation has closed.",
        "returning": "The group voted to withdraw. The traveller needs company going back.",
        "separated": "You have lost sight of the traveller. Check reports and where you last "
        "saw them before deciding where to meet.",
    }.get(stage, "")
    if closing:
        goal = "The outing is ending. Reflect only on what you know from here."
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
        job=job,
        card=view["scene"]["identity"],
        goal=goal,
        your_last_lines=[
            line for line in seat.get("recent_lines", []) if line not in seat.get("line_start", [])
        ],
        recent_actions=seat.get("recent_work", []),
        work_here=[o for o in options if o.startswith(PREFIX)],
        suggested_route=route,
        destination=target,
        announce_trip=False,
    )
    orient(ctx, seat, closing, options)
    if "say" in options and (topic := conversation(ctx, seat, closing=closing)):
        ctx["discussion"] = topic
    # Provider-free seats may wait. No default assigns a role or accepts the mission.
    return ctx, options, ("WAIT", "")
