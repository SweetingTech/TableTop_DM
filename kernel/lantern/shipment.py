"""Last Lantern adventure direction. These prompts never contain the host projection."""

from __future__ import annotations

from cognition.expedition import travel_choices, travel_context
from domains.tabletop.shipment import LABELS
from kernel.lantern.game import CAST, EAST, FOE, INN, SITES
from kernel.lantern.recall import addressed, orient
from kernel.lantern.transport import Data

CULVERT = "East Culvert"
OPENING = (
    "The boats are coming in and the stalls are closing. My oil was due this morning, "
    "last seen on East Causeway. Tonight the hearth and nearby harbor lamps will go dark. "
    "A gold piece and supper if you bring some back, extra provisions for the whole load. "
    "Nothing glamorous, I'm afraid. "
    "Just some missing oil. But I'd rather not serve dinner in the dark."
)
DEADLINE = 3 * 60 * 60


def key(step: str) -> str:
    return "Shipment · " + LABELS[step]


def bearing(ctx: Data, job: Data, closing: bool) -> tuple[str, str]:
    """Suggestions come from the notice, the individual's own observations and carried load."""
    if closing:
        return INN, "The job is over. Reflect on what you saw, check in or stay here."
    if job.get("carrying"):
        return INN, "You have oil. Get it to Mira at Last Lantern Hearth and hand it over."
    if job.get("holding_cart"):
        return (
            CULVERT,
            "You are holding the cart. Ask a companion to refit the wheel or wait for them.",
        )
    if job.get("crates_here") == 0 or job.get("returned") or job.get("saw_empty_shelter"):
        return INN, "Help the carriers get back to Mira, or report at the hearth."
    if job.get("scavengers") == "present":
        return CULVERT, (
            "Scavengers are still at the cargo. The wheel and crates are blocked. "
            "Consider the available ways to deal with them, coordinate, wait or withdraw. "
            "You have not yet secured the cart."
        )
    if job.get("cart_repaired") and job.get("crates_here"):
        return CULVERT, "The wheel is on. You can load the remaining crates on the cart."
    if job.get("discovery") and job.get("crates_here"):
        return CULVERT, (
            "Consider a joint lift. One can steady the cart while another fits the wheel. "
            "Or each porter can take one crate on foot. Help others and coordinate."
        )
    if CULVERT in ctx["here"]:
        return CULVERT, "You are here. A search can reveal what happened. Walking away won't."
    if job.get("witness") or job.get("discovery"):
        return CULVERT, "Follow the evidence or tell a companion what you learned."
    if ctx.get("overheard_lead"):
        return CULVERT, (
            "You heard a possible lead about East Culvert. Weigh the actual words, including "
            "any doubts. You can check it directly or compare notes rather than repeating "
            "the same interview. It is hearsay, not a verified finding."
        )
    if job.get("volunteered"):
        return EAST, "Meet the others at East Causeway. Ask Rusk, compare clues or scout ahead."
    return EAST, "Consider joining the company's search. Offer an idea or follow your own lead."


def conversation(ctx: Data, seat: Data, *, closing: bool = False) -> str | None:
    """One optional exchange per personal milestone, with room for a direct reply."""
    here = ctx["position"]
    company = [
        row["name"]
        for row in ctx.get("nearby", [])
        if row["name"] in CAST
        and row["name"] != ctx["name"]
        and sum((row["position"].get(k, 0) - here.get(k, 0)) ** 2 for k in ("x", "y", "z")) <= 64
    ]
    # Masked speech has no public event IDs. Deduplicate by speaker and words
    # while visible, and retain unanswered requests beyond the observation window.
    traveller = ctx["job"].get("traveller")
    replies = [
        q
        for q in seat.get("pending_replies", [])
        if q["speaker"] in company
        and (not traveller or addressed(q["text"], ctx["name"], traveller))
    ]
    heard = [
        dict(speaker=line["speaker"], text=line["text"])
        for line in ctx["heard"]
        if "?" in line["text"] and addressed(line["text"], ctx["name"], traveller)
    ]
    for question in heard:
        if question in seat.get("seen_questions", []) or question in replies:
            continue
        if "seen_questions" not in seat and question["text"] == seat.get("last_question"):
            continue
        if question["speaker"] in company:
            replies.append(question)
    seat["seen_questions"] = heard
    seat["pending_replies"] = replies
    if not company or ctx["danger"] or (seat.get("act_next") and not closing):
        return None
    job = ctx["job"]
    if not job.get("notice") and not closing:
        return None
    topic = "plans"
    if closing:
        topic = "supper"
    elif job.get("carrying") or job.get("saw_empty_shelter"):
        topic = "return"
    elif job.get("holding_cart") or job.get("cart_repaired"):
        topic = "transport"
    elif job.get("discovery"):
        topic = "recovery"
    elif job.get("witness") or ctx.get("overheard_lead"):
        topic = "lead"
    topic = job.get("topic", topic)
    pending = replies[0] if replies else None
    seen = seat.get("exchanges", [])
    if topic in seen:
        if not pending:
            return None
        topic = "reply-" + topic
        if topic in seen and "last_question" not in seat:
            return None
    if pending:
        ctx["question_for_you"] = pending["text"]
        ctx["asked_by"] = pending["speaker"]
    ctx["companions_nearby"] = company
    return topic


def plan(
    view: Data, seat: Data, name: str, closing: bool
) -> tuple[Data, list[str], tuple[str, str]]:
    ctx = travel_context(view)
    for i, line in enumerate(ctx["heard"]):
        if line["text"] == OPENING:
            ctx["heard"] = ctx["heard"][i:]
            break
    job = dict(view["scene"].get("shipment", {}))
    if not closing and view.get("overheard_lead"):
        ctx["overheard_lead"] = view["overheard_lead"]
    if job.get("crates_here") == 0:
        seat["saw_empty_shelter"] = True
    if seat.get("saw_empty_shelter"):
        job["saw_empty_shelter"] = True
    card = view["scene"]["identity"]
    ctx.pop("opportunities", None)
    ctx.pop("nearby_offers", None)
    ctx.pop("your_tasks", None)
    choices = travel_choices(view)
    options = [
        o
        for o in choices
        if o.startswith(
            (
                "MOVE ",
                "GO ",
                "Shipment · ",
                "Form a travelling",
                "Invite nearby",
                "Accept party",
                "Decline party",
                "Try to mend",
                "Take a defensive",
            )
        )
    ]
    if view["speech_actions"] and (closing or not seat.get("act_next")):
        options.append("say")
    options.append("WAIT")
    target, goal = bearing(ctx, job, closing)
    if key("inspect") in options:
        target, goal = CULVERT, "You can search the shelter here. Decide whether to investigate."
    if key("deliver") in options:
        target, goal = INN, "Mira is in reach. Handing over the cargo requires a delivery action."
    # Surface the actual menu, including different solutions. A lead is not proof.
    ctx["work_here"] = [o for o in options if o.startswith("Shipment · ")]
    ctx["recent_actions"] = seat.get("recent_work", [])
    route = next((p["action"] for p in ctx["places"] if p["name"] == target), None)
    if target in ctx["here"] or key("inspect") in options or key("deliver") in options:
        route = None
    # Only the named public road, the inn and first-hand clues can supply directions.
    # Never expose an unseen landmark as a GO command.
    if (
        not route
        and target not in ctx["here"]
        and not (key("inspect") in options or key("deliver") in options)
    ):
        x, y = SITES[target]

        def distance(pos: Data) -> int:
            return abs(x - pos["x"]) + abs(y - pos["y"])

        here = ctx["position"]
        via = min(
            (p for p in ctx["places"] if distance(p) < distance(here)), key=distance, default=None
        )
        if via:
            route = via["action"]
            goal += f" The way to {target} leads via {via['name']}."
        else:
            route = next(
                (
                    step
                    for step, better in (
                        ("MOVE east", x > here["x"]),
                        ("MOVE west", x < here["x"]),
                        ("MOVE north", y < here["y"]),
                        ("MOVE south", y > here["y"]),
                    )
                    if better and step in options
                ),
                None,
            )
    ctx.update(
        name=name,
        job=job,
        card={
            k: card[k]
            for k in ("species", "background", "class_name", "backstory", "motives", "bonds")
            if k in card
        },
        your_last_lines=seat.get("recent_lines", []),
        goal=goal
        if closing
        else goal + " Pursue this one delivery as a company. Use what you heard to decide "
        "who needs help and what work is already covered. Check the latest scene before "
        "following a suggestion. Keep promises. Saying something won't do the work. Choose "
        "a Shipment action to do the work. Don't invent evidence. You're free to decline, "
        "split up, wait or take another path. Consider work_here before wandering. "
        "When you reach your destination, check what you can do here. If a companion "
        "has already relayed the witness account, weigh it before repeating the interview.",
        suggested_route=route,
        destination=target,
        announce_trip=False,
    )
    orient(ctx, seat, closing, options)
    # The offline rules controller is for a no-provider regression journey only.
    # Hosted seats never substitute this choice when the provider fails.
    priorities = (
        "deliver",
        "repair",
        "cart",
        "inspect",
        "bargain",
        "volunteer",
        "ask",
        "brace",
        "carry",
        "settle",
    )
    preferred = next(
        (
            key(k)
            for k in priorities
            if key(k) in options and not (k == "carry" and job.get("holding_cart"))
        ),
        route or "WAIT",
    )
    if "say" in options and (topic := conversation(ctx, seat, closing=closing)):
        ctx["discussion"] = topic
    return ctx, options, (preferred, "")


def cues(name: str, heard: list[str], job: Data, elapsed: float) -> dict[str, str]:
    """Select only facts this NPC can know. Never give a model the unrevealed accident."""
    if name == FOE:
        return {
            "wheel": "I saw the driver fighting a bad wheel. They meant to stop at East Culvert.",
            "route": "If you follow the East Causeway, look for the turn down to East Culvert.",
            "driver": "The driver was struggling with a wheel. I saw no reason to suspect them.",
        }
    if job.get("delivered"):
        return {"partial": "I can use this. Should we settle for this much or wait for the rest?"}
    result = {
        "lead": "Rusk was on duty at East Causeway. Did anyone ask him about the cart?",
        "meet": "If you're going together, the toll post is a good place to meet.",
        "pay": "I'll pay a gold piece for the company and feed everyone who helped.",
    }
    if elapsed >= 85 * 60:
        result["return"] = (
            "Bring whatever you can salvage to the hearth. Even a little light will help."
        )
    return result
