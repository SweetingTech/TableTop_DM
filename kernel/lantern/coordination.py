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
    ctx["goal"] += (
        " Companion reports are fallible. Compare them with your own observations. "
        "Consider covering a gap or agreeing where to regroup. A role is voluntary. "
        "Avoid duplicating completed work unless you have a reason to doubt the report."
    )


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
    if job.get("traveller_here"):
        seat["last_sighting"] = dict(position=job["traveller_here"], stage=stage)
    elif seat.get("last_sighting"):
        job["last_sighting"] = seat["last_sighting"]
    start, checkpoint, destination = job["route"]
    target = {
        "returning": start,
        "crossing": destination,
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
    goal = (
        f"{job['traveller']} seeks an escort from {start} via {checkpoint} to {destination}. "
        "Choose whether to join or decline. Escort actions do the work. GO travels to a landmark. "
        "The traveller walks only with a willing escort within two steps. You may scout ahead, "
        "stay alongside, wait for others or arrange to meet. WAIT lets others catch up."
    )
    goal += " " + {
        "standoff": "An armed band demands the traveller. Guard and scouting reduce risk. "
        "Assistance helps another's roll. Repeated failures risk capture. Withdrawal or "
        "surrender takes a majority.",
        "crossing": "The road is clear. A willing escort must rally beside the traveller at "
        "the crossing before departure for the quay. Anyone can then escort them.",
        "returning": "The group voted to withdraw. The traveller needs company going back.",
        "separated": "You have lost sight of the traveller. Check reports and where you last "
        "saw them before deciding where to meet.",
    }.get(stage, "")
    if closing:
        goal = "The outing is ending. Reflect only on what you know from here."
    job.update(
        notice=True,
        topic="end"
        if closing
        else "scout"
        if stage == "outbound" and job.get("scouted")
        else stage,
    )
    ctx.update(
        name=name,
        job=job,
        card=view["scene"]["identity"],
        goal=goal,
        your_last_lines=seat.get("recent_lines", []),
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
