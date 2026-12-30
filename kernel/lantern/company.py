"""Independent seat scheduling. Only the host publishes the ledger and checkpoint."""

from __future__ import annotations

import re
import threading
import time
from collections.abc import Callable, Iterator
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from contextlib import ExitStack, contextmanager
from copy import deepcopy
from dataclasses import asdict, dataclass
from typing import Any

from cognition.activities import ActivityWindow
from cognition.expedition import after_rejection, continuing, travel_choices, travel_context
from domains.tabletop.dialogue import unobstructed_range
from domains.tabletop.shipment import Job
from kernel.lantern.attention import Attention, Thought, independent_aside
from kernel.lantern.conversation_check import (
    ConversationPace,
    addresses_self,
    audience_delta,
    company_only_change,
    independent_listener,
    public_continuity,
    public_topic,
    same_public_address,
)
from kernel.lantern.conversation_memory import settle_question
from kernel.lantern.coordination import (
    company_in_reach,
    escort_plan,
    formation_option,
    obsolete_draft,
    remember_intention,
    share,
)
from kernel.lantern.director import (
    Models,
    Reader,
    check_host,
    choose,
    direct,
    explore_request,
    refresh,
    renew,
    seat_access,
    turn,
    validate,
)
from kernel.lantern.discourse import LISTEN, Conversation, bump, reply_options
from kernel.lantern.exchanges import casual_remark, independent_exchange, social_target
from kernel.lantern.game import CAST, FOE, beat_key, identity
from kernel.lantern.hearing import (
    add_hearing,
    addressee,
    clear_companion,
    missed_address,
    personal_line,
    reach,
    remember_call,
    step_forecast,
)
from kernel.lantern.intent import (
    offer_follow_up,
    player_operation,
    reconsider,
    remember,
    resolve_promise,
    retain_follow_up,
    track_promise,
)
from kernel.lantern.memory import (
    STEPS,
    accepted_trip,
    bind,
    observe_memory,
    reconsider_detour,
    reconsider_rally,
)
from kernel.lantern.navigation import recheck_heading
from kernel.lantern.recall import (
    conversation_context,
    departure,
    focus,
    reconsider_return,
    remember_reply,
)
from kernel.lantern.records import Scene
from kernel.lantern.replay import Ledger
from kernel.lantern.scenes import Interactions, resources
from kernel.lantern.shipment import CULVERT, OPENING, cues, plan
from kernel.lantern.speaking import FairSpeakingTurns, SpeakingTurns
from kernel.lantern.step_checks import comparable_step, interrupted_step
from kernel.lantern.transport import (
    ChangedView,
    Data,
    HostError,
    ObservationPending,
    Pending,
    Table,
)
from kernel.lantern.travel import cue as escort_cue
from kernel.lantern.travel import direction as escort_direction
from kernel.lantern.wakeups import ActivityScheduler


def measure(s: Data, kind: str, seconds: float) -> None:
    ms = round(max(seconds, 0) * 1000)
    row = s.setdefault("timing", {}).setdefault(
        kind, dict(count=0, total_ms=0, max_ms=0, recent_ms=[])
    )
    row.update(
        count=row["count"] + 1,
        total_ms=row["total_ms"] + ms,
        max_ms=max(row["max_ms"], ms),
        recent_ms=[*row["recent_ms"], ms][-128:],
    )


@dataclass
class Intent:
    state: Data
    view: Data
    choice: tuple[str, str] | None
    duration: float
    done: float
    failures: int = 0
    voice: str = "normal"


def private_state(s: Data) -> Data:
    return deepcopy(
        {
            k: s[k]
            for k in (
                "id",
                "models",
                "turn",
                "errors",
                "audit",
                "secondary",
                "model_health",
                "local_only",
            )
            if k in s
        }
    )


def decide(
    local: Data,
    name: str,
    view: Data,
    ctx: Data,
    options: list[str],
    default: tuple[str, str],
    models: Models,
) -> Intent:
    def failures() -> int:
        routes = local.get("model_health", {}).get(name, {})
        return sum(row["failures"] for row in routes.values())

    before = failures()
    start = time.monotonic()
    try:
        choice = choose(local, name, ctx, options, default, models)
    except (Pending, ValueError, TimeoutError):
        local["errors"].setdefault(name, "Decision unavailable. Waiting for a fresh observation.")
        choice = None
    end = time.monotonic()
    return Intent(
        local,
        view,
        choice,
        end - start,
        end,
        failures() - before,
        ctx.get("selected_voice", "normal"),
    )


def receive(s: Data, name: str, result: Intent) -> None:
    measure(s, "model", result.duration)
    merge_role(s, result.state, name)


def merge_role(s: Data, local: Data, name: str) -> None:
    for k in ("audit", "model_health", "errors"):
        if name in local.get(k, {}):
            s.setdefault(k, {})[name] = local[k][name]
        else:
            s.get(k, {}).pop(name, None)


def listeners(
    view: Data,
    *,
    travelling: bool = False,
    voice: str = "normal",
    local_line: str = "",
    exchange: tuple[str, str] | None = None,
) -> dict[str, tuple]:
    """Preserve presence, identity, status and audibility, not every footstep."""
    origin = travel_context(view)["position"]
    radius = unobstructed_range(voice.upper())
    job = view["scene"].get("escort") or {}
    traveller = job.get("traveller_here") if travelling else None
    result = {}
    for row in view["scene"]["surroundings"]:
        if row["reference"] == "self" or row.get("landmark") is True:
            continue
        pos = row.get("position")
        location = pos
        status = row.get("status")
        if (
            (travelling or local_line)
            and pos
            and pos.get("area") == origin.get("area")
            and pos.get("z", 0) == origin.get("z", 0)
            and "x" in pos
            and "y" in pos
        ):
            # This is the potential broadcast audience, not proof of hearing.
            if sum((pos[k] - origin[k]) ** 2 for k in ("x", "y")) > radius**2 and (
                travelling
                or (
                    status in (None, "ACTIVE")
                    and not (row.get("name") and row["name"].casefold() in local_line.casefold())
                )
            ):
                continue
        # A stable identity crossing the inspection boundary can lose the
        # ACTIVE label. Actual injury or incapacitation remains significant.
        if (
            status == "ACTIVE"
            and row.get("name")
            and (travelling or row["reference"] in view.get("speech_references", {}))
        ):
            status = None
        if (
            pos
            and (
                row.get("name") in CAST
                or (
                    exchange is not None
                    and row.get("name")
                    and row["name"] != exchange[0]
                    and row["name"].casefold() not in exchange[1].casefold()
                    and row["reference"] in view.get("speech_references", {})
                )
                or (
                    traveller
                    and row.get("name") == job.get("traveller")
                    and all(pos.get(k) == traveller[k] for k in ("x", "y"))
                )
            )
            and pos.get("area") == origin.get("area")
            and pos.get("z", 0) == origin.get("z", 0)
            and "x" in pos
            and "y" in pos
        ):
            distance = sum((pos[k] - origin[k]) ** 2 for k in ("x", "y"))
            location = "in earshot" if distance <= radius**2 else "distant"
        ref = row["reference"]
        key = view.get("speech_references", {}).get(ref, ref) if row.get("name") else ref
        result[key] = (row.get("name"), location, status)
    return result


def record_audience_change(oil: Data, old: Data, now: Data, voice: str) -> None:
    before = listeners(old, travelling=True, voice=voice)
    after = listeners(now, travelling=True, voice=voice)
    oil["walking_audience_" + audience_delta(before, after)] = 1
    # Count why a listener cannot be rebound, never their identity or the words.
    changed = before.keys() ^ after.keys()
    if not changed:
        reason = "state"
    elif any(not (before.get(k) or after[k])[0] for k in changed):
        reason = "unidentified"
    elif any((before.get(k) or after[k])[0] not in CAST for k in changed):
        reason = "other"
    elif not changed.issubset(
        set(old.get("speech_references", {}).values())
        & set(now.get("speech_references", {}).values())
    ):
        reason = "identity"
    else:
        reason = "known"
    oil["walking_boundary_" + reason] = 1


def lost_bystanders(old: Data, now: Data, before: Data, after: Data, voice: str) -> bool:
    """Only a personal aside may lose an incidental, still visible companion."""
    # No new ears, replacement identities, injury or changes to remaining listeners.
    lost = before.keys() - after.keys()
    if not lost or not after or any(before.get(k) != v for k, v in after.items()):
        return False
    observed = listeners(now, voice=voice)
    stable = set(old.get("speech_references", {}).values()) & set(
        now.get("speech_references", {}).values()
    )
    return all(
        key in stable
        and before[key][0] in CAST
        and before[key][2] is None
        and observed.get(key) == (before[key][0], "distant", None)
        for key in lost
    )


def same_conversation(old: Data, now: Data) -> bool:
    """Only a proven expiry of the oldest lines can be ignored."""
    previous = old["scene"].get("heard_speech", [])
    current = now["scene"].get("heard_speech", [])
    revision = old.get("speech_revision")
    if revision != now.get("speech_revision"):
        return False
    if current == previous:
        return True
    return bool(revision and current and current == previous[-len(current) :])


def speech_change(
    old: Data,
    now: Data,
    *,
    after_step: bool = False,
    words: str = "",
    voice: str = "normal",
    personal: bool = False,
    reply_to: str | None = None,
    company_ok: bool = False,
    open_air: bool = False,
    intended: str | None = None,
    audit: Data | None = None,
) -> str | None:
    """Classify the first safety check that requires a new decision."""
    if any(old.get(k) != now.get(k) for k in ("character_ref", "control_ref")):
        return "control"
    a, b = travel_context(old), travel_context(now)
    if (
        a["danger"]
        or b["danger"]
        or a["witnessed_attacks_on_companions"] != b["witnessed_attacks_on_companions"]
    ):
        return "danger"
    if (
        old["scene"]["identity"] != now["scene"]["identity"]
        or (not after_step and a["position"] != b["position"])
        or a["health"] != b["health"]
    ):
        return "speaker"
    partner = addressee(old, words) or intended or reply_to
    open_line = personal and company_ok and not reply_to
    if not same_conversation(old, now):
        paired = (
            partner is not None
            and (not reply_to or partner == reply_to)
            and clear_companion(old, partner, voice)
            and clear_companion(now, partner, voice)
        )
        public = bool(open_line and not partner)
        if not (paired or public) or not independent_exchange(
            old, now, partner, walking=False, public_remark=public
        ):
            return "conversation"
    scoped = after_step or personal or (company_ok and not reply_to)
    # For an identified bystander compare earshot, not every footstep.
    exchange = (intended, words) if intended and words else None
    audience = listeners(old, travelling=scoped, voice=voice, exchange=exchange)
    latest = listeners(now, travelling=scoped, voice=voice, exchange=exchange)
    if audience != latest and not (
        personal and not open_line and lost_bystanders(old, now, audience, latest, voice)
    ):
        if (
            company_ok
            and not reply_to
            and company_only_change(old, now, audience, latest, words, voice, open_air=open_air)
        ):
            if audit is not None:
                audit["audience_company_checked"] = 1
                if open_air and not company_only_change(old, now, audience, latest, words, voice):
                    audit["distant_audience_checked"] = 1
        elif (
            company_ok
            and open_air
            and not reply_to
            and same_public_address(old, now, intended, words, voice)
        ):
            if audit is not None:
                audit["public_address_checked"] = 1
        # Otherwise, still require the same potential broadcast audience.
        elif (
            after_step
            or personal
            or not words
            or not old["scene"].get("escort")
            or not any(
                pos == "in earshot"
                and name in CAST
                and clear_companion(old, name, voice)
                and clear_companion(now, name, voice)
                for name, pos, _ in audience.values()
            )
            or listeners(old, voice=voice, local_line=words)
            != listeners(now, voice=voice, local_line=words)
        ):
            return "audience"
    if words and missed_address(now, words, voice) and not missed_address(old, words, voice):
        return "range"
    before = dict(old["scene"].get("escort") or {})
    after = dict(now["scene"].get("escort") or {})
    if personal:
        # Compare all job facts except relative distance. Keep the level and area.
        for job in (before, after):
            if not job.get("traveller_here"):
                return "escort"
            job["traveller_here"] = {
                k: v for k, v in job["traveller_here"].items() if k not in ("x", "y")
            }
            job.pop("near", None)
    elif after_step and before.get("traveller_here") and after.get("traveller_here"):
        # The social prompt contains no coordinates, assignments or handoffs.
        # The traveller must still be observed and the job itself unchanged.
        before.pop("traveller_here")
        after.pop("traveller_here")
    if before != after:
        return "escort"
    if old["scene"].get("shipment") != now["scene"].get("shipment"):
        # This contact list uses trade distance. Ignore a change only for
        # known companions still in the same audible group. The shipment
        # command path continues to compare the complete private menu.
        prior_job = dict(old["scene"].get("shipment") or {})
        current_job = dict(now["scene"].get("shipment") or {})
        changed = set(prior_job.pop("companions_in_reach", [])) ^ set(
            current_job.pop("companions_in_reach", [])
        )
        audible = {name for name, pos, _ in audience.values() if pos == "in earshot"}
        if prior_job != current_job or not changed or not changed <= audible:
            return "shipment"
    if not old.get("speech_actions") or old["speech_actions"] != now.get("speech_actions"):
        return "voice"
    recovery_changed = bool(old["scene"].get("physical_wait")) != bool(
        now["scene"].get("physical_wait")
    )
    if recovery_changed and not after_step:

        def landmarks(view: Data) -> list:
            return sorted(
                (row["name"], row["x"], row["y"], row["here"])
                for row in view["scene"].get("destinations", ())
            )

        if landmarks(old) != landmarks(now):
            return "options"
    fields = (
        ("parties", "invitations")
        if after_step or recovery_changed
        else ("parties", "invitations", "places", "here")
    )
    if [k for k in old["actions"] if k.startswith("Shipment · ")] != [
        k for k in now["actions"] if k.startswith("Shipment · ")
    ] or any(a[k] != b[k] for k in fields):
        return "options"
    return None


def step_evidence(
    view: Data, origin: Data, choice: str, *, departing: set[str] | None = None
) -> Data:
    """Preserve local contact and the step corridor in an escort's private scene."""
    dx, dy = {
        "MOVE north": (0, -1),
        "MOVE south": (0, 1),
        "MOVE east": (1, 0),
        "MOVE west": (-1, 0),
    }[choice]
    scene = view["scene"]
    # These rolling histories include every observed footstep. The escort
    # planner uses the private job, visible bodies, threats and heard speech
    # instead. No history is removed from the actual view or model memory.
    evidence = {
        k: v
        for k, v in scene.items()
        if k not in ("experiences", "memories", "beliefs", "surroundings", "heard_speech")
    }
    bodies = []
    for row in scene["surroundings"]:
        pos = row.get("position") or {}
        if (
            row["reference"] != "self"
            and row.get("name") in CAST
            and pos.get("area") == origin.get("area")
            and pos.get("z", 0) == origin.get("z", 0)
            and "x" in pos
            and "y" in pos
        ):
            x, y = pos["x"] - origin["x"], pos["y"] - origin["y"]
            # A companion behind or beside us can move away without entering
            # this step. Keep new close contacts, both tiles and the destination
            # corridor exact.
            outside = abs(x) + abs(y) > 1 or (
                departing and row["name"] in departing and abs(x) + abs(y) == 1
            )
            if outside and abs(x - dx) + abs(y - dy) > 1:
                # Distant companions may walk without changing this step.
                # Keep every other observed attribute and the hearing boundary.
                row = {
                    **row,
                    "position": {k: v for k, v in pos.items() if k not in ("x", "y")},
                    "audible": x * x + y * y <= 64,
                }
        bodies.append(row)
    evidence["surroundings"] = sorted(bodies, key=lambda row: row["reference"])
    return evidence


def closing_from_outside(view: Data, choice: str, traveller: Data) -> bool:
    """A proposed approach cannot abandon a guard position the actor does not hold."""
    if not choice.startswith(("MOVE ", "GO ")):
        return False
    if view["scene"]["escort"].get("stage") not in ("outbound", "crossing", "returning"):
        return False
    if any(
        action.startswith(("Try a basic melee", "Try an arcane bolt", "Take a defensive"))
        for action in view["actions"]
    ):
        return False
    step = travel_choices(view).get(choice, "")
    if not step.startswith("Try to take one step "):
        return False
    vector = STEPS.get("MOVE " + step.split()[-1])
    pos = travel_context(view)["position"]
    if not vector or pos.get("z", 0) != traveller.get("z", 0):
        return False
    dx, dy = traveller["x"] - pos["x"], traveller["y"] - pos["y"]
    distance = abs(dx) + abs(dy)
    return distance > 2 and abs(dx - vector[0]) + abs(dy - vector[1]) < distance


def review_choice(
    old: Data,
    now: Data,
    choice: str,
    words: str = "",
    voice: str = "normal",
    *,
    personal_to: str | None = None,
    reply_to: str | None = None,
    remark: StepRemark | None = None,
    company_ok: bool = False,
    open_air: bool = False,
    intended: str | None = None,
    audit: Data | None = None,
    travelling: bool = False,
) -> tuple[str | None, str]:
    """Keep the strict result unless the same authorized step can be proven again."""
    result = _review_choice(
        old,
        now,
        choice,
        words,
        voice,
        personal_to=personal_to,
        reply_to=reply_to,
        remark=remark,
        company_ok=company_ok,
        open_air=open_air,
        intended=intended,
        audit=audit,
    )
    if result[1] not in ("local_scene", "escort", "coverage") or not choice.startswith(
        ("MOVE ", "GO ")
    ):
        return result
    if result[1] == "coverage" and not travelling:
        return result
    comparison = comparable_step(old, now, choice, reply_to, travelling=travelling)
    if comparison:
        prior, cause = comparison
        confirmed, _ = _review_choice(prior, now, choice, reply_to=reply_to)
        if confirmed:
            # Only return a label. The actual observation is still required at
            # dispatch and a paired line must pass its own, original checks.
            return confirmed, cause
    return result


def _review_choice(
    old: Data,
    now: Data,
    choice: str,
    words: str = "",
    voice: str = "normal",
    *,
    personal_to: str | None = None,
    reply_to: str | None = None,
    remark: StepRemark | None = None,
    company_ok: bool = False,
    open_air: bool = False,
    intended: str | None = None,
    audit: Data | None = None,
) -> tuple[str | None, str]:
    """Classify the first changed dependency. Never reuse an old turn token."""
    if any(old.get(k) != now.get(k) for k in ("character_ref", "control_ref")):
        return None, "control"
    if choice == "say" and reply_to and not clear_companion(now, reply_to, voice):
        return None, "range"
    if choice == "say" and remark is not None:
        # Preserve the exact speech contract through the breath, preflight and final retry.
        if words != remark.words or voice != remark.voice:
            return None, "conversation"
        reason = remark.changed(now, audit)
        return (None, reason) if reason else (choice, "walking")
    if old["turn"] == now["turn"]:
        return choice, "current"
    # Ordinary speech carries the same opt-in as a line spoken with a step.
    # Never use after_step here. The speaker must still be at the original spot.
    if choice == "say" and company_ok and not personal_to and not reply_to:
        if public_continuity(
            old,
            now,
            listeners(old, travelling=True, voice=voice),
            listeners(now, travelling=True, voice=voice),
            words,
            voice,
            open_air=open_air,
            intended=intended,
        ):
            reason = speech_change(
                old,
                now,
                words=words,
                voice=voice,
                personal=True,
                company_ok=True,
                open_air=open_air,
                intended=intended,
                audit=audit,
            )
            return (None, reason) if reason else (choice, "company")
    if (
        choice == "say"
        and personal_line(old, words, voice, personal_to)
        and personal_line(now, words, voice, personal_to)
    ):
        reason = speech_change(
            old, now, words=words, voice=voice, personal=True, reply_to=reply_to, intended=intended
        )
        return (None, reason) if reason else (choice, "personal")
    job = old["scene"].get("escort") or {}
    if (
        "join" in job.get("own", ())
        and job.get("stage") not in ("safe", "withdrawn", "declined", "lost", "surrendered")
        and (traveller := job.get("traveller_here"))
    ):
        if company_in_reach(travel_context(old), traveller) != company_in_reach(
            travel_context(now), traveller
        ):
            # A different guard moved. Recheck an actual handoff. A player
            # still approaching from outside retains only their chosen move,
            # subject to all the normal scene, job and corridor checks below.
            if (
                old["scene"]["escort"] != now["scene"].get("escort")
                or not closing_from_outside(old, choice, traveller)
                or not closing_from_outside(now, choice, traveller)
            ):
                return None, "coverage"
    if choice == "say":
        # An opted-in call about the journey still needs the exact same
        # protection and job. Other known listeners may cross its sound radius.
        public = company_ok and not personal_to and not reply_to
        if reason := speech_change(
            old,
            now,
            words=words,
            voice=voice,
            reply_to=reply_to,
            company_ok=public,
            open_air=open_air,
            intended=intended,
            audit=audit,
        ):
            return None, reason
        if public and listeners(old, voice=voice) != listeners(now, voice=voice):
            return choice, "company"
        return choice, "rebound"
    a, b = travel_context(old), travel_context(now)
    if (
        a["position"] != b["position"]
        or a["health"] != b["health"]
        or old["scene"]["identity"] != now["scene"]["identity"]
    ):
        return None, "actor"
    if (
        a["danger"]
        or b["danger"]
        or a["witnessed_attacks_on_companions"] != b["witnessed_attacks_on_companions"]
    ):
        return None, "danger"
    if not same_conversation(old, now) and not (
        choice.startswith(("MOVE ", "GO "))
        and independent_exchange(old, now, reply_to, walking=True)
    ):
        return None, "conversation"
    for job_type in ("shipment", "escort"):
        if old["scene"].get(job_type) != now["scene"].get(job_type):
            return None, job_type
    if choice.startswith("GO "):
        route = next((p for p in a["places"] if p["action"] == choice), None)
        if route:
            matches = [
                p["action"]
                for p in b["places"]
                if all(p[k] == route[k] for k in ("name", "x", "y"))
            ]
            if len(matches) == 1:
                if travel_choices(old)[choice] != travel_choices(now)[matches[0]]:
                    return None, "step_changed"
                return matches[0], "rebound"
        return None, "route"
    if choice.startswith("MOVE "):
        if choice not in travel_choices(old) or choice not in travel_choices(now):
            return None, "unavailable"
        if old["actions"] == now["actions"] and old["scene"] == now["scene"]:
            return choice, "rebound"
        if (
            job.get("stage") in ("outbound", "crossing", "returning", "safe", "withdrawn")
            and choice in ("MOVE north", "MOVE south", "MOVE east", "MOVE west")
            and not any(
                k.startswith(("Try a basic melee", "Try an arcane bolt", "Take a defensive"))
                for k in (*old["actions"], *now["actions"])
            )
        ):
            current = step_evidence(now, b["position"], choice)
            if step_evidence(old, a["position"], choice) == current:
                return choice, "independent"
            # Do not discount the motion of the person we are answering,
            # a recent questioner, or anyone crossing a voice threshold.
            busy = {q["speaker"] for q in a["heard"] if "?" in q["text"]}
            before, after = reach(old), reach(now)
            departing = {
                who
                for who in CAST
                if who not in busy
                and who != reply_to
                and before.get(who) == after.get(who) == "normal"
                and any(
                    row["name"] == who
                    and sum(abs(row["position"][k] - b["position"][k]) for k in ("x", "y")) > 1
                    for row in b["nearby"]
                )
            }
            if (
                departing
                and step_evidence(old, a["position"], choice, departing=departing) == current
            ):
                return choice, "independent"
        return None, "local_scene"
    if (
        choice.startswith(("Shipment · ", "Escort · "))
        and not choice.startswith("Escort · Strike")
        and choice in now["actions"]
        and choice in old["actions"]
    ):
        return choice, "rebound"
    return None, "unavailable"


def reaffirm(old: Data, now: Data, choice: str) -> str | None:
    return review_choice(old, now, choice)[0]


def record_stale(oil: Data, kind: str, reason: str) -> None:
    """Count a discarded decision once, without logging any player content."""
    oil["stale"] = oil.get("stale", 0) + 1
    if kind == "speech":
        oil["speech_stale"] = oil.get("speech_stale", 0) + 1
        key = "stale_" + reason
    else:
        key = "discard_" + kind + "_" + reason
    oil[key] = oil.get(key, 0) + 1


def check_witness(api: Table, seat: Data, s: Data) -> None:
    ready = getattr(api, "witness_ready", None)
    if ready and "entity" in seat:
        started = time.monotonic()
        try:
            if not ready(seat["entity"]):
                raise ObservationPending()
        finally:
            measure(s, "witness_gate", time.monotonic() - started)


def observe(s: Data, api: Table, name: str) -> Data:
    seat = s["seats"][name]
    start = time.monotonic()
    try:
        check_witness(api, seat, s)
        requested = time.monotonic()
        try:
            view = api.peer(seat["key"], {"op": "observe"})
        finally:
            measure(s, "observe_rpc", time.monotonic() - requested)
    except ObservationPending:
        raise
    except Pending:
        s["oil"]["observe_declined"] = 1
        renew(api, s, seat)
        raise
    finally:
        measure(s, "observe", time.monotonic() - start)
    if view["scene"]["identity"]["name"] != name:
        raise HostError("The bound character changed.")
    return view


def execute(
    s: Data, api: Table, name: str, view: Data, choice: tuple[str, str], stop: threading.Event
) -> bool:
    seat = s["seats"][name]
    if choice[0] == "say" and recheck_heading(view, seat, choice[1]):
        s["oil"]["speech_heading"] = s["oil"].get("speech_heading", 0) + 1
        seat["defer_discussion"] = True
        return False
    if choice[0] == "say" and obsolete_draft(view, choice[1]):
        # Discard only the draft. No new action, provider retry or receipt.
        s["oil"]["speech_obsolete"] = s["oil"].get("speech_obsolete", 0) + 1
        seat["recheck_company"] = True
        seat["defer_discussion"] = True
        return False
    payload = player_operation(view, seat, *choice, exploring=choice[0] != "say")
    if not payload:
        if choice[0] == "say":
            s["oil"]["speech_repeat"] = s["oil"].get("speech_repeat", 0) + 1
        return False
    op: Data = dict(payload)
    voice = s.get("_voice", "normal")
    if choice[0] == "say" and voice == "normal" and s.get("_social_aside"):
        op["aside"] = True
    if choice[0] == "say" and voice != "normal":
        louder = op["action"].removesuffix("normal voice") + voice + " voice"
        if louder not in view["speech_actions"]:
            raise ValueError("voice unavailable")
        op["action"] = louder
    if stop.is_set():
        return False
    check_host(api, s)
    if stop.is_set():
        return False
    start = time.monotonic()
    try:
        check_witness(api, seat, s)
        if stop.is_set():
            return False
        try:
            result = api.peer(seat["key"], op)
        except (ObservationPending, ChangedView):
            raise
        except (Pending, ValueError, OSError, HostError):
            # Once a request leaves the host we may not assume it failed.
            resolve_promise(seat, s["oil"], s["turn"], "unconfirmed")
            raise
    except ObservationPending:
        raise
    except Pending:
        if op["action"].startswith("Try to take one step "):
            seat["blocked"] = dict(origin=travel_context(view)["position"], step=op["action"])
        raise
    finally:
        measure(s, "commit_request", time.monotonic() - start)
    if not result.get("accepted"):
        if isinstance(result.get("refreshed"), dict):
            raise ChangedView(result["refreshed"])
        resolve_promise(seat, s["oil"], s["turn"], "declined")
        raise Pending()
    if result.get("turn") != view["turn"] or result.get("action") != op["action"]:
        resolve_promise(seat, s["oil"], s["turn"], "unconfirmed")
        if choice[0] == "say":
            s["oil"]["speech_mismatch"] = s["oil"].get("speech_mismatch", 0) + 1
        raise Pending()
    remember(seat, op)
    if not op.get("text"):
        accepted_trip(seat, view, choice[0])
    if op["action"].startswith(("Shipment · ", "Escort · ")):
        seat["recent_work"] = [*seat.get("recent_work", []), op["action"]][-12:]
        seat.pop("leg", None)
    if choice[0] == "say":
        s["oil"]["speech_committed"] = s["oil"].get("speech_committed", 0) + 1
        remember_call(seat, view, choice[1], voice, s["oil"])
    seat["travelling"] = bool(op.get("destination")) and not (
        choice[0] == "say" and view["scene"].get("escort")
    )
    if seat["travelling"] and view["scene"].get("escort"):
        seat["trip_revision"] = view.get("speech_revision")
    else:
        seat.pop("trip_revision", None)
    if op["action"].startswith("Try to take one step "):
        pos = travel_context(view)["position"]
        seat["footprints"] = [*seat.get("footprints", []), [pos["x"], pos["y"]]][-32:]
        if view["scene"].get("escort") and seat.get("working", {}).get("trip"):
            seat["working"]["last_step_from"] = dict(pos)
    return True


def count_attempt(oil: Data, action: str) -> str:
    kind = {"say": "speech", "MOVE": "step", "GO": "route"}.get(action.split(" ", 1)[0], "work")
    count_key = "dispatch_" + kind
    oil[count_key] = oil.get(count_key, 0) + 1
    return kind


def interaction_keys(s: Data, name: str, view: Data, action: str, voice: str) -> set[str]:
    """Bind one proposal to its exchange at every preflight and retry."""
    if action != "say" or not s.get("_parallel_speech"):
        return resources(name, view, action, voice)
    purpose = s.get("_speech_purpose")
    if purpose is None:
        return resources(name, view, action, voice)
    if purpose.target:
        participants = {purpose.target}
    else:
        # An open party call involves the nearby companions, never passersby.
        levels = ("normal", "loud", "shout")
        participants = {
            who
            for who, level in reach(view).items()
            if who in CAST and level in levels[: levels.index(voice) + 1]
        }
    return resources(name, view, action, voice, participants=participants)


def dispatch(
    s: Data,
    api: Table,
    name: str,
    prior: Data,
    action: str,
    words: str,
    unchanged: bool,
    stop: threading.Event,
    refreshed: Data | None = None,
) -> bool:
    """Recheck once on a definite pre-proposal refusal. Never replay uncertain delivery."""
    oil = s["oil"]
    kind = count_attempt(oil, action)
    voice = s.get("_voice", "normal")
    reserved = interaction_keys(s, name, prior, action, voice)
    if refreshed is not None:
        reserved.update(interaction_keys(s, name, refreshed, action, voice))
    for attempt in range(2):
        if stop.is_set():
            return False
        try:
            if refreshed is not None:
                fresh = refreshed
            elif unchanged and attempt == 0:
                # The server reconstructs the private scene and verifies the turn.
                fresh = prior
                oil["saved_observations"] = oil.get("saved_observations", 0) + 1
            else:
                fresh = observe(s, api, name)
            checks: Data = {}
            confirmed, reason = review_choice(
                prior,
                fresh,
                action,
                words,
                s.get("_voice", "normal"),
                personal_to=s.get("_personal_to"),
                reply_to=s.get("_reply_to"),
                remark=s.get("_step_remark"),
                company_ok=s.get("_company_ok", False),
                open_air=s.get("_open_air", False),
                intended=getattr(s.get("_speech_purpose"), "target", None),
                audit=checks,
                travelling=s.get("_walking_checks", False),
            )
            if not confirmed:
                interrupted_step(oil, prior, fresh, reason)
                if action == "say" and reason == "audience":
                    oil["speech_audience_scene"] = 1
                record_stale(oil, kind, reason)
                return False
            if (
                action == "say"
                and (purpose := s.get("_speech_purpose"))
                and not purpose.audible(fresh, voice)
            ):
                oil["speech_audience_listener"] = 1
                record_stale(oil, kind, "audience")
                return False
            if not interaction_keys(s, name, fresh, confirmed, voice).issubset(reserved):
                if action == "say":
                    oil["speech_audience_reservation"] = 1
                record_stale(oil, kind, "audience")
                return False
            accepted = execute(s, api, name, fresh, (confirmed, words), stop)
            if accepted:
                s["_accepted_view"] = fresh
                s["_accepted_action"] = confirmed
                if checks.get("public_address_checked"):
                    oil["speech_public_address_committed"] = 1
            if accepted and prior["scene"].get("heard_speech") != fresh["scene"].get(
                "heard_speech"
            ):
                key = "expired_history_" + kind
                oil[key] = oil.get(key, 0) + 1
            if accepted and reason == "independent":
                oil["independent_steps"] = oil.get("independent_steps", 0) + 1
            if accepted and reason in ("companion", "traveller"):
                oil["rechecked_step_" + reason] = 1
                if oil.get("step_line_selected"):
                    oil["rechecked_paired_" + reason] = 1
            if accepted and reason == "personal":
                oil["personal_rebound"] = oil.get("personal_rebound", 0) + 1
            if accepted and reason == "company":
                oil["company_rebound"] = 1
                # Compare against the old ordinary decision for this exact pair
                # of observations. No extra read, wait, proposal or submission.
                previous, failure = review_choice(
                    prior, fresh, action, words, voice, personal_to=s.get("_prior_listener")
                )
                if previous is None:
                    oil["kept_company_" + failure] = 1
            if accepted and action == "say" and fresh["turn"] != prior["turn"]:
                oil["speech_rebound"] = oil.get("speech_rebound", 0) + 1
                if reason == "rebound" and listeners(
                    prior, voice=s.get("_voice", "normal")
                ) != listeners(fresh, voice=s.get("_voice", "normal")):
                    oil["distant_speech_rebound"] = oil.get("distant_speech_rebound", 0) + 1
            return accepted
        except ChangedView as change:
            oil["turn_changes"] = oil.get("turn_changes", 0) + 1
            if change.view.get("scene", {}).get("identity", {}).get("name") != name:
                raise
            if attempt:
                record_stale(oil, kind, "churn")
                return False
            refreshed = change.view
        except ObservationPending:
            if attempt:
                raise
            refreshed = None
            unchanged = False
            oil["projection_rechecks"] = oil.get("projection_rechecks", 0) + 1
            stop.wait(0.15)
    return False


def submit_choice(
    s: Data,
    api: Table,
    name: str,
    view: Data,
    action: str,
    words: str,
    stop: threading.Event,
    interactions: Interactions,
    since: int,
    decided_at: float | None,
    release_discussion: Callable[[], None] | None = None,
) -> bool:
    """Discard known stale choices without blocking their audience or dirtying its turn."""
    voice = s.get("_voice", "normal")
    if isinstance(interactions, WalkingTable) and isinstance(interactions.turns, FairSpeakingTurns):
        s["_walking_checks"] = True
        if action == "say":
            s["_parallel_speech"] = True
    keys = interaction_keys(s, name, view, action, voice)
    refreshed = None
    paused = False
    cut_in = None
    performance = False
    if s.get("phase") == "Escort" and action == "say" and isinstance(interactions, WalkingTable):
        if addresses_self(name, words):
            interactions.reject_address(s, name)
            return False
        dialogue = interactions.dialogues.get(name)
        cut_in = dialogue.cut_in if dialogue and dialogue.active else None
        performance = bool(dialogue and dialogue.active and dialogue.active.independent_voice)
        if cut_in:
            s["oil"]["speech_cut_in_requested"] = 1
        elif (
            not performance
            and interactions.turns
            and interactions.turns.remaining(keys, s["_speech_observed"])
        ):
            # An older proposal cannot inherit priority by waiting out the live line.
            if isinstance(interactions.turns, FairSpeakingTurns):
                interactions.turns.missed(name, keys)
            s["oil"]["speech_yielded"] = 1
            return False
        # Only the speaker yields. No resource or discussion reservation is held.
        delay = interactions.pace.remaining(
            name,
            view,
            words,
            dict(
                danger=travel_context(view)["danger"],
                job=view["scene"].get("escort") or {},
                asked_by=getattr(s.get("_speech_purpose"), "target", "") or s.get("_reply_to"),
            ),
        )
        if delay > 0 and not cut_in and not performance:
            if release_discussion:
                release_discussion()
            s["oil"]["dialogue_beats"] = 1
            s["oil"]["dialogue_beat_ms"] = round(1000 * delay)
            if stop.wait(delay):
                return False
            paused = True
    if s.get("phase") == "Escort" and (paused or interactions.changed_since(keys, since)):
        # Recheck a changed participant before reserving the exchange.
        start = time.monotonic()
        refreshed = observe(s, api, name)
        measure(s, "preflight", time.monotonic() - start)
        if stop.is_set():
            return False
        confirmed, reason = review_choice(
            view,
            refreshed,
            action,
            words,
            voice,
            personal_to=s.get("_personal_to"),
            reply_to=s.get("_reply_to"),
            remark=s.get("_step_remark"),
            company_ok=s.get("_company_ok", False),
            open_air=s.get("_open_air", False),
            intended=getattr(s.get("_speech_purpose"), "target", None),
            travelling=s.get("_walking_checks", False),
        )
        if not confirmed:
            oil = s["oil"]
            interrupted_step(oil, view, refreshed, reason)
            if action == "say" and reason == "audience":
                oil["speech_audience_scene"] = 1
            oil["preflight_stale"] = oil.get("preflight_stale", 0) + 1
            record_stale(oil, count_attempt(oil, action), reason)
            measure(s, "interaction_wait", 0)
            if decided_at is not None:
                measure(s, "dispatch", time.monotonic() - decided_at)
            return False
        keys.update(interaction_keys(s, name, refreshed, confirmed, voice))
    with ExitStack() as reservations:
        turn = None
        if action == "say" and isinstance(interactions, WalkingTable) and interactions.turns:
            # A retry cannot acquire a different partner behind the token holder.
            turns = interactions.turns
            if isinstance(turns, FairSpeakingTurns):
                start = time.monotonic()
                urgent = (
                    "combat" in keys
                    or (view["scene"].get("escort") or {}).get("stage") == "standoff"
                )
                turn = reservations.enter_context(
                    turns.compete(
                        name,
                        keys,
                        s["_speech_observed"],
                        stop,
                        urgent=urgent,
                        interrupt=cut_in,
                        performance=performance,
                    )
                )
                measure(s, "speech_competition", time.monotonic() - start)
            else:
                turn = reservations.enter_context(turns.claim(keys, s["_speech_observed"]))
            if turn is None:
                s["oil"]["speech_yielded"] = 1
                return False
        started = time.monotonic()
        held = keys
        if turn and (turn.cut_in or performance):
            held = {k for k in keys if not k.startswith("actor:") or k == "actor:" + name}
        changed = reservations.enter_context(interactions.reserve(held, since))
        measure(s, "interaction_wait", time.monotonic() - started)
        if decided_at is not None:
            measure(s, "dispatch", time.monotonic() - decided_at)
        if stop.is_set():
            return False
        # The peer validates the turn again even if something changed while
        # this seat was waiting. A definite refusal returns its newest view.
        if refreshed is not None:
            accepted = dispatch(s, api, name, view, action, words, False, stop, refreshed)
        else:
            accepted = dispatch(s, api, name, view, action, words, not changed, stop)
        if turn and accepted:
            turn.spoken = words
            if turn.cut_in:
                s["oil"]["speech_cut_in_committed"] = 1
            elif s["oil"].get("speech_cut_in_requested"):
                s["oil"]["speech_after_opening"] = 1
            if s.get("_parallel_speech") and s.get("_speech_purpose"):
                s["_exchange"] = {k[6:] for k in keys if k.startswith("actor:")}
                if s["_speech_purpose"].target:
                    s["oil"]["directed_turns"] = 1
        return accepted


def announce(s: Data, api: Table, stop: threading.Event, name: str, beat: str, words: str) -> bool:
    check_host(api, s)
    if not stop.is_set():
        api.command(
            s,
            "dialogue.speak",
            "oil-" + beat,
            dict(text=words, volume="LOUD", language="common", claims=[]),
            identity(s, name),
        )
        return True
    return False


def direction(
    s: Data,
    scene: Scene,
    elapsed: float,
    models: Models,
    api: Table,
    stop: threading.Event,
    read: Reader,
    save: Callable[[], None],
    available: bool | CueWorker,
) -> bool:
    """Return whether a new scene must be read before another player can act."""
    oil = s["oil"]
    job = scene.shipment
    if not job:
        if not stop.is_set():
            api.command(
                s,
                "shipment.open",
                "oil-contract",
                dict(
                    mira=identity(s, "Mira"),
                    rusk=identity(s, FOE),
                    culvert=identity(s, CULVERT),
                    opening_campaign=identity(s, "campaign"),
                    company=[s["seats"][n]["entity"] for n in CAST],
                ),
            )
        return True
    oil.update(delivered=job.delivered, paid=job.paid)
    beats = scene.shipment_steps
    if "welcome" not in beats:
        announce(s, api, stop, "Mira", "welcome", OPENING)
        return True
    if job.paid:
        oil.pop("cue", None)
        oil.pop("questions", None)
        if "thanks" not in beats:
            announce(
                s,
                api,
                stop,
                "Mira",
                "thanks",
                "Thank you. There's light at the hearth again. Supper's on me. Sit by the fire.",
            )
            return True
        oil.setdefault("closing", elapsed)
        if elapsed - oil["closing"] >= 600 or len(oil.get("reflected", [])) == len(CAST):
            oil["finished"] = True
            stop.set()
        return False
    # Incremental reads only carry new witness identities once. Capture them
    # even while a previous model call or a saved announcement is outstanding.
    for witness in (FOE, "Mira"):
        collect_questions(oil, scene, witness)
    if pending := oil.get("cue"):
        name, beat = pending["name"], pending["beat"]
        if beat in beats:
            # The command succeeded before the process could clear the outbox.
            finish_cue(oil, pending, elapsed)
        elif not cue_current(scene, name, pending) or not cue_allowed(scene, pending, elapsed):
            oil["dm_stale"] = oil.get("dm_stale", 0) + 1
        elif announce(s, api, stop, name, beat, pending["text"]):
            finish_cue(oil, pending, elapsed)
        else:
            return False
        oil.pop("cue")
        save()
        return True
    if isinstance(available, CueWorker) and available.pending:
        return available.collect(s, scene, stop, save, elapsed)
    if not available:
        return False

    # Prefer addressed questions and interviews over optional pacing hints.
    candidates = []
    for name in (FOE, "Mira"):
        heard = scene.heard[name][-5:]
        queue = oil["questions"][name]
        while queue and not listeners_present(scene, name, queue[0]["asker"]):
            oil.setdefault("invalidated", {})[name] = queue.pop(0)["text"]
        if not listeners_present(scene, name, None):
            continue
        question = queue[0] if queue else {}
        interview = name == FOE and bool(job.interviewed) and not oil.get("interview_offered")
        direct = bool(question) or interview
        if not direct and elapsed < oil.get("cue_due", 90):
            continue
        if elapsed < oil.get("cue_retry", {}).get(name, 0):
            continue
        if (
            name == FOE
            and not direct
            and not any(
                scene.players[name].position.nearby(scene.players[n].position, 2) for n in CAST
            )
        ):
            continue
        known = {"delivered": job.delivered} if name == "Mira" else {}
        lines = {k: v for k, v in cues(name, heard, known, elapsed).items() if k not in beats}
        if not lines:
            continue
        ctx = dict(
            name=name,
            heard=heard,
            lines=lines,
            asked_about_the_cart=interview,
            minutes_into_adventure=int(elapsed // 60),
            goal="Answer as this witness or help a stalled search. Choose an appropriate "
            "line by its key, or WAIT. Never decide for a traveller. Keep the job small. "
            "Aim for investigation by 20 minutes, discovery by 45, recovery by 85, "
            "return by 110 and a meal by 120. Let early progress stand. Give a clue if stuck. "
            "Only use this witness's lines. No new jobs or villains.",
        )
        if question:
            ctx["question_for_you"] = question["text"]
        candidates.append((bool(question), interview, ctx))
    if not candidates:
        return False
    ctx = max(candidates, key=lambda item: item[:2])[2]
    questions = oil["questions"][ctx["name"]]
    asker = questions[0]["asker"] if questions else None
    if isinstance(available, CueWorker):
        available.submit(s, ctx, scene, models, asker)
        return False
    intent = decide_cue(private_state(s), ctx, models)
    now = read() if intent.choice and not stop.is_set() else scene
    validate(now)
    return resolve_cue(s, now, stop, save, elapsed, ctx, job, asker, intent)


def listeners_present(scene: Scene, name: str, asker: str | None) -> bool:
    actor = scene.players[name]
    return actor.ready and any(
        actor.position.nearby(scene.players[n].position, 8) for n in ((asker,) if asker else CAST)
    )


def collect_questions(oil: Data, scene: Scene, name: str) -> None:
    """Keep each directly heard question until delivery, refusal or departure."""
    queue = oil.setdefault("questions", {}).setdefault(name, [])
    cursor = oil.setdefault("question_seq", {})
    address = re.compile(r"\b" + re.escape(name.split()[0]) + r"\b", re.I)
    for line in scene.lines:
        if (
            line["kind"] == "tabletop.dialogue.speak"
            and line["id"] > cursor.get(name, 0)
            and line["name"] in CAST
            and name in scene.witnesses.get(line["id"], ())
            and "?" in line["text"]
            and address.search(line["text"])
        ):
            # Use the speaker only for range checks, never as prompt data.
            queue.append(dict(text=line["text"], asker=line["name"]))
            cursor[name] = line["id"]
    if name in cursor:
        return
    # Older checkpoints can contain masked speech without its source record.
    for text in scene.heard[name][-5:]:
        if "?" not in text or not address.search(text):
            continue
        if any(q["text"] == text for q in queue):
            continue
        if all(oil.get(k, {}).get(name) != text for k in ("answered", "declined", "invalidated")):
            queue.append(dict(text=text, asker=None))


def cue_current(scene: Scene, name: str, ctx: Data) -> bool:
    return listeners_present(scene, name, ctx.get("asker")) and scene.heard[name][-5:] == ctx.get(
        "heard"
    )


def cue_allowed(scene: Scene, cue: Data, elapsed: float) -> bool:
    name = cue["name"]
    if not scene.shipment:
        return False
    known = {"delivered": scene.shipment.delivered} if name == "Mira" else {}
    return cues(name, scene.heard[name], known, elapsed).get(cue["beat"]) == cue["text"]


def finish_cue(oil: Data, cue: Data, elapsed: float, *, declined: bool = False) -> None:
    name = cue["name"]
    if question := cue.get("question_for_you"):
        oil.setdefault("declined" if declined else "answered", {})[name] = question
        if queue := oil.get("questions", {}).get(name):
            queue.pop(0)
    if cue.get("asked_about_the_cart"):
        oil["interview_offered"] = True
    oil["cue_due"] = elapsed + 180
    oil.get("cue_retry", {}).pop(name, None)


def decide_cue(s: Data, ctx: Data, models: Models) -> Intent:
    lines = ctx["lines"]
    return decide(s, "DM", {}, ctx, [*lines, "WAIT"], (next(iter(lines)), ""), models)


def resolve_cue(
    s: Data,
    scene: Scene,
    stop: threading.Event,
    save: Callable[[], None],
    elapsed: float,
    ctx: Data,
    job: Job | None,
    asker: str | None,
    result: Intent,
) -> bool:
    measure(s, "dm_model", result.duration)
    merge_role(s, result.state, "DM")
    oil = s["oil"]
    name = ctx["name"]
    if result.failures:
        oil["dm_provider_failures"] = oil.get("dm_provider_failures", 0) + result.failures
    if stop.is_set():
        return False
    if not result.choice:
        # A short per-witness delay prevents a busy loop. No gameplay timer
        # starts here, and the next eligible route gets a new observation.
        oil.setdefault("cue_retry", {})[name] = elapsed + 0.5
        return False
    choice, _ = result.choice
    cue = dict(
        name=name,
        heard=ctx["heard"],
        asker=asker,
        question_for_you=ctx.get("question_for_you"),
        asked_about_the_cart=ctx["asked_about_the_cart"],
    )
    if job != scene.shipment or not cue_current(scene, name, cue) or choice in scene.shipment_steps:
        oil["dm_stale"] = oil.get("dm_stale", 0) + 1
        return False
    if choice == "WAIT":
        oil["dm_wait"] = oil.get("dm_wait", 0) + 1
        finish_cue(oil, cue, elapsed, declined=True)
        return False
    oil["cue"] = dict(cue, beat=choice, text=ctx["lines"][choice])
    save()
    return True


def cue_audience(scene: Scene, name: str, asker: str | None = None) -> set[str]:
    """Scheduling scope only. The kernel decides who actually hears each line."""
    if asker:
        return {"actor:" + name, "actor:" + asker}
    p = scene.players[name].position
    radius = unobstructed_range("NORMAL")
    return {
        "actor:" + who
        for who, player in scene.players.items()
        if (q := player.position).zone == p.zone
        and (q.x - p.x) ** 2 + (q.y - p.y) ** 2 + (q.z - p.z) ** 2 <= radius**2
    }


class CueWorker:
    """Keep a slow witness reply off the player scheduler."""

    def __init__(self, pool: ThreadPoolExecutor):
        self.pool = pool
        self.turns: SpeakingTurns | None = None
        self.observed = 0.0
        self.pending: Future[Intent] | None = None
        self.context: Data = {}
        self.job: Job | None = None
        self.asker: str | None = None

    def explore(
        self,
        s: Data,
        scene: Scene,
        api: Table,
        read: Reader,
        models: Models,
        save: Callable[[], None],
        stop: threading.Event,
    ) -> None:
        """An optional lead uses the spare worker. Only the host can journal or publish it."""
        if stop.is_set():
            return
        if self.pending is not None:
            if not self.pending.done():
                return
            result = self.pending.result()
            self.pending = None
            receive(s, "DM", result)
            direct(s, scene, api, read, models, save, stop, prepared=(self.context, result.choice))
            return
        if s.get("pending_cue") or s["models"]["DM"] == "rules":
            direct(s, scene, api, read, models, save, stop)
            return
        if request := explore_request(s, scene):
            self.context = request
            brief = request["brief"]
            offers = list(brief["new_leads"])
            self.pending = self.pool.submit(
                decide,
                private_state(s),
                "DM",
                {},
                deepcopy(brief),
                [*offers, "say", "WAIT"],
                (next(iter(offers), "WAIT"), ""),
                models,
            )

    def escort(
        self,
        s: Data,
        scene: Scene,
        elapsed: float,
        models: Models,
        api: Table,
        stop: threading.Event,
        *,
        observed: float | None = None,
    ) -> bool:
        """Deliberate off the scheduler. Only commit a still-current NPC beat here."""
        assert scene.convoy
        oil = s["oil"]
        cue = escort_cue(s, scene)
        beat, ctx = cue if cue else ("", {})
        answering = "question_for_you" in ctx
        asker = oil["escort_questions"][0]["asker"] if answering else None
        if self.pending is None:
            if ctx and not stop.is_set() and elapsed >= oil.get("cue_due", 0):
                if self.turns:
                    self.observed = self.turns.clock() if observed is None else observed
                    if self.turns.remaining(cue_audience(scene, ctx["name"], asker), self.observed):
                        return False
                self.context = dict(beat=beat, heard=ctx.get("heard"))
                options = ["say", "PASS"] if answering else ["say"]
                self.pending = self.pool.submit(
                    decide,
                    private_state(s),
                    "DM",
                    {},
                    ctx,
                    options,
                    ("PASS" if answering else "WAIT", ""),
                    models,
                )
            return False
        if not self.pending.done():
            return False
        result = self.pending.result()
        self.pending = None
        measure(s, "dm_model", result.duration)
        merge_role(s, result.state, "DM")
        if stop.is_set():
            return False
        if (
            not ctx
            or self.context["beat"] != beat
            or (answering and self.context["heard"] != ctx["heard"])
        ):
            oil["dm_superseded"] = oil.get("dm_superseded", 0) + 1
            return False
        if answering and result.choice and result.choice[0] == "PASS":
            oil["escort_questions"].pop(0)
            oil["npc_question_declined"] = oil.get("npc_question_declined", 0) + 1
            return True
        if not result.choice or result.choice[0] != "say" or not result.choice[1]:
            oil["cue_due"] = elapsed + 3
            return False
        check_host(api, s)
        if stop.is_set():
            return False
        with ExitStack() as reservations:
            turn = None
            if self.turns:
                turn = reservations.enter_context(
                    self.turns.claim(cue_audience(scene, ctx["name"], asker), self.observed)
                )
                if turn is None:
                    oil["dm_yielded"] = oil.get("dm_yielded", 0) + 1
                    return False
            api.command(
                s,
                "dialogue.speak",
                beat_key(s, beat),
                dict(text=result.choice[1], volume="NORMAL", language="common", claims=[]),
                identity(s, ctx["name"]),
            )
            if turn:
                turn.speaker = ctx["name"]
                turn.spoken = result.choice[1]
        s["history"].append(beat)
        if answering:
            oil["escort_questions"].pop(0)
            oil["npc_question_answered"] = oil.get("npc_question_answered", 0) + 1
        return True

    def submit(self, s: Data, ctx: Data, scene: Scene, models: Models, asker: str | None) -> None:
        self.job, self.context, self.asker = scene.shipment, ctx, asker
        self.pending = self.pool.submit(decide_cue, private_state(s), ctx, models)

    def collect(
        self, s: Data, scene: Scene, stop: threading.Event, save: Callable[[], None], elapsed: float
    ) -> bool:
        if self.pending is None or not self.pending.done():
            return False
        result = self.pending.result()
        self.pending = None
        return resolve_cue(
            s, scene, stop, save, elapsed, self.context, self.job, self.asker, result
        )


@dataclass
class Result:
    state: Data
    delay: float
    resting: bool = False
    reflected: bool = False


def discussion_partners(
    name: str, audience: set[str], ctx: Data, *, recovering: bool = False
) -> set[str]:
    """Scope concurrent drafting only. The actual broadcast still reserves every ear."""
    job = ctx.get("job", {})
    if (
        not audience
        or recovering
        or ctx.get("group_call")
        or ctx.get("danger")
        or job.get("at_gathering")
        or job.get("mustering")
        or job.get("stage") in {"standoff", "safe", "withdrawn", "lost", "declined", "surrendered"}
    ):
        return audience
    clear = {
        who
        for who in audience - {name}
        if who in CAST and ctx.get("likely_clear_at", {}).get(who) == "normal"
    }
    if not clear:
        return audience
    if ctx.get("question_for_you"):
        asker = ctx.get("asked_by")
        if asker not in clear:
            return audience
        if job.get("traveller"):
            # Scope thinking to the pair. Dispatch still reserves the entire audience.
            return {name, asker}
    return {name, *clear}


def finish_exchange(seat: Data, ctx: Data) -> None:
    if topic := ctx.get("discussion"):
        if topic not in seat.setdefault("exchanges", []):
            seat["exchanges"].append(topic)
        if "question_for_you" in ctx:
            seat["last_question"] = ctx["question_for_you"]
            settle_question(seat, ctx)


SPEECH_OUTCOMES = (
    "committed",
    "yielded",
    "stale",
    "repeat",
    "obsolete",
    "heading",
    "invalid",
    "projection",
    "rejected",
    "mismatch",
    "uncertain",
    "cancelled",
)


def speech_total(oil: Data) -> int:
    return sum(oil.get("speech_" + reason, 0) for reason in SPEECH_OUTCOMES)


@contextmanager
def selected_action(oil: Data, action: str, stop: threading.Event) -> Iterator[None]:
    """Account once per choice, across any permitted projection recheck."""
    if action != "say":
        yield
        return
    before = speech_total(oil)
    oil["speech_chosen"] = oil.get("speech_chosen", 0) + 1
    reason = "uncertain"
    try:
        yield
        if stop.is_set():
            reason = "cancelled"
    except ObservationPending:
        reason = "projection"
        raise
    except Pending:
        reason = "rejected"
        raise
    except ValueError:
        reason = "invalid"
        raise
    finally:
        if speech_total(oil) == before:
            key = "speech_" + reason
            oil[key] = oil.get(key, 0) + 1


@dataclass
class WalkingDraft:
    future: Future[Intent]
    started: threading.Event
    initial: Data
    expected: Data
    target: Data
    moved: bool = False
    idea: Thought | None = None
    prompt: Data | None = None
    observed: float = 0.0


@dataclass
class StepRemark:
    initial: Data
    expected: Data
    words: str
    target: Data | None
    expires: float
    voice: str = "normal"
    personal_to: str | None = None
    discussion: str | None = None
    question: tuple[str, str] | None = None
    independent: bool = False
    company_ok: bool = False
    open_air: bool = False
    observed: float = 0.0
    reaction: bool = False
    intended: str | None = None

    def current_exchange(self, ctx: Data) -> bool:
        """A question remains pending until this particular reply gets a receipt."""
        if self.discussion and ctx.get("discussion") != self.discussion:
            return False
        if self.question:
            who, question = self.question
            return (
                ctx.get("asked_by") == who
                and ctx.get("question_for_you") == question
                and clear_companion(self.initial, who, self.voice)
            )
        return self.reaction or not ctx.get("question_for_you")

    def projected(self, view: Data, reason: str) -> Data | None:
        """Predict only the effect of the accepted step. Never submit this view."""
        if reason not in ("audience", "escort"):
            return None
        scene = self.initial["scene"]
        job = dict(scene["escort"])
        here = travel_context(self.initial)["position"]
        guest = job.get("traveller_here")
        current = view["scene"].get("escort") or {}
        if guest and guest == current.get("traveller_here") and "near" in job:
            # Only trust the geometric rule when it describes the old view too.
            if job["near"] == (sum(abs(here[k] - guest[k]) for k in ("x", "y")) <= 2):
                job["near"] = sum(abs(self.expected[k] - guest[k]) for k in ("x", "y")) <= 2
        if reason == "escort":
            # Only the predicted change in proximity is in dispute. Keep
            # the original vantage for the listener and conversation checks.
            return dict(self.initial, scene=dict(scene, escort=job))
        projected = dict(scene, escort=job)
        projected["surroundings"] = [
            dict(row, position=self.expected) if row["reference"] == "self" else row
            for row in scene["surroundings"]
        ]
        preview = dict(self.initial, scene=projected)
        if reason == "audience":
            before = listeners(self.initial, travelling=True, voice=self.voice)
            predicted = listeners(preview, travelling=True, voice=self.voice)
            crossed = before.keys() - predicted.keys()
            if (
                not crossed
                or predicted.keys() - before.keys()
                or not any(who in CAST for who, _, _ in predicted.values())
                or not self.same_bystanders(view, crossed)
            ):
                return None
        # Foreseeing a longer reach must never excuse losing an addressee.
        if missed_address(view, self.words, self.voice) and not missed_address(
            self.initial, self.words, self.voice
        ):
            return None
        return preview

    def same_bystanders(self, view: Data, crossed: set[str]) -> bool:
        """A sound boundary may cross a stationary, continuously visible bystander."""

        def fixed(menu: Data) -> Data:
            identifiers = menu.get("speech_references", {})
            return {
                identifiers[row["reference"]]: (row["name"], row["position"])
                for row in menu["scene"]["surroundings"]
                if row["reference"] in identifiers
                and row.get("name")
                and row.get("position")
                and not row.get("landmark")
                and row.get("status") in (None, "ACTIVE")
            }

        prior, current = fixed(self.initial), fixed(view)
        # The usual opening-address hint only recognizes the party and
        # traveller. A named bystander anywhere in the line may be its target.
        line = self.words.casefold()
        return all(
            key in prior and prior[key] == current.get(key) and prior[key][0].casefold() not in line
            for key in crossed
        )

    def changed(self, view: Data, oil: Data | None = None) -> str | None:
        if time.monotonic() > self.expires:
            return "expired"
        now = travel_context(view)
        if now["position"] != self.expected:
            return "step"
        if self.question and not clear_companion(view, self.question[0], self.voice):
            return "range"
        personal = personal_line(
            self.initial, self.words, self.voice, self.personal_to
        ) and personal_line(view, self.words, self.voice, self.personal_to)
        public = self.company_ok and not self.personal_to and not self.question
        social = public and public_continuity(
            self.initial,
            view,
            listeners(self.initial, travelling=True, voice=self.voice),
            listeners(view, travelling=True, voice=self.voice),
            self.words,
            self.voice,
            open_air=self.open_air,
            intended=self.intended,
        )

        def validate_line(prior: Data) -> str | None:
            return speech_change(
                prior,
                view,
                after_step=True,
                words=self.words,
                voice=self.voice,
                personal=personal or social,
                reply_to=self.question[0] if self.question else None,
                company_ok=public,
                open_air=self.open_air,
                intended=self.intended,
                audit=oil,
            )

        reason = validate_line(self.initial)
        if reason:
            predicted = self.projected(view, reason)
            if not predicted:
                return reason
            if other := validate_line(predicted):
                return other
        if self.target:
            matches = [
                p
                for p in view["scene"].get("destinations", [])
                if all(p[k] == v for k, v in self.target.items())
            ]
            if len(matches) != 1:
                return "route"
            if matches[0]["here"] and not (personal and self.independent):
                # The player chose the words before arriving. A departure
                # announcement is already out of date at the destination.
                return "arrival"
            if not matches[0]["continuing"] and not (
                matches[0]["here"] and personal and self.independent
            ):
                return "route"
        # A change of guard matters to reports and handoffs. Check an opted-in
        # social remark against the identity of the intended listener.
        job = self.initial["scene"].get("escort", {})
        if not personal and "join" in job.get("own", ()) and (guest := job.get("traveller_here")):
            if job.get("stage") not in ("safe", "withdrawn") and company_in_reach(
                travel_context(self.initial), guest
            ) != company_in_reach(now, view["scene"]["escort"]["traveller_here"]):
                if not social:
                    return "coverage"
                if oil is not None:
                    oil["social_formation_kept"] = 1
        if reason and oil is not None:
            oil["step_verified_" + reason] = 1
        return None


def maintains_contact(view: Data, ctx: Data, trip: str) -> bool:
    """Only continue the same authorized journey if this step cannot widen a gap."""
    if "responsibility" not in ctx:
        return True
    if ctx.get("escort_distance", 3) < 2:
        return True
    step = travel_choices(view).get(trip, "")
    if not step.startswith("Try to take one step "):
        return False
    return "MOVE " + step.split()[-1] in ctx.get("steps_toward_traveller", ())


class WalkingTable(Interactions):
    """Only the seat worker may commit. Background calls can only offer a remark."""

    def __init__(
        self,
        pool: ThreadPoolExecutor,
        *,
        activities: bool = False,
        turns: SpeakingTurns | None = None,
    ) -> None:
        super().__init__()
        self.turns = turns if activities else None
        self.dialogues = (
            {name: Conversation(selectable=turns is not None) for name in CAST}
            if activities
            else {}
        )
        self.pool = pool
        self.slots = threading.BoundedSemaphore(2)
        self.drafts: dict[str, WalkingDraft] = {}
        self.remarks: dict[str, StepRemark] = {}
        self.attention = {name: Attention() for name in CAST}
        self.pace = ConversationPace()
        # One optional chance to compose after a busy step. No words,
        # movement permissions or pending operations survive a restart.
        self.listening: set[str] = set()

    def reject_address(self, s: Data, name: str) -> None:
        # Nothing is spoken. Prompt only the original player on their next real choice.
        self.attention[name].check_listener = True
        s["oil"]["self_address_blocked"] = 1
        s["oil"]["speech_invalid"] = s["oil"].get("speech_invalid", 0) + 1

    def remember_step(
        self,
        name: str,
        view: Data,
        action: str,
        line: str,
        voice: str = "normal",
        *,
        context: Data | None = None,
        observed: float = 0.0,
    ) -> bool:
        """Queue only after an accepted step. No replay after a pause or restart."""
        step = travel_choices(view).get(action, "")
        if not step.startswith("Try to take one step "):
            return False
        ctx = travel_context(view)
        pos = ctx["position"]
        dx, dy = STEPS["MOVE " + step.split()[-1]]
        target = next((p for p in ctx["places"] if p["action"] == action), None)
        proposal = context or {}
        self.remarks[name] = StepRemark(
            view,
            dict(pos, x=pos["x"] + dx, y=pos["y"] + dy),
            line,
            {k: target[k] for k in ("name", "x", "y")} if target else None,
            time.monotonic() + 8,
            voice,
            proposal.get("personal_to"),
            proposal.get("discussion"),
            (proposal["asked_by"], proposal["question_for_you"])
            if proposal.get("question_for_you") and not proposal.get("reacting")
            else None,
            independent_aside(view, proposal),
            proposal.get("company_ok") is True,
            proposal.get("open_air") is True,
            observed,
            bool(proposal.get("reacting")),
            proposal.get("intended") if proposal.get("conversation_mode") else None,
        )
        return True

    def start_line(
        self, s: Data, name: str, view: Data, ctx: Data, action: str, models: Models
    ) -> WalkingDraft | None:
        seat = s["seats"][name]
        target = next((p for p in ctx["places"] if p["action"] == action), None)
        step = travel_choices(view).get(action, "")
        if not target or not step.startswith("Try to take one step "):
            return None
        from kernel.lantern.memory import STEPS

        dx, dy = STEPS["MOVE " + step.split()[-1]]
        pos = ctx["position"]
        after = dict(pos, x=pos["x"] + dx, y=pos["y"] + dy)
        if name in self.drafts:
            pending = self.drafts[name]
            pending.expected = after
            pending.moved = False
            return pending
        same_topic = seat.get("walking_topic") == [target["name"], view.get("speech_revision")]
        dialogue = self.dialogues.get(name)
        waiting = dialogue and dialogue.pending and isinstance(self.turns, FairSpeakingTurns)
        if (
            (after["x"], after["y"]) == (target["x"], target["y"])
            or not view.get("speech_actions")
            or ctx["danger"]
            or ctx.get("discussion")
            or ctx.get("question_for_you")
            or ctx["job"].get("at_gathering")
            or (same_topic and not waiting)
            or not any(v[1] == "in earshot" for v in listeners(view).values())
            or not self.slots.acquire(blocking=False)
        ):
            return None
        # Deliberate from stable personal evidence. Keep precise positions,
        # gate assignments and route choices in the ordinary action channel.
        context: Data = {
            k: deepcopy(ctx[k])
            for k in ("card", "name", "heard", "your_last_lines", "said_to_you")
            if k in ctx
        }
        add_hearing(view, seat, context)
        if dialogue:
            if isinstance(self.turns, FairSpeakingTurns):
                # A walk may continue automatically. Give the same private idea
                # a chance here without stopping the step for model inference.
                if not dialogue.listening(view, context, self.turns, s["_speech_observed"]):
                    dialogue.offer(
                        view,
                        seat,
                        context,
                        s["oil"],
                        turns=self.turns,
                        observed=s["_speech_observed"],
                    )
                if same_topic and not dialogue.offered:
                    # No new inference for a held thought that is still waiting.
                    self.slots.release()
                    return None
            else:
                context["conversation_mode"] = True
                if self.turns:
                    reply_options(view, seat, context, None)
        idea = None
        if self.attention[name].pending:
            private = dict(context, job=ctx.get("job", {}))
            idea = self.attention[name].offer(private, s["oil"], walking=True)
            if idea:
                context["private_thought"] = private["private_thought"]
        context.update(
            companions_in_earshot=sorted(
                who for who, distance, _ in listeners(view).values() if distance == "in earshot"
            ),
            discussion="walking",
            goal=(
                "You are walking toward " + target["name"] + ". You can talk while travelling. "
                "Respond to a nearby companion in your own voice if you have something to add, "
                "or PASS. Avoid location or arrival claims as you are moving."
            ),
        )
        local = private_state(s)
        started = threading.Event()

        def compose() -> Intent:
            started.set()
            choices = list(LISTEN) if context.get("listening_during_phrase") else ["say", "PASS"]
            return decide(local, name, view, context, choices, ("PASS", ""), models)

        future = self.pool.submit(compose)
        future.add_done_callback(lambda _: self.slots.release())
        seat["walking_topic"] = [target["name"], view.get("speech_revision")]
        s["oil"]["walking_offers"] = 1
        draft = WalkingDraft(
            future,
            started,
            view,
            after,
            {k: target[k] for k in ("name", "x", "y")},
            idea=idea,
            prompt=context if idea or name in self.dialogues else None,
            observed=s.get("_speech_observed", 0.0),
        )
        self.drafts[name] = draft
        return draft

    def take_line(self, s: Data, name: str, view: Data, walking: bool) -> Intent | None:
        draft = self.drafts.get(name)
        if not draft:
            return None
        oil = s["oil"]
        old = draft.initial
        b = travel_context(view)
        # A completed draft has a specific addressee. Check its real dependencies
        # before deciding whether an overheard exchange interrupts this speaker.
        completed = draft.future.result() if draft.future.done() else None
        chosen = completed.choice if completed else None
        changed = speech_change(
            old,
            view,
            after_step=True,
            words=chosen[1] if chosen and chosen[0] == "say" else "",
            voice=completed.voice if completed else "normal",
            intended=(draft.prompt or {}).get("intended") if completed else None,
        )
        if not draft.moved or b["position"] != draft.expected:
            changed = "step"
        elif changed in (None, "audience") and not any(
            p["continuing"] and all(p[k] == v for k, v in draft.target.items())
            for p in view["scene"].get("destinations", ())
            if view["scene"].get("physical_wait") or "GO " + p["key"] == continuing(view)
        ):
            changed = "route"
        elif not walking and changed in (None, "audience"):
            changed = "pause"
        if not draft.future.done() and not changed:
            return None
        del self.drafts[name]
        if not draft.future.done():
            draft.future.cancel()
            oil["walking_interrupted"] = 1
            return None
        result = draft.future.result()
        receive(s, name, result)
        if draft.idea and draft.prompt and result.choice:
            self.attention[name].decide(draft.idea, draft.prompt, result.choice[0], oil)
            if result.choice[0] == "PASS":
                s["seats"][name].pop("revisit_exchange", None)
        dialogue = self.dialogues.get(name)
        if not result.choice or result.choice[0] != "say":
            if (
                dialogue
                and result.choice
                and draft.prompt
                and (not changed or result.choice[0] == "HOLD")
            ):
                dialogue.choose(old, s["seats"][name], draft.prompt, "", oil)
            oil["walking_passed" if result.choice else "walking_unavailable"] = 1
            return None
        if dialogue and not dialogue.choose(
            old, s["seats"][name], draft.prompt or {}, result.choice[1], oil
        ):
            return None
        if not completed and changed in (None, "audience"):
            changed = speech_change(
                old,
                view,
                after_step=True,
                words=result.choice[1],
                voice=result.voice,
                intended=(draft.prompt or {}).get("intended"),
            )
        if changed:
            oil["walking_stale_" + changed] = 1
            if changed == "audience":
                record_audience_change(oil, old, view, result.voice)
            if dialogue:
                dialogue.interrupt(oil)
            else:
                self.attention[name].interrupt(old, {}, result.choice[1], oil)
            self.discard_line(s, name, addressee(old, result.choice[1]))
            return None
        if self.turns:
            s["_speech_observed"] = draft.observed
        return result

    @staticmethod
    def discard_line(s: Data, name: str, target: str | None = None) -> None:
        oil = s["oil"]
        oil["walking_changed"] = 1
        oil["speech_chosen"] = oil.get("speech_chosen", 0) + 1
        record_stale(oil, count_attempt(oil, "say"), "walking")
        measure(s, "interaction_wait", 0)
        s["seats"][name]["revisit_exchange"] = target or True


def company_turn(
    s: Data,
    name: str,
    api: Table,
    models: Models,
    stop: threading.Event,
    ledger: Ledger,
    interactions: Interactions,
) -> Result:
    """Read and think independently. Reserve only the affected resources during submission."""
    oil = s["oil"]
    seat = s["seats"][name]
    since = interactions.snapshot()
    if isinstance(interactions, WalkingTable) and interactions.turns:
        s["_speech_observed"] = interactions.turns.clock()
    view = observe(s, api, name)
    if stop.is_set():
        return Result(s, 0)
    bind(s, name, view)
    road = (
        interactions
        if s.get("phase") == "Escort" and isinstance(interactions, WalkingTable)
        else None
    )
    attention = road.attention[name] if road else None
    dialogue = road.dialogues.get(name) if road and s["models"][name] != "rules" else None
    if road and attention and attention.bind(seat):
        if isinstance(road.turns, FairSpeakingTurns):
            road.turns.forget(name)
        if name in road.dialogues:
            road.dialogues[name].close(oil, "control")
        road.pace.forget(name)
        road.remarks.pop(name, None)
        road.listening.discard(name)
        if old_draft := road.drafts.pop(name, None):
            old_draft.future.cancel()
    blocked = seat.pop("blocked", None)
    if blocked and travel_context(view)["position"] == blocked["origin"]:
        view = after_rejection(view, {blocked["step"]})
    welcome = s.get("oil_beats", {}).get("welcome")
    if welcome and not oil["paid"]:
        view["overheard_lead"] = ledger.heard_lead(name, welcome[0], CULVERT)
    escort = s.get("phase") == "Escort"
    if attention and attention.observe_road(view, seat):
        seat["trip_revision"] = view.get("speech_revision")
        oil["trip_past_aside"] = 1
    if (
        escort
        and seat.get("travelling")
        and (
            oil["paid"]
            or "trip_revision" not in seat
            or seat["trip_revision"] != view.get("speech_revision")
        )
    ):
        # Unattributed changes and warnings still interrupt automatic travel.
        seat.pop("travelling", None)
        seat.pop("act_next", None)
        oil["trip_rechecks"] = 1
    if dialogue and not dialogue.pending:
        dialogue.wake_at = None
    reconsider_voice = bool(
        dialogue
        and dialogue.pending
        and dialogue.wake_at is not None
        and s["_speech_observed"] >= dialogue.wake_at
    )
    if reconsider_voice and dialogue:
        dialogue.wake_at = None
        seat.pop("act_next", None)
    planner = escort_plan if escort else plan
    ctx, opts, default = planner(view, seat, name, oil["paid"])
    observe_memory(seat, view, ctx, opts, closing=oil["paid"])
    if escort:
        add_hearing(view, seat, ctx)
    if (
        dialogue
        and road
        and isinstance(road.turns, FairSpeakingTurns)
        and not seat.get("travelling")
        and not seat.get("follow_up")
        and name not in road.drafts
        and name not in road.remarks
        and not oil["paid"]
        and not ctx.get("danger")
        and ctx["job"].get("stage") != "standoff"
    ):
        cue = dict(name=name, card=ctx.get("card", view["scene"].get("identity", {})))
        if dialogue.listening(view, cue, road.turns, s["_speech_observed"]):
            intent = decide(private_state(s), name, view, cue, list(LISTEN), ("PASS", ""), models)
            receive(s, name, intent)
            if intent.choice and not stop.is_set():
                dialogue.choose(view, seat, cue, "", oil)
            # Never claim the floor or settle an outstanding question for a silent choice.
            return Result(s, 0.25 if intent.choice else 1.0)
    if escort and "personal_destination" in ctx and not ctx["danger"] and not oil["paid"]:
        opts.append("END TRIP")
    previous_exit = seat.get("departure") if escort else None
    if previous_exit and ctx["job"].get("at_gathering"):
        ctx["goal"] += (
            f" You considered leaving for {previous_exit['target']}. Check the current "
            "situation. Choose the same trip to leave, stay, or change your plan."
        )
    if escort and seat.pop("recheck_company", False):
        ctx["goal"] += " Check who is beside you and what is already settled before speaking."
    if "heard" in ctx:
        share(ctx, seat)
    decided_at = None
    closing = oil["paid"] and not view["scene"].get("shipment", {}).get("notice")
    voice_only = bool(view["scene"].get("physical_wait"))
    if voice_only:
        # Physical recovery is never a reason to cancel a promise, move or
        # abandon the trip. A queued utterance has its own authorization.
        if not view["speech_actions"] or ctx["danger"] or closing:
            return Result(s, 0.25)
        opts = ["say", "PASS"]
    follow = None if voice_only else reconsider(seat, view, ctx, opts, outing=s)
    if "available_promise" in ctx:
        # An outstanding commitment always gets a full decision menu.
        ctx.pop("discussion", None)
    formation = (
        formation_option(view, ctx, opts)
        if road and not closing and not blocked and not follow and not seat.get("follow_up")
        else None
    )
    prior_formation = seat.get("working", {}).get("formation")
    in_formation = bool(
        formation and prior_formation == asdict(formation[0]) and not seat.get("revisit_exchange")
    )
    if prior_formation and not in_formation and not voice_only:
        seat["working"].pop("formation", None)
        oil["formation_rechecks"] = 1
    if formation:
        opts.append("KEEP PACE")
        ctx["goal"] += (
            " KEEP PACE follows the visible traveller one legal step at a time until"
            " alongside, interrupted or faced with a fork. Other choices remain yours."
        )
    trip = continuing(view)
    if escort and trip and (goal := seat.get("working", {}).get("trip")):
        # A continuing flag is not consent to another place. Keys may rotate
        # freely, but a different landmark needs a new decision.
        if (
            goal["area"] != ctx["position"].get("area")
            or goal["z"] != ctx["position"].get("z", 0)
            or not any(
                p["action"] == trip and all(p[k] == goal[k] for k in ("name", "x", "y"))
                for p in ctx["places"]
            )
        ):
            trip = None
    outward = departure(ctx, trip) if escort and trip else None
    confirmed_exit = seat.pop("confirmed_exit", None)
    if outward:
        outward.pop("origin")
    walking = (
        trip
        and trip in opts
        and seat.get("travelling")
        and (not outward or outward == confirmed_exit)
        and not blocked
        and not ctx.get("question_for_you")
        and not (escort and (ctx.get("discussion") or ctx["job"].get("stage") == "standoff"))
        # Before an automatic step can separate an escort, let that player
        # reconsider once at the boundary. The same route remains available.
        and maintains_contact(view, ctx, trip)
        and "prior_promise" not in ctx
        and "unconfirmed_trip" not in ctx
    )
    recovering_trip = bool(
        voice_only
        and seat.get("travelling")
        and (goal := seat.get("working", {}).get("trip"))
        and ctx.get("current_trip") == goal["name"]
        and goal["area"] == ctx["position"].get("area")
        and goal["z"] == ctx["position"].get("z", 0)
        and sum(
            all(p[k] == goal[k] for k in ("name", "x", "y"))
            for p in view["scene"].get("destinations", [])
        )
        == 1
    )
    active_trip = bool(
        road
        and ((trip and trip in opts) or recovering_trip)
        and seat.get("travelling")
        and not blocked
        and not outward
        and not closing
        and not ctx["danger"]
        and ctx["job"].get("stage") != "standoff"
        and seat.get("working", {}).get("trip")
    )
    listening = bool(road and name in road.listening)
    if (
        listening
        and road
        and (
            closing
            or ctx["danger"]
            or ctx["job"].get("stage") == "standoff"
            or "say" not in opts
            or not ctx.get("nearby")
            or follow
        )
    ):
        road.listening.discard(name)
        listening = False
    retry_voice = bool(
        road
        and seat.get("revisit_exchange")
        and "say" in opts
        and not follow
        and not closing
        and not ctx["danger"]
        and ctx["job"].get("stage") != "standoff"
    )
    if listening or (retry_voice and not (walking and attention and attention.pending)):
        # Compose from this observation. All ordinary actions remain available.
        walking = False
    paired = road.remarks.pop(name, None) if road else None
    if paired and road:
        reason = paired.changed(view, oil)
        if dialogue and not dialogue.current(view, seat, ctx):
            reason = reason or "source"
        if closing or "say" not in opts or not paired.current_exchange(ctx) or follow:
            reason = reason or "pause"
        if reason:
            oil["walking_stale_" + reason] = 1
            if reason == "audience":
                record_audience_change(oil, paired.initial, view, paired.voice)
            interrupted = (
                dict(asked_by=paired.question[0], question_for_you=paired.question[1])
                if paired.question
                else {}
            )
            if dialogue:
                dialogue.interrupt(oil)
            else:
                road.attention[name].interrupt(paired.initial, interrupted, paired.words, oil)
            WalkingTable.discard_line(s, name, addressee(paired.initial, paired.words))
            paired = None
    thought = (
        road.take_line(
            s,
            name,
            view,
            bool(
                (
                    walking
                    or recovering_trip
                    or (
                        isinstance(road.turns, FairSpeakingTurns)
                        and active_trip
                        and not follow
                        and not paired
                        and not ctx.get("question_for_you")
                        and not ctx.get("prior_promise")
                        and not ctx.get("discussion")
                    )
                )
                and "say" in opts
                and not closing
                and not ctx["job"].get("at_gathering")
            ),
        )
        if road
        else None
    )
    remark = ("say", paired.words) if paired else thought.choice if thought else None
    if reconsider_voice and not remark and not ctx["danger"]:
        walking = in_formation = False
    if (
        voice_only
        and not remark
        and not listening
        and not ctx.get("question_for_you")
        and not reconsider_voice
        and not (dialogue and s.get("_hearing_wake") and dialogue.fresh_input(view))
    ):
        return Result(s, 0.1)
    if oil.get("walking_changed"):
        # Return to the full menu with the same private destination and
        # intended listener. Never reuse words that failed the fresh check.
        walking = False
    # A new question always retains its own reply window.
    if (
        road
        and not closing
        and not remark
        and ctx.get("discussion")
        and not ctx.get("question_for_you")
        and ctx.get("group_call")
    ):
        # A faint sound is not a conversation. Leave the milestone open
        # until someone is in clear range. Keep both travel and calls available.
        ctx.pop("discussion")
        oil["distant_exchange_open"] = 1
    if remark:
        s["_voice"] = paired.voice if paired else thought.voice if thought else "normal"
        if paired:
            s["_step_remark"] = paired
            if road and road.turns:
                s["_speech_observed"] = paired.observed
        s["_social_aside"] = bool(thought or (paired and paired.independent))
        if paired and paired.personal_to:
            s["_personal_to"] = paired.personal_to
        if paired and paired.question:
            s["_reply_to"] = paired.question[0]
        # A passing comment cannot consume a discussion at this destination.
        if not (paired and paired.discussion):
            ctx.pop("discussion", None)
    # Bound speculative speech, not movement. Dedicated exchanges and
    # reoffers have priority. Distant groups do not compete for a slot.
    audience: set[str] = set()
    if (
        (remark or not (follow or walking or in_formation))
        and "say" in opts
        and s["models"][name] != "rules"
    ):
        if (
            not listening
            and ctx.get("discussion")
            and seat.pop("defer_discussion", False)
            and not closing
        ):
            # A slow speaker cannot monopolize another player's actions.
            # Keep pending questions, but offer ordinary actions on this turn.
            ctx.pop("discussion")
            opts.remove("say")
        elif ctx.get("nearby"):
            audience = {
                name,
                *(who for who, distance, _ in listeners(view).values() if distance == "in earshot"),
            }
    optional = not (closing or ctx.get("question_for_you")) and any(
        option not in ("say", "WAIT") for option in opts
    )
    idea = None
    with ExitStack() as voice:
        # The discussion floor schedules *deliberation*. A walking speaker
        # has already chosen their words. Someone else composing a line
        # cannot consume that choice. Actual broadcasts still reserve the
        # audience and validate against a fresh turn. A hint about a possible
        # broadcast cannot establish that this speaker actually heard it.
        floor = "ready"
        if not remark and road and road.turns:
            # While a voice is live, keep physical choices available. There
            # is no discussion queue and no speculative claim on the next turn.
            # A pending reply to the only available partner may have to
            # wait. Never suppress a choice to speak with a different person.
            floor_keys = (
                {"actor:" + name}
                if isinstance(road.turns, FairSpeakingTurns)
                else resources(name, view, "say")
            )
            if ctx.get("question_for_you") and (asker := ctx.get("asked_by")):
                available = {
                    who
                    for who, level in ctx.get("likely_clear_at", {}).items()
                    if level != "uncertain"
                }
                if available == {asker}:
                    floor_keys.add("actor:" + asker)
            pause = road.turns.remaining(floor_keys, s["_speech_observed"])
            if (
                pause
                and dialogue
                and isinstance(road.turns, FairSpeakingTurns)
                and "say" in opts
                and not closing
            ):
                # Only an already heard line may open a cut-in. A pending write,
                # masked speaker or one's own voice still keeps the usual pause.
                preview = dict(ctx)
                ids = reply_options(view, seat, preview, None)
                dialogue.timing(view, preview, ids, road.turns, s["_speech_observed"])
                if dialogue.openings:
                    pause = 0.0
            if pause and ("say" in opts or closing):
                oil["speaker_busy"] = 1
                if voice_only:
                    # This physical recovery can finish before the speaker does.
                    return Result(s, min(pause, 0.25))
                if closing or not any(a not in ("say", "PASS", "WAIT") for a in opts):
                    return Result(s, pause)
                ctx.pop("discussion", None)
                opts = [a for a in opts if a != "say"]
                if (
                    isinstance(road.turns, FairSpeakingTurns)
                    and not ctx["danger"]
                    and ctx["job"].get("stage") != "standoff"
                    and any(a.startswith(("GO ", "MOVE ")) for a in opts)
                ):
                    # A live voice never blocks a move. The player may decide to
                    # listen and revisit the exchange after the step. No text yet.
                    ctx["listen_on_move"] = True
        elif not remark:
            # Don't let the fastest model claim every conversational turn.
            # Protect a re-offer from competing in-place drafts in this
            # audience. Ordinary actions and paired steps keep running.
            recovering = bool(road and seat.get("revisit_exchange"))
            partners = (
                discussion_partners(name, audience, ctx, recovering=recovering)
                if road
                else audience
            )
            job = ctx.get("job", {})
            gathering = bool(
                road
                and (
                    closing
                    or job.get("at_gathering")
                    or job.get("mustering")
                    or job.get("stage") == "standoff"
                )
            )
            floor = voice.enter_context(
                interactions.discussion(
                    partners,
                    stop,
                    optional=optional or listening or bool(dialogue and closing),
                    mixed=not (ctx.get("discussion") or listening or recovering or gathering),
                    limit=2 if road else None,
                    coordinated=bool(dialogue),
                )
            )
        if floor == "occupied" and (listening or (dialogue and closing)):
            # A voluntary listen or closing reflection can use background time.
            # A competing draft isn't speech. Let this player decide again
            # without blocking that speaker. Actual delivery still takes the
            # normal audience reservation and verifies a current private view.
            if interactions.speech_since(name, since):
                oil["speech_refreshes"] = 1
                return Result(s, 0.05)
            oil["listening_overlap" if listening else "reflection_overlap"] = 1
        elif floor == "occupied":
            oil["parallel_actions"] = 1
            ctx.pop("discussion", None)
            opts.remove("say")
        elif floor != "ready":
            oil["discussion_waits"] = 1
            if floor == "busy":
                seat["defer_discussion"] = True
            return Result(s, 0.05)
        elif audience and not remark and interactions.speech_since(name, since):
            # Another line landed during observation. Refresh before spending
            # an inference on an exchange that already moved on.
            oil["speech_refreshes"] = 1
            return Result(s, 0.05)
        if remark:
            action, words = remark
            walking = False
            decided_at = time.monotonic()
        elif follow:
            action, words = follow, ""
        elif in_formation and formation:
            action, words = "KEEP PACE", ""
        elif walking and trip:
            action, words = trip, ""
        elif opts == ["WAIT"]:
            seat.pop("departure", None)
            return Result(s, 4, resting=True)
        else:
            if not voice_only:
                seat.pop("travelling", None)
            if s["models"][name] != "rules":
                if ctx.get("overheard_lead") and not ctx["job"].get("witness"):
                    oil["heard_lead"] = True
                # A closing reply is this player's last turn. Travel remains a
                # current choice, but a scheduled second action cannot run.
                if not closing and not voice_only:
                    offer_follow_up(ctx, opts)
                companions = (audience - {name}).intersection(CAST)
                can_chat = (
                    road is not None
                    and not closing
                    and not ctx["danger"]
                    and ctx["job"].get("stage") != "standoff"
                    and bool(companions)
                )
                if ctx.get("discussion"):
                    oil["speech_offered"] = 1
                    # A break in the conversation is not a movement order.
                    # The player can combine a reply and a legal step or do
                    # either alone. Keep rally, departure and combat decisions
                    # separate. Never infer a destination from someone's words.
                    steps = []
                    if can_chat and not ctx.get("rally") and not ctx["job"].get("at_gathering"):
                        steps = [a for a in opts if a.startswith(("MOVE ", "GO "))]
                    opts = ["say", "PASS", *steps]
                    if steps:
                        oil["exchange_step_offered"] = 1
                elif "say" in opts:
                    oil["speech_mixed_offered"] = 1
                # An occupied floor defers a standalone exchange. It needn't
                # silence an optional line on an independently chosen step.
                if (
                    can_chat
                    and ("say" in opts or floor == "occupied")
                    and not ctx.get("group_call")
                ):
                    ctx["personal_listeners"] = sorted(
                        companions.intersection(ctx["likely_clear_at"])
                    )
                if listening:
                    ctx["after_listening"] = True
                    if voice_only:
                        oil["listened_in_recovery"] = 1
                    if can_chat and "say" in opts:
                        ctx["goal"] += (
                            " You wanted to listen after stepping. Check who can hear you"
                            " now and what you heard. You can speak now, act or stay quiet."
                        )
                        oil["after_listening_offered"] = 1
                if (
                    can_chat
                    and ("say" in opts or floor == "occupied")
                    and any(a.startswith(("MOVE ", "GO ")) for a in opts)
                ):
                    ctx["moving_companions"] = sorted(companions)
                    ctx["dual_action"] = True
                    if road and isinstance(road.turns, FairSpeakingTurns):
                        ctx["independent_voice"] = True
                    step_forecast(view, ctx, opts)
                    oil["step_speech_offered"] = 1
                    if floor == "occupied" and "say" not in opts:
                        ctx["step_only_voice"] = True
                        oil["parallel_step_offers"] = 1
                if (
                    escort
                    and seat.get("revisit_exchange")
                    and ("say" in opts or ctx.get("step_only_voice"))
                ):
                    # Keep the opportunity, never the uncommitted words.
                    if isinstance(seat["revisit_exchange"], str):
                        ctx["wanted_to_address"] = seat["revisit_exchange"]
                    ctx["goal"] += (
                        " The situation changed before you spoke. Check who is here and "
                        "what you heard most recently. Decide whether you still have "
                        "something to say."
                    )
                    if "say" in opts:
                        oil["speech_reoffered"] = 1
                query = focus(ctx, seat)
                if road and ("say" in opts or ctx.get("step_only_voice")):
                    conversation_context(ctx, seat)
                    if attention and attention.check_listener:
                        ctx["check_listener"] = True
                    if dialogue:
                        turns = road.turns if not closing else None
                        dialogue.offer(
                            view,
                            seat,
                            ctx,
                            oil,
                            turns=turns if isinstance(turns, FairSpeakingTurns) else None,
                            observed=s.get("_speech_observed", 0.0),
                        )
                        if ctx.get("interrupt_options"):
                            oil["speech_cut_in_offered"] = 1
                    elif attention and not closing:
                        idea = attention.offer(ctx, oil)
                    if "conversation" in ctx:
                        oil["social_context"] = 1
                    if ctx.get("question_for_you"):
                        oil["direct_question_offered"] = 1
                    if ctx.get("incoming_question"):
                        oil["reply_reopened"] = 1
                if escort and ctx.get("question_for_you") and isinstance(ledger, Ledger):
                    # Only older, personally heard lines. Historical text is never a new order.
                    ctx["recalled_history"] = ledger.memories(name, query, since=0)
                if welcome and (
                    ctx.get("asked_by") or ctx.get("journey_memory", {}).get("stage") == "search"
                ):
                    ctx["older_memories"] = ledger.memories(name, query, since=welcome[0])
            if road and isinstance(road.turns, FairSpeakingTurns) and "say" in opts:
                voice.enter_context(road.turns.considering(name, floor_keys, s["_speech_observed"]))
            intent = decide(private_state(s), name, view, ctx, opts, default, models)
            receive(s, name, intent)
            if ctx.get("discussion") and intent.failures:
                oil["speech_provider_failures"] = (
                    oil.get("speech_provider_failures", 0) + intent.failures
                )
            if not intent.choice or (stop.is_set() and intent.choice[0] != "say"):
                return Result(s, 1.0)
            action, words = intent.choice
            if dialogue and ctx.get("conversation_mode"):
                if ctx.get("invalid_speech_plan"):
                    bump(oil, "malformed")
                proposal = words if action == "say" else ctx.get("step_line", "")
                if not dialogue.choose(view, seat, ctx, proposal, oil):
                    if action in ("say", "HOLD"):
                        return Result(s, 0.25)
                    ctx.pop("step_line", None)
                    ctx.pop("listen_after_step", None)
                elif ctx.get("plan_only") and ctx.get("intent_choice") != "hold":
                    bump(oil, "planned_while_busy")
            if attention and ctx.get("check_listener"):
                attention.check_listener = False
            if idea and attention:
                attention.decide(idea, ctx, action, oil)
            if road and ("say" in opts or ctx.get("step_only_voice")):
                if action == "say" or ctx.get("step_line"):
                    if personal_line(
                        view,
                        words or ctx.get("step_line", ""),
                        intent.voice,
                        ctx.get("personal_to"),
                    ):
                        oil["personal_selected"] = 1
                    if "?" in (words or ctx.get("step_line", "")):
                        oil["question_proposed"] = 1
                elif action != "PASS" and not ctx.get("listen_after_step"):
                    oil["other_choice"] = 1
            if (
                road
                and listening
                and not (oil.get("speaker_busy") and isinstance(road.turns, FairSpeakingTurns))
            ):
                road.listening.discard(name)
                if oil.get("after_listening_offered") and action == "say":
                    oil["after_listening_chosen"] = 1
            if escort:
                if (
                    ctx.get("asked_by")
                    and not ctx.get("reacting")
                    and (action == "say" or ctx.get("step_line"))
                ):
                    s["_reply_to"] = ctx["asked_by"]
                if action == "say":
                    s["_voice"] = intent.voice
                    if ctx.get("personal_to"):
                        s["_personal_to"] = ctx["personal_to"]
                    elif (
                        road
                        and ctx.get("company_ok") is True
                        and not ctx.get("selected_next")
                        and not ctx.get("asked_by")
                        and not ctx.get("question_for_you")
                    ):
                        s["_company_ok"] = True
                        s["_open_air"] = ctx.get("open_air") is True
                        s["_prior_listener"] = independent_listener(view, ctx, words, intent.voice)
                        if public_topic(view, words):
                            s["_social_aside"] = True
                if "possibly_missed" in ctx:
                    seat["working"]["uncertain_call"]["remaining"] -= 1
                    oil["speech_distance_reminders"] = 1
                seat.pop("departure", None)
                if oil.get("speech_reoffered") and not ctx.get("step_line"):
                    seat.pop("revisit_exchange", None)
                    if action != "say":
                        oil["speech_reconsidered_silent"] = 1
            if action == "say" and not ctx.get("discussion"):
                oil["speech_mixed_chosen"] = 1
            decided_at = intent.done
        if dialogue and dialogue.active:
            s["_speech_purpose"] = dialogue.active
            if dialogue.active.kind == "sing" and not dialogue.active.target:
                s["_social_aside"] = casual_remark(words, ctx["job"])
        if action != "say":
            # Release the discussion floor before a contested tile. Ordinary
            # speech keeps it through the receipt, except during a breath.
            voice.close()
        if (
            ctx.get("listen_on_move")
            and ctx.get("listen_after_step")
            and action.startswith(("GO ", "MOVE "))
        ):
            oil["listen_requested"] = 1
            oil["listen_while_busy"] = 1
        if oil.get("step_speech_offered") and action.startswith(("GO ", "MOVE ")):
            oil["step_chosen_with_offer"] = 1
            if ctx.get("listen_after_step"):
                oil["listen_requested"] = 1
            if ctx.get("step_line"):
                oil["step_line_selected"] = 1
                if road and addresses_self(name, ctx["step_line"]):
                    # A bad aside cannot cancel a separately chosen step.
                    ctx.pop("step_line")
                    oil["speech_chosen"] = oil.get("speech_chosen", 0) + 1
                    road.reject_address(s, name)
                elif ctx.get("company_ok"):
                    oil["company_line_selected"] = 1
                    if ctx.get("open_air"):
                        oil["open_air_selected"] = 1
        if action == "HOLD":
            # No claim, reply settlement, movement or scheduled follow-up. Wake
            # only this seat after the current line or on new private hearing.
            assert road and road.turns
            keys = {"actor:" + name}
            if ctx.get("intended"):
                keys.add("actor:" + ctx["intended"])
            wait_for = road.turns.remaining(keys, road.turns.clock())
            return Result(s, wait_for or 1.0, resting=True)
        if action in ("WAIT", "PASS", "END TRIP", "say"):
            seat.pop("rally_check", None)
        if action == "PASS":
            remember_intention(seat, ctx)
            oil["speech_passed"] = oil.get("speech_passed", 0) + 1
            if not dialogue or ctx.get("intent_choice") != "defer":
                finish_exchange(seat, ctx)
            return Result(s, 0.05, reflected=closing)
        keeping_pace = action == "KEEP PACE" and formation is not None
        if keeping_pace and formation:
            action, words = formation[1], ""
        if action == "END TRIP":
            seat["working"].pop("heading_check", None)
            seat["working"].pop("unconfirmed_trip", None)
            seat["working"].pop("trip", None)
            seat["working"].pop("diversion", None)
            seat.pop("travelling", None)
            seat.pop("act_next", None)
            resolve_promise(seat, oil, s["turn"], "changed_plan")
            oil["trips_abandoned"] = 1
            return Result(s, 1)
        if action == "WAIT":
            remember_intention(seat, ctx)
            seat.get("working", {}).pop("heading_check", None)
            seat.get("working", {}).pop("unconfirmed_trip", None)
            # A deliberate wait satisfies the quiet turn after speaking.
            # Otherwise a waiting player could never answer a new question.
            seat.pop("act_next", None)
            resolve_promise(seat, oil, s["turn"], "chose_wait")
            return Result(s, 5, resting=True, reflected=closing)
        leaving = departure(ctx, action) if escort and not walking else None
        if leaving and s["models"][name] != "rules":
            if leaving != previous_exit:
                seat["departure"] = leaving
                oil["departure_checks"] = 1
                if attention and not dialogue:
                    attention.interrupted_step(view, ctx, oil)
                return Result(s, 0.05)
            seat.pop("route_check", None)
        elif not walking and s["models"][name] != "rules":
            reviewing_rally = "rally_check" in seat
            if escort and reconsider_rally(seat, ctx, action):
                oil["rally_checks"] = 1
                if attention and not dialogue:
                    attention.interrupted_step(view, ctx, oil)
                return Result(s, 0.05)
            if reviewing_rally:
                oil["rally_reconsidered"] = 1
            elif escort and reconsider_detour(seat, ctx, action):
                oil["detours_considered"] = 1
                if attention and not dialogue:
                    attention.interrupted_step(view, ctx, oil)
                return Result(s, 0.05)
            elif reconsider_return(seat, ctx, action):
                oil["route_checks"] = 1
                if attention and not dialogue:
                    attention.interrupted_step(view, ctx, oil)
                return Result(s, 0.05)
        draft = None
        if (
            road
            and walking
            and "say" in opts
            and not closing
            and s["models"][name] not in ("rules", "peer")
            and not stop.is_set()
        ):
            draft = road.start_line(s, name, view, ctx, action, models)
        with selected_action(oil, action, stop):
            if stop.is_set():
                return Result(s, 0)
            accepted = submit_choice(
                s,
                api,
                name,
                view,
                action,
                words,
                stop,
                interactions,
                since,
                decided_at,
                release_discussion=voice.close,
            )
        if draft:
            draft.moved = accepted
            if accepted and draft.started.is_set() and not draft.future.done():
                oil["moving_during_thought"] = 1
        # Some speakers explicitly chose a personal aside independently of
        # a move. Only a *known* refused move can take this path. A timeout,
        # uncertain act, conditional remark or change of plans never can.
        if (
            not accepted
            and road
            and "say" in opts
            and not stop.is_set()
            and action.startswith(("MOVE ", "GO "))
            and any(
                oil.get(k)
                for k in (
                    "discard_step_local_scene",
                    "discard_step_coverage",
                    "discard_route_coverage",
                )
            )
            and independent_aside(view, ctx)
        ):
            fresh_since = interactions.snapshot()
            fresh = observe(s, api, name)
            volume = ctx.get("selected_voice", "normal")
            aside = ctx["step_line"]
            if (
                not stop.is_set()
                and independent_aside(fresh, ctx)
                and speech_change(
                    view,
                    fresh,
                    words=aside,
                    voice=volume,
                    personal=True,
                    reply_to=ctx.get("asked_by"),
                )
                is None
            ):
                s["_voice"] = volume
                s["_personal_to"] = ctx["personal_to"]
                with selected_action(oil, "say", stop):
                    accepted = submit_choice(
                        s,
                        api,
                        name,
                        fresh,
                        "say",
                        aside,
                        stop,
                        interactions,
                        fresh_since,
                        decided_at,
                    )
                if accepted:
                    oil["aside_without_step"] = 1
                    action, words, view = "say", aside, fresh
                    leaving = None
                    active_trip = False
                    ctx.pop("step_line")
        if not accepted:
            if keeping_pace:
                seat["working"].pop("formation", None)
            if paired:
                oil["step_speech_refused"] = 1
            if road and ctx.get("step_line") and not stop.is_set():
                if not dialogue:
                    road.attention[name].interrupt(view, ctx, ctx["step_line"], oil)
                # The step never earned a receipt. Its subject stays in
                # private attention, never a draft to send or a move to replay.
                # A listen-only choice is conditional on taking the step.
                # It supplies no evidence that the player wanted to talk.
                listener = ctx.get("asked_by") or addressee(view, ctx["step_line"])
                seat["revisit_exchange"] = listener or True
                oil["step_exchange_retained"] = 1
                if listener:
                    oil["step_listener_retained"] = 1
            if (
                escort
                and action == "say"
                and (oil.get("speech_stale") or oil.get("speech_yielded"))
            ):
                if attention and not dialogue and not stop.is_set():
                    attention.interrupt(view, ctx, words, oil)
                seat["revisit_exchange"] = addressee(view, words) or True
            if "reviewing" in seat:
                seat["reviewing"].setdefault("reason", "changed_before_submit")
            # Yield one turn after two unsuccessful unsolicited drafts. A
            # failed delivery never marks the topic as heard or answered.
            if (
                action == "say"
                and not stop.is_set()
                and not seat.get("recheck_company")
                and not ctx.get("question_for_you")
                and (topic := ctx.get("discussion"))
            ):
                attempts = seat.setdefault("discussion_attempts", {})
                attempts[topic] = attempts.get(topic, 0) + 1
                if attempts[topic] >= 2:
                    seat["defer_discussion"] = True
                    attempts.pop(topic)
            fresh_choice = road and decided_at is not None and oil.get("stale")
            return Result(s, 0.05 if fresh_choice or (escort and action == "say") else 0.25)
        remember_intention(seat, ctx)
        # Use the receipt for movement memory, but never silently replace the
        # speaker's chosen audience with the audience of a rebound move.
        chosen_view, chosen_action = view, action
        view = s.pop("_accepted_view", view)
        action = s.pop("_accepted_action", action)
        if keeping_pace and formation:
            seat["working"]["formation"] = asdict(formation[0])
            oil["formation_continued" if in_formation else "formation_accepted"] = 1
            seat["escort_intention"] = "stay alongside"
        elif action != "say":
            seat.get("working", {}).pop("formation", None)
        if attention:
            attention.observe_road(view, seat)
        if road and oil.get("listen_requested"):
            road.listening.add(name)
            oil["listen_after_step"] = 1
        paired_step = (
            road
            and ctx.get("step_line")
            and action.startswith(("GO ", "MOVE "))
            and road.remember_step(
                name,
                chosen_view,
                chosen_action,
                ctx["step_line"],
                ctx.get("selected_voice", "normal"),
                context=ctx,
                observed=s.get("_speech_observed", 0.0),
            )
        )
        if paired_step:
            oil["step_speech_queued"] = 1
            if ctx.get("discussion"):
                oil["exchange_step_queued"] = 1
            # Only a confirmed step can carry the new attempt. Choosing a
            # line with movement is not a decision to remain silent.
            if seat.pop("revisit_exchange", None):
                oil["step_speech_reconsidered"] = 1
        if leaving:
            oil["departures_confirmed"] = 1
            if action.startswith("GO "):
                seat["confirmed_exit"] = {k: v for k, v in leaving.items() if k != "origin"}
        elif walking and outward:
            seat["confirmed_exit"] = outward
        if "reviewing" in seat:
            outcome = (
                "direct"
                if follow
                else ("reselected" if action == ctx.get("available_promise") else "changed_plan")
            )
            resolve_promise(seat, oil, s["turn"], outcome)
        if action == "say":
            if road and not (dialogue and dialogue.active and dialogue.active.independent_voice):
                road.pace.delivered(name, words)
            linked = dialogue.receipt(oil, words) if dialogue else False
            if attention and not dialogue:
                attention.spoke(view, ctx, words, oil)
                if oil.get("thought_spoken"):
                    seat.pop("revisit_exchange", None)
            if escort and "?" in words:
                oil["question_committed"] = 1
            recipient = addressee(view, words) if escort else None
            unrelated = bool(
                recipient and ctx.get("question_for_you") and recipient != ctx.get("asked_by")
            )
            if dialogue and ctx.get("question_for_you") and not linked:
                unrelated = True
            if escort and ctx.get("question_for_you") and not unrelated:
                oil["reply_committed"] = 1
            if escort and personal_line(
                view, words, s.get("_voice", "normal"), s.get("_personal_to")
            ):
                oil["personal_committed"] = 1
            if oil.get("after_listening_chosen"):
                oil["after_listening_committed"] = 1
            if remark:
                oil["walking_spoken"] = 1
                if paired:
                    oil["step_speech_committed"] = 1
                    if oil.get("distant_audience_checked"):
                        oil["distant_audience_committed"] = 1
                    if paired.discussion:
                        oil["exchange_step_committed"] = 1
                    if paired.question and not unrelated:
                        oil["walking_reply_committed"] = 1
            if oil.get("speech_reoffered"):
                oil["speech_reconsidered_delivered"] = 1
            if s.get("_voice", "normal") != "normal":
                audience.update(
                    who
                    for who, distance, _ in listeners(view, voice=s["_voice"]).values()
                    if who and distance == "in earshot"
                )
            interactions.spoke(s.get("_exchange", audience))
            # Speaking to a third person cannot settle the original question.
            if not unrelated and not oil.get("intent_phrase"):
                remember_reply(seat, ctx, words)
                finish_exchange(seat, ctx)
                if linked and not ctx.get("discussion"):
                    settle_question(seat, ctx)
            if not closing and not oil.get("intent_phrase"):
                retain_follow_up(seat, view, ctx, words)
                if "unconfirmed_trip" in seat.get("working", {}):
                    oil["trip_confirmation_needed"] = 1
            if "follow_up" in seat:
                track_promise(seat, oil, s["turn"])
            elif (
                ((remark and trip and (not paired or paired.target)) or active_trip)
                and "unconfirmed_trip" not in seat.get("working", {})
                and "heading_check" not in seat.get("working", {})
                and not ctx.get("selected_next")
            ):
                # Preserve permission to continue an existing trip only. The
                # next private read must still confirm it and check interruptions.
                seat["travelling"] = True
                seat["trip_revision"] = view.get("speech_revision")
                seat["trip_echo"] = words
                if active_trip:
                    oil["trip_kept_through_speech"] = 1
            if remark and not closing:
                # The remark already used this step's speech opportunity.
                # Let the scheduler check for the next move without a second rest.
                return Result(s, 0.0)
        elif walking:
            oil["continued"] = 1
            if "responsibility" in ctx and ctx.get("escort_distance", 0) >= 2:
                oil["closing_gap_step"] = 1
            if draft and draft.future.done():
                # A completed thought should not spend another second in the
                # queue. Never wait for a slow model or poll a pending draft.
                return Result(s, 0.05)
        # Independent road turns can refresh while their companions move.
        # Keep the ordinary cadence for combat, rest and non-player seats.
        if (
            road
            and (action == "say" or action.startswith(("MOVE ", "GO ")))
            and not closing
            and not ctx["danger"]
            and ctx["job"].get("stage") != "standoff"
            and s["models"][name] not in ("rules", "peer")
        ):
            return Result(s, 0.0 if paired_step or oil.get("listen_after_step") else 0.1)
        return Result(s, 1.0, reflected=closing and action == "say")


def work(
    local: Data,
    name: str,
    api: Table,
    models: Models,
    stop: threading.Event,
    ledger: Ledger,
    interactions: Interactions,
) -> Result:
    """Only this seat's private copy is mutable on the worker."""
    if stop.is_set():
        return Result(local, 0)
    try:
        with seat_access(api, local, name):
            if local["models"][name] == "peer":
                renew(api, local, local["seats"][name])
                local["errors"].pop(name, None)
                return Result(local, 30)
            if local["phase"] in ("Shipment", "Escort"):
                try:
                    return company_turn(local, name, api, models, stop, ledger, interactions)
                finally:
                    if isinstance(interactions, WalkingTable) and name in interactions.dialogues:
                        interactions.dialogues[name].settle_turn(
                            local["oil"], name in interactions.remarks
                        )
            acted = turn(local, api, name, models, stop, ledger.memories, interactions)
            local["errors"].pop(name, None)
            return Result(local, 1 if acted else 4, resting=not acted)
    except ObservationPending:
        local["oil"]["projection_waits"] = 1
        return Result(local, 0.4)
    except Pending:
        # The server declined this turn. Observe from scratch, never replay an act.
        local["oil"]["retries"] = 1
        if not local["oil"].get("observe_declined"):
            local["oil"]["submission_declined"] = 1
        return Result(local, 1.05)
    except (OSError, ValueError, TimeoutError):
        local["oil"]["retries"] = 1
        local["oil"]["local_faults"] = 1
        local["errors"].setdefault(name, "Seat waiting for a fresh observation.")
        return Result(local, 2)
    return Result(local, 5)


def seat_copy(s: Data, name: str, paid: bool) -> Data:
    local = private_state(s)
    local.update({k: s[k] for k in ("actor", "owner", "game", "scope", "oil_beats") if k in s})
    local.setdefault("errors", {})
    local.update(
        phase=s.get("phase", "Shipment"),
        seats={name: deepcopy(s["seats"][name])},
        oil={"paid": paid},
    )
    return local


def unconfirmed_step_reason(counts: Data) -> str | None:
    """Classify a combined proposal before any speech is eligible to dispatch."""
    if not counts.get("step_line_selected") or counts.get("step_speech_queued"):
        return None
    for key in counts:
        if key.startswith(("discard_step_", "discard_route_")):
            return key.split("_", 2)[2]
    for reason in (
        "self_address_blocked",
        "departure_checks",
        "rally_checks",
        "detours_considered",
        "route_checks",
        "projection_waits",
        "retries",
    ):
        if counts.get(reason):
            return reason
    return "unconfirmed"


def collect(s: Data, name: str, result: Result) -> None:
    local = result.state
    if reason := unconfirmed_step_reason(local["oil"]):
        local["oil"]["line_before_step_" + reason] = 1
    merge_role(s, local, name)
    s["seats"][name] = local["seats"][name]
    oil = s.setdefault(
        "oil" if s.get("phase", "Shipment") in ("Shipment", "Escort") else "exploration", {}
    )
    for k, value in local["oil"].items():
        if k == "heard_lead":
            oil["lead_users"] = sorted({*oil.get("lead_users", []), name})
        elif k != "paid":
            oil[k] = oil.get(k, 0) + value
    if s.get("phase") == "Escort":
        # Private run totals only. Never pass drafts or other seats' choices to a model.
        totals = s.setdefault("conversation_counts", {}).setdefault(name, {})
        for k, value in local["oil"].items():
            if k.startswith(
                ("intent_", "speech_", "stale_", "walking_stale_", "line_before_step_")
            ) or k in (
                "walking_spoken",
                "parallel_step_offers",
                "step_speech_offered",
                "step_line_selected",
                "step_speech_queued",
                "social_context",
                "question_proposed",
                "question_committed",
                "reply_committed",
                "direct_question_offered",
                "reply_reopened",
                "other_choice",
                "personal_selected",
                "personal_committed",
                "listen_requested",
                "listen_after_step",
                "after_listening_offered",
                "after_listening_committed",
            ):
                totals[k] = totals.get(k, 0) + value
    # Shutdown also collects in-flight seats, after the final scheduler tick.
    oil["speech_unconfirmed"] = oil.get("speech_chosen", 0) - oil.get("speech_committed", 0)
    if result.reflected:
        oil["reflected"] = sorted({*oil.get("reflected", []), name})
    for kind, data in local.get("timing", {}).items():
        for ms in data["recent_ms"]:
            measure(s, kind, ms / 1000)


def schedule(
    s: Data,
    api: Table,
    read: Reader,
    models: Models,
    save: Callable[[], None],
    stop: threading.Event,
    ledger: Ledger,
    *,
    shipment: bool,
) -> None:
    """One outstanding job per actor, across observation, reasoning and authorized submission."""
    stats = s.setdefault("oil" if shipment else "exploration", {})
    events = None
    if shipment and s.get("phase") == "Escort" and s.get("activity_runtime") == "activities":
        events = ActivityScheduler(CAST, stats, s.get("through", 0))
    start = time.monotonic() - stats.get("elapsed", 0)
    pending: dict[str, Future[Result]] = {}
    due = dict.fromkeys(CAST, 0.0)
    recovering: set[str] = set()
    pending_projection: set[str] = set()
    heard_since_turn: set[str] = set()
    resting: set[str] = set()
    refs = [s["models"][n] for n in CAST]
    # Preserve deterministic order for the provider-free regression fixture.
    width = (
        1
        if all(r == "rules" for r in refs)
        else (len(CAST) if any(r.startswith("openrouter:") for r in refs) else 2)
    )
    api.refresh_on_change = shipment
    with (
        ThreadPoolExecutor(max_workers=width + 1, thread_name_prefix="lantern-seat") as pool,
        ThreadPoolExecutor(max_workers=2, thread_name_prefix="lantern-speech") as speech,
    ):
        interactions = WalkingTable(
            speech,
            activities=events is not None,
            turns=(FairSpeakingTurns(seed=s["id"]) if s.get("fair_speech") else SpeakingTurns())
            if s.get("speech_turns")
            else None,
        )
        cues_worker = CueWorker(pool)
        cues_worker.turns = interactions.turns
        try:
            while not stop.is_set():
                check_host(api, s)
                t = time.monotonic()
                scene = read()
                measure(s, "scene_read", time.monotonic() - t)
                validate(scene)
                refresh(s, scene, ledger)
                elapsed = time.monotonic() - start
                stats["elapsed"] = elapsed
                if events is not None:
                    # Receiving words is separate from being interrupted by them.
                    # Never add an observer to the frozen grant set.
                    attention = dict(scene.witnesses)
                    for line in scene.lines:
                        if line["id"] in attention and (
                            target := social_target(
                                {"speaker": line["name"], "text": line["text"]}, {}
                            )
                        ):
                            attention[line["id"]] = attention[line["id"]] & {target}
                    events.observe(
                        time.monotonic(),
                        attention,
                        {row["id"]: row["name"] for row in scene.lines},
                        set(pending),
                    )
                for name in list(pending):
                    if not pending[name].done():
                        continue
                    result = pending.pop(name).result()
                    collect(s, name, result)
                    if events is not None:
                        book = interactions.dialogues.get(name)
                        counters = result.state["oil"]
                        if (
                            book
                            and book.pending
                            and interactions.turns
                            and any(
                                counters.get(key)
                                for key in (
                                    "intent_held",
                                    "intent_interrupted",
                                    "intent_phrase",
                                    "intent_delivered",
                                )
                            )
                        ):
                            now = interactions.turns.clock()
                            book.wake_at = now + interactions.turns.remaining(
                                {"actor:" + name}, now
                            )
                        if book and not book.pending:
                            book.wake_at = None
                        if book and book.wake_at is not None and result.resting:
                            result.delay = min(
                                result.delay, max(0.0, book.wake_at - time.monotonic())
                            )
                        events.finish(
                            name,
                            time.monotonic(),
                            result.delay,
                            result.resting or bool(counters.get("intent_phrase")),
                        )
                        continue
                    due[name] = time.monotonic() + result.delay
                    if result.resting:
                        resting.add(name)
                for audience in scene.witnesses.values() if events is None else ():
                    heard_since_turn.update(audience)
                    for listener in resting & audience:
                        resting.remove(listener)
                        due[listener] = 0
                if shipment and s.get("phase") == "Escort":
                    if cues_worker.escort(s, scene, elapsed, models, api, stop, observed=t):
                        save()
                        continue
                    if escort_direction(s, scene, elapsed, models, api, stop, read):
                        save()
                        continue
                    paid = "closing" in stats
                elif shipment:
                    if direction(s, scene, elapsed, models, api, stop, read, save, cues_worker):
                        save()
                        stop.wait(0.15)
                        continue
                    job = scene.shipment
                    assert job
                    paid = job.paid
                    s["status"] = (
                        f"The Missing Shipment · {job.delivered} of 3 intact crates delivered"
                    )
                    if paid:
                        s["status"] += " · Supper and closing conversation"
                else:
                    paid = False
                    cues_worker.explore(s, scene, api, read, models, save, stop)
                    s["status"] = "Exploring the harbor together."
                if events is not None:
                    windows: dict[str, ActivityWindow] = {}
                    voice: set[str] = set()
                    extra: list[Future[Intent]] = []
                    if cues_worker.pending is not None and not cues_worker.pending.done():
                        extra.append(cues_worker.pending)
                    for name in CAST:
                        if name in pending or (paid and name in stats.get("reflected", ())):
                            continue
                        busy = name in scene.recovering
                        windows[name] = ActivityWindow(
                            controlled=(not busy or name in scene.voice_ready)
                            and (name not in scene.players or scene.players[name].ready),
                            recovering=busy,
                        )
                        if name in interactions.remarks or name in interactions.listening:
                            voice.add(name)
                        book = interactions.dialogues.get(name)
                        if (
                            book
                            and book.pending
                            and book.wake_at is not None
                            and book.wake_at <= time.monotonic()
                        ):
                            voice.add(name)
                        draft = interactions.drafts.get(name)
                        if draft is not None:
                            if draft.future.done():
                                voice.add(name)
                            else:
                                extra.append(draft.future)
                    dispatch_plan = events.plan(
                        time.monotonic(),
                        windows,
                        capacity=width - len(pending),
                        voice=voice,
                        projecting=set(scene.projecting),
                        measure=lambda kind, seconds: measure(s, kind, seconds),
                    )
                    for name in dispatch_plan.ready:
                        if stop.is_set():
                            break
                        heard = name in events.heard
                        delay = events.dispatched(name, time.monotonic())
                        if delay is not None:
                            measure(s, "scheduler_wait", delay)
                        s["turn"] += 1
                        local = seat_copy(s, name, paid)
                        local["_hearing_wake"] = heard
                        pending[name] = pool.submit(
                            work,
                            local,
                            name,
                            api,
                            models,
                            stop,
                            ledger,
                            interactions,
                        )
                        stats["parallel"] = max(stats.get("parallel", 0), len(pending))
                    save()
                    timeout = max(0.0, dispatch_plan.deadline - time.monotonic())
                    if pending or extra:
                        waiting: list[Future[Any]] = [*pending.values(), *extra]
                        done, _ = wait(waiting, timeout=timeout, return_when=FIRST_COMPLETED)
                        if any(future in done for future in extra):
                            events.count("background_wakeups")
                    else:
                        stop.wait(timeout)
                    continue
                next_wake = None
                # A seat's due time can pass while its own observations are
                # being projected. Give a newly blocked seat one early wake.
                # A persistent backlog falls back to the ordinary poll bound.
                projecting = set(getattr(scene, "projecting", ()))
                early_wake = s.get("phase") == "Escort" and any(
                    name in due and name not in pending and due[name] <= time.monotonic()
                    for name in projecting - pending_projection
                )
                pending_projection = projecting
                for name in sorted((n for n in CAST if n not in pending), key=due.__getitem__):
                    busy = name in getattr(scene, "recovering", ())
                    window = ActivityWindow(
                        controlled=(not busy or name in getattr(scene, "voice_ready", ()))
                        and (
                            name not in getattr(scene, "players", {}) or scene.players[name].ready
                        ),
                        recovering=busy,
                    )
                    voice_work = s.get("phase") == "Escort" and (
                        name in interactions.remarks
                        or name in interactions.listening
                        or name in heard_since_turn
                        or (name in interactions.drafts and interactions.drafts[name].future.done())
                    )
                    if not window.eligible(voice_work=voice_work):
                        # Preserve the deadline. Time ineligible to act is
                        # distinct from time spent queuing for a worker.
                        recovering.add(name)
                        continue
                    if name in getattr(scene, "projecting", ()):
                        # Only affected observers wait for pending sensory work.
                        continue
                    if paid and name in stats.get("reflected", ()):
                        # Already spoke or deliberately rested during the closing scene.
                        continue
                    now = time.monotonic()
                    if name in recovering:
                        recovering.remove(name)
                        if due[name] and now >= due[name]:
                            measure(s, "recovery_wait", now - due[name])
                            due[name] = now
                    if stop.is_set() or len(pending) >= width:
                        break
                    if due[name] > now:
                        next_wake = due[name]
                        break
                    if due[name]:
                        measure(s, "scheduler_wait", now - due[name])
                    resting.discard(name)
                    heard_since_turn.discard(name)
                    s["turn"] += 1
                    pending[name] = pool.submit(
                        work,
                        seat_copy(s, name, paid),
                        name,
                        api,
                        models,
                        stop,
                        ledger,
                        interactions,
                    )
                    stats["parallel"] = max(stats.get("parallel", 0), len(pending))
                save()
                # Wake at the earliest eligible deadline, even when another
                # seat is still thinking. Retain the normal idle poll bound.
                timeout = (
                    0.25 if next_wake is None else min(0.25, max(0.0, next_wake - time.monotonic()))
                )
                if early_wake:
                    timeout = min(timeout, 0.075)
                if pending:
                    wait(pending.values(), timeout=timeout, return_when=FIRST_COMPLETED)
                else:
                    stop.wait(timeout)
        finally:
            # Fence any further submissions before waiting for already-started calls.
            stop.set()
            for name, future in pending.items():
                if not future.cancel():
                    collect(s, name, future.result())
            for draft in interactions.drafts.values():
                draft.future.cancel()
                stats["walking_stopped"] = stats.get("walking_stopped", 0) + 1
            if interactions.remarks:
                stats["step_speech_stopped"] = len(interactions.remarks)
            for dialogue in interactions.dialogues.values():
                dialogue.close(stats, "shutdown")
            save()


def play(
    s: Data,
    api: Table,
    read: Reader,
    models: Models,
    save: Callable[[], None],
    stop: threading.Event,
    ledger: Ledger,
) -> None:
    schedule(s, api, read, models, save, stop, ledger, shipment=True)


def explore(
    s: Data,
    api: Table,
    read: Reader,
    models: Models,
    save: Callable[[], None],
    stop: threading.Event,
    ledger: Ledger,
) -> None:
    schedule(s, api, read, models, save, stop, ledger, shipment=False)
