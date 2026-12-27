"""Host direction for a short escort outing. Only the two NPCs have host controllers."""

from __future__ import annotations

import math
import re
import threading

from domains.tabletop.convoy import ENDED
from domains.tabletop.dialogue import unobstructed_range
from kernel.lantern.director import Models, Reader
from kernel.lantern.game import CAPTAIN, CAST, EAST, INN, QUAY, ROYAL, SITES, identity
from kernel.lantern.records import Scene
from kernel.lantern.transport import Data, HostError, Table


def prepare(s: Data, api: Table) -> None:
    for name, place in ((ROYAL, INN), (CAPTAIN, EAST)):
        x, y = SITES[place]
        api.command(
            s,
            "entity.spawn",
            "resident-" + identity(s, name),
            dict(
                entity_id=identity(s, name),
                name=name,
                entity_type="NPC",
                public_state=dict(zone_id=s["zone"], x=x, y=y, hp=10, max_hp=10, gold=0),
            ),
        )
    api.command(
        s,
        "entity.set_controllers",
        "escort-voices",
        dict(
            changes=[
                dict(entity_id=identity(s, name), controller_actor_id=s["actor"])
                for name in (ROYAL, CAPTAIN)
            ]
        ),
    )
    api.command(
        s,
        "convoy.open",
        "escort-contract",
        dict(
            traveller=identity(s, ROYAL),
            challenger=identity(s, CAPTAIN),
            start=identity(s, INN),
            checkpoint=identity(s, EAST),
            destination=identity(s, QUAY),
            company=[s["seats"][n]["entity"] for n in CAST],
        ),
    )
    s["escort_ready"] = True


def near_traveller(scene: Scene, deed: str) -> bool:
    assert scene.convoy
    pos = scene.players[ROYAL].position
    members = scene.convoy.members(deed)
    return any(
        p.entity in members
        and p.ready
        and p.position.zone == pos.zone
        and p.position.z == pos.z
        and abs(p.position.x - pos.x) + abs(p.position.y - pos.y) <= 2
        for p in scene.players.values()
    )


_ADDRESS = re.compile(
    r"^\s*((?:princess\s+)?elara|princess|(?:road\s+)?captain)\b\s*[,!:—?]",
    re.I,
)


def _question(s: Data, scene: Scene, stage: str) -> tuple[str, Data] | None:
    """Keep incremental direct text grants privately, even while the DM is busy."""
    stats = s.setdefault("oil", {})
    queue = stats.setdefault("escort_questions", [])
    cursor = stats.get("escort_question_cursor", s.get("start", 0))
    for line in getattr(scene, "lines", ()):
        if line["id"] <= cursor:
            continue
        cursor = line["id"]
        if line["kind"] != "tabletop.dialogue.speak" or line["name"] not in CAST:
            continue
        match = _ADDRESS.match(line["text"])
        if not match or "?" not in line["text"]:
            continue
        role = CAPTAIN if match[1].lower().endswith("captain") else ROYAL
        if role not in scene.witnesses.get(cursor, ()):
            continue
        queue.append(
            dict(role=role, asker=line["name"], text=line["text"], stage=stage, seq=cursor)
        )
    stats["escort_question_cursor"] = cursor
    while queue:
        first = queue[0]
        role = first["role"]
        npc, asker = scene.players[role], scene.players[first["asker"]]
        here, there = npc.position, asker.position
        if (
            first["stage"] != stage
            or not npc.ready
            or not asker.ready
            or not here.nearby(there, 8)
            or math.hypot(here.x - there.x, here.y - there.y) > unobstructed_range("NORMAL") / 4
        ):
            queue.pop(0)
            stats["npc_question_invalidated"] = stats.get("npc_question_invalidated", 0) + 1
            continue
        if role in scene.recovering:
            return None
        # Never put the host's sender identity, event key or positions into the prompt.
        return f"escort-question-{first['seq']}", dict(
            name=role,
            goal=(
                "Someone asked you a question. Answer in character from what you know, "
                "or choose PASS with empty text. Do not invent events or speak for others."
            ),
            question_for_you=first["text"],
            heard=scene.heard[role][-6:],
        )
    return None


def cue(s: Data, scene: Scene) -> tuple[str, Data] | None:
    """Prepare a private NPC prompt. Only the host can commit the eventual line."""
    job = scene.convoy
    if not job:
        raise HostError("The escort contract is unavailable.")
    stage = job.stage
    question = (
        _question(s, scene, stage)
        if stage in ("outbound", "standoff", "crossing", "safe", "withdrawn")
        else None
    )
    pos = scene.players[ROYAL].position
    if stage == "crossing" and (pos.x, pos.y) != SITES[EAST]:
        if scene.seconds < job.hold_until or near_traveller(scene, "join"):
            return question
        stage = "separated"
    speeches = {
        "outbound": (
            ROYAL,
            "Ask for willing escorts through East Causeway to Wardens' Quay. Let them choose "
            "their roles. Suggest meeting at East Causeway, then at the quay.",
        ),
        "standoff": (
            CAPTAIN,
            "You block the crossing. Demand the princess. You might negotiate. Do not claim a "
            "fight or surrender.",
        ),
        "crossing": (
            ROYAL,
            "Passage is secured. Invite willing escorts to gather beside you at East Causeway "
            "before walking to Wardens' Quay. Make no claims about who has arrived.",
        ),
        "separated": (
            ROYAL,
            "Passage is already secured. You cannot walk alone to Wardens' Quay. "
            "Call out once for a willing companion to come back within two steps of you. "
            "Do not assign anyone or claim they answered.",
        ),
        "safe": (
            ROYAL,
            "You have arrived at Wardens' Quay. Thank those who helped. Invite everyone "
            "who travelled with you to meet here, including those who never took a guard "
            "role. Do not claim they have arrived.",
        ),
        "withdrawn": (
            ROYAL,
            "You retreated to the inn. Acknowledge the return without claiming success.",
        ),
    }
    if stage not in speeches or "escort-" + stage in s["history"]:
        return question
    role, goal = speeches[stage]
    if not scene.players[role].ready or role in scene.recovering:
        return question
    return "escort-" + stage, dict(
        name=role,
        goal=goal,
        world_seconds=scene.seconds,
        heard=scene.heard[role][-6:] if stage in ("outbound", "standoff") else [],
    )


def assembled(scene: Scene, radius: int, *, arriving: set[str] | None = None) -> bool:
    """Physical attendance is a host pacing signal. Never send the roster to a seat."""
    assert scene.convoy
    pos = scene.players[ROYAL].position
    escorts = scene.convoy.members("join")
    return all(
        p.position.zone == pos.zone
        and p.position.z == pos.z
        and abs(p.position.x - pos.x) + abs(p.position.y - pos.y) <= radius
        for p in scene.players.values()
        if p.ready and (p.entity in escorts or (arriving and p.name in arriving))
    )


def approaching(s: Data, scene: Scene, destination: str) -> set[str]:
    """Match independent plans to the current seat and meeting, never to dialogue."""
    pos = scene.players[ROYAL].position
    arriving = set()
    for name in CAST:
        player = scene.players.get(name)
        seat = s.get("seats", {}).get(name, {})
        trip = seat.get("working", {}).get("trip")
        meeting = seat.get("working", {}).get("meeting")
        if (
            player
            and player.position.zone == pos.zone
            and player.position.z == pos.z
            and str(player.entity) == seat.get("entity")
            and s.get("models", {}).get(name) != "peer"
            and (
                meeting == {"place": destination, "choice": "meet"}
                or (
                    trip
                    and trip.get("name") == destination
                    and (trip.get("x"), trip.get("y"), trip.get("z")) == (pos.x, pos.y, pos.z)
                )
            )
        ):
            arriving.add(name)
    return arriving


def wait_for_company(
    s: Data, scene: Scene, destination: str, radius: int, elapsed: float, began: float
) -> tuple[bool, bool]:
    """Return (together, still waiting). A new best distance buys time, a loop does not."""
    assert scene.convoy
    arriving = approaching(s, scene, destination)
    if assembled(scene, radius, arriving=arriving):
        return True, False
    stage = scene.convoy.stage
    log = s["oil"].setdefault("gathering_progress", {}).setdefault(stage, {})
    members = scene.convoy.members("join")
    pos = scene.players[ROYAL].position
    until = began + 90
    for name in CAST:
        p = scene.players.get(name)
        if not p or not p.ready or (p.entity not in members and name not in arriving):
            continue
        if p.position.zone != pos.zone or p.position.z != pos.z:
            continue
        distance = abs(p.position.x - pos.x) + abs(p.position.y - pos.y)
        key = str(p.entity)
        progress = log.setdefault(key, dict(best=distance, last=began, bound=False))
        # A late, matching choice of destination gets one window. Repeated
        # announcements, toggling a choice and pacing cannot renew it.
        started = name in arriving and not progress["bound"]
        if distance < progress["best"] or started:
            progress.update(best=min(progress["best"], distance), last=elapsed)
            progress["bound"] |= started
        if distance > radius:
            until = max(until, progress["last"] + 90)
    return False, elapsed < until


def direction(
    s: Data,
    scene: Scene,
    elapsed: float,
    models: Models,
    api: Table,
    stop: threading.Event,
    read: Reader,
) -> bool:
    """Wait briefly for volunteers without moving them or requiring unanimity."""
    job = scene.convoy
    if not job:
        raise HostError("The escort contract is unavailable.")
    stats = s["oil"]
    stage = job.stage
    stats["stage"] = stage
    s["status"] = "Princess escort · " + stage
    traveller = scene.players[ROYAL]
    if stage in ENDED:
        finish = stats.setdefault("arrived", elapsed)
        if stage in ("safe", "withdrawn") and "closing" not in stats:
            together, waiting = wait_for_company(
                s, scene, QUAY if stage == "safe" else INN, 1, elapsed, finish
            )
            if waiting:
                s["status"] += " · Gathering the escort"
                return False
            stats["assembled_at_end"] = together
        closing = stats.setdefault("closing", elapsed)
        if len(stats.get("reflected", [])) == len(CAST) or elapsed - closing > 75:
            stats["finished"] = True
            stop.set()
        return False
    if ROYAL in scene.recovering:
        return False
    if traveller.ready:
        if stage == "standoff":
            if scene.players[CAPTAIN].ready:
                return False
        else:
            if elapsed < stats.get("step_due", 0) or scene.seconds < job.hold_until:
                return False
            if stage == "outbound" and elapsed < 40 and len(job.deeds) < len(CAST):
                return False
            pos = traveller.position
            deed = "rally" if stage == "crossing" and (pos.x, pos.y) == SITES[EAST] else "join"
            if deed == "rally":
                began = stats.setdefault("muster", elapsed)
                _, waiting = wait_for_company(s, scene, EAST, 2, elapsed, began)
                if waiting:
                    s["status"] += " · Regrouping at " + EAST
                    return False
            if not near_traveller(scene, deed):
                if stage == "crossing" and deed == "join":
                    s["status"] += " · Waiting for a nearby escort"
                return False
    if stop.is_set():
        return False
    try:
        api.command(
            s,
            "convoy.guide",
            f"walk-{job.revision}",
            dict(revision=job.revision),
            identity(s, ROYAL),
        )
    except HostError:
        # A simultaneous player action may have changed the contract. Only a
        # different committed revision can authorize a subsequent step.
        fresh = read()
        members = job.members("join")
        if fresh.convoy == job and all(
            fresh.players[n] == scene.players[n] for n in CAST if scene.players[n].entity in members
        ):
            raise
    else:
        if stage == "crossing" and "departed" not in stats:
            stats["departed"] = elapsed
            stats["assembled_at_crossing"] = assembled(
                scene, 2, arriving=approaching(s, scene, EAST)
            )
    stats["step_due"] = elapsed + 5
    return True
