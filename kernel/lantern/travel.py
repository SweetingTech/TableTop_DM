"""Host direction for a short escort outing. Only the two NPCs have host controllers."""

from __future__ import annotations

import threading

from domains.tabletop.convoy import ENDED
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


def cue(s: Data, scene: Scene) -> tuple[str, Data] | None:
    """Prepare a private NPC prompt. Only the host can commit the eventual line."""
    job = scene.convoy
    if not job:
        raise HostError("The escort contract is unavailable.")
    stage = job.stage
    pos = scene.players[ROYAL].position
    if stage == "crossing" and (pos.x, pos.y) != SITES[EAST]:
        if scene.seconds < job.hold_until or near_traveller(scene, "join"):
            return None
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
        return None
    role, goal = speeches[stage]
    if not scene.players[role].ready or role in scene.recovering:
        return None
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


def gathering(s: Data, scene: Scene, destination: str) -> bool:
    """Allow an independent traveller's accepted trip or private opt-in to finish."""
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
    return assembled(scene, 1, arriving=arriving)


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
            together = gathering(s, scene, QUAY if stage == "safe" else INN)
            if not together and elapsed - finish < 90:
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
                if not assembled(scene, 2) and elapsed - began < 90:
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
            stats["assembled_at_crossing"] = assembled(scene, 2)
    stats["step_due"] = elapsed + 5
    return True
