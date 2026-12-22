"""Host direction for a short escort outing. Only the two NPCs have host controllers."""

from __future__ import annotations

import threading

from domains.tabletop.convoy import ENDED
from kernel.lantern.director import Models, Reader, announce
from kernel.lantern.game import CAPTAIN, CAST, EAST, INN, QUAY, ROYAL, SITES, identity
from kernel.lantern.records import Scene
from kernel.lantern.transport import Data, HostError, Pending, Table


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


def direction(
    s: Data,
    scene: Scene,
    elapsed: float,
    models: Models,
    api: Table,
    stop: threading.Event,
    read: Reader,
) -> bool:
    """Return whether the host should read again before scheduling the next seats."""
    job = scene.convoy
    if not job:
        raise HostError("The escort contract is unavailable.")
    stats = s["oil"]
    stage = job.stage
    stats["stage"] = stage
    s["status"] = "Princess escort · " + stage
    traveller = scene.players[ROYAL]
    speeches = {
        "outbound": (
            ROYAL,
            "Ask for willing escorts through East Causeway to Wardens' Quay. Let them choose "
            "their roles.",
        ),
        "standoff": (
            CAPTAIN,
            "You block the crossing. Demand the princess. You might negotiate. Do not claim a "
            "fight or surrender.",
        ),
        "safe": (
            ROYAL,
            "You have arrived at Wardens' Quay. Thank those who helped without inventing details.",
        ),
        "withdrawn": (
            ROYAL,
            "You retreated to the inn. Acknowledge the return without claiming success.",
        ),
    }
    if stage in speeches and "escort-" + stage not in s["history"] and traveller.ready:
        role, goal = speeches[stage]
        if scene.players[role].ready and elapsed >= stats.get("cue_due", 0):
            try:
                announce(s, api, scene, read, models, stop, role, "escort-" + stage, goal, "")
                return True
            except Pending:
                stats["cue_due"] = elapsed + 3
    if stage in ENDED:
        finish = stats.setdefault("arrived", elapsed)
        if len(stats.get("reflected", [])) == len(CAST) or elapsed - finish > 75:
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
            if not any(
                p.entity in job.members(deed)
                and p.ready
                and p.position.zone == pos.zone
                and p.position.z == pos.z
                and abs(p.position.x - pos.x) + abs(p.position.y - pos.y) <= 2
                for p in scene.players.values()
            ):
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
    stats["step_due"] = elapsed + 5
    return True
