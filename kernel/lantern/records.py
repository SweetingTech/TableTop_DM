"""A read-only, run-pinned DM projection. No projections enter a player's prompt."""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from uuid import UUID

from cognition.outing import Challenge, Outing, Record, Resolution, Site, Traveller, plan_encounter
from domains.tabletop.action_time import wait_seconds
from domains.tabletop.combat import AttackResult
from domains.tabletop.convoy import STORE, Convoy
from domains.tabletop.quests.contracts import QUESTS
from domains.tabletop.rules import attack_profile, capable
from domains.tabletop.shipment import SHIPMENT, Job
from domains.tabletop.spatial.perception import GridSpatialPerceptionResolver
from kernel.contracts import BranchKind
from kernel.database import IdleConnections, scoped_connections, transaction
from kernel.lantern.game import CAPTAIN, CAST, FOE, INN, ROYAL, SITES, beat_key, identity
from kernel.lantern.transport import Data, HostError
from kernel.state import BranchState


@dataclass
class Scene:
    players: dict[str, Traveller]
    records: list[Record]
    lines: list[Data]
    heard: dict[str, list[str]]
    seconds: int
    challenge: Challenge | None
    game_status: str
    session_status: str
    paused: bool
    beats: dict[str, tuple[int, str]] = field(default_factory=dict)
    witnesses: dict[int, set[str]] = field(default_factory=dict)
    previous: int = 0
    quests: dict[str, str] = field(default_factory=dict)
    purse: int = 0
    shipment: Job | None = None
    shipment_steps: dict[str, tuple[int, str]] = field(default_factory=dict)
    projecting: frozenset[str] = frozenset()
    convoy: Convoy | None = None
    recovering: frozenset[str] = frozenset()
    voice_ready: frozenset[str] = frozenset()

    @property
    def high(self) -> int:
        return self.records[-1].sequence if self.records else self.previous

    def sheet(self, s: Data, resolution: Resolution) -> tuple[str, str]:
        branch, run = UUID(s["scope"]["branch_id"]), UUID(s["scope"]["run_id"])
        heroes = tuple(self.players[n] for n in CAST)
        return Outing(
            branch, run, s["start"], tuple(p.entity for p in heroes), Site(s["zone"], 0, 0), INN
        ).review(
            branch=branch,
            run=run,
            resolved_at=s["resolved"],
            resolution=resolution,
            players=heroes,
            records=tuple(r for r in self.records if r.sequence > s["start"]),
        )

    def roster(self) -> list[Data]:
        return [
            dict(name=name, x=p.position.x, y=p.position.y, hp=p.hp)
            for name, p in self.players.items()
            if name in CAST or name in (ROYAL, CAPTAIN)
        ]


def pending_observers(cur, world: str, branch: str, entities: list[str]) -> set[str]:
    # A grant is committed independently of later witnesses of the same event.
    # Don't queue its recipient behind the rest of the crowd. The peer still
    # verifies completeness of the actual masked evidence on every request.
    cur.execute(
        """SELECT DISTINCT p.observer_entity_id::text
           FROM sim.outbox w JOIN sim.event_perceptions p ON p.event_id=w.event_id
           WHERE w.topic=%s AND w.published_at IS NULL
           AND p.observer_entity_id=ANY(%s::uuid[])
           AND NOT EXISTS (
             SELECT 1 FROM cognition.observations o
             WHERE o.world_id=p.world_id AND o.branch_id=p.branch_id
               AND o.observer_entity_id=p.observer_entity_id AND o.source_event_id=p.event_id
           )""",
        (f"world.{world}.branch.{branch}", entities),
    )
    return {key for (key,) in cur.fetchall()}


def await_projection(
    s: Data, dsn: str, entity: str, stop: threading.Event, pool: IdleConnections | None = None
) -> bool:
    """A different player may have committed after scheduling this seat.

    Give that specific witness's outbox time to drain before another expensive
    peer snapshot. No transaction spans a sleep. The peer still validates it.
    """
    scope = s["scope"]
    until = time.monotonic() + 1.5
    delay = 0.025
    while not stop.is_set():
        with (
            scoped_connections(pool),
            transaction(actor_id=UUID(s["actor"]), dsn=dsn) as db,
            db.cursor() as cur,
        ):
            if not pending_observers(cur, scope["world_id"], scope["branch_id"], [entity]):
                return not stop.is_set()
        remaining = until - time.monotonic()
        if remaining <= 0:
            break
        stop.wait(min(delay, remaining))
        delay = min(0.15, delay * 2)
    return False


def read_scene(s: Data, dsn: str, *, incremental: bool = False) -> Scene:
    world, branch, run = (s["scope"][k] for k in ("world_id", "branch_id", "run_id"))
    members = {n: seat["entity"] for n, seat in s["seats"].items()}
    ids = {**members, FOE: identity(s, FOE), "Mira": identity(s, "Mira")}
    if s.get("escort_ready"):
        ids.update({name: identity(s, name) for name in (ROYAL, CAPTAIN)})
    names = {v: k for k, v in ids.items()}
    with (
        transaction(actor_id=UUID(s["actor"]), dsn=dsn, isolation="REPEATABLE READ") as db,
        db.cursor() as cur,
    ):
        cur.execute(
            """SELECT p.state,g.status,ss.status FROM sim.branch_projections p
        JOIN sim.worlds w ON w.id=p.world_id
        JOIN sim.branches b ON b.id=p.branch_id AND b.world_id=w.id
        JOIN sim.runs r ON r.world_id=w.id AND r.branch_id=b.id
        JOIN tabletop.games g ON g.world_id=w.id
        LEFT JOIN tabletop.game_sessions ss ON ss.game_id=g.id AND ss.id=%s
        WHERE w.id=%s AND b.id=%s AND r.id=%s AND g.id=%s AND g.host_user_id=%s
        AND w.status='ACTIVE' AND b.branch_kind='CANONICAL' AND b.status='ACTIVE'
        AND r.status IN ('ACTIVE','RUNNING')""",
            (s.get("session"), world, branch, run, s["game"], s["owner"]),
        )
        row = cur.fetchone()
        if not row:
            raise HostError("The original table is no longer active.")
        raw, status, session = row
        # A full review still reads the original receipts once, on arrival home.
        at_home = s["phase"] == "Return" and all(
            raw["tabletop.spatial.positions"][key]["x"] == 0
            and raw["tabletop.spatial.positions"][key]["y"] == 0
            for key in members.values()
        )
        previous = s.get("through", 0) if incremental and not at_home else 0
        cur.execute(
            """SELECT c.seq_id,c.embodied_entity_id::text,c.command_type,
          CASE WHEN c.command_type='tabletop.spatial.move' THEN
             jsonb_build_array(c.result#>>'{result,zone_id}',c.result#>'{result,destination,x}',
              c.result#>'{result,destination,y}',
              (SELECT d#>'{values,z}' FROM jsonb_array_elements(c.result->'deltas') d
               WHERE d->>'projection'='tabletop.spatial.positions' AND d->>'operation'='SET'
               AND d->>'entity_id'=c.embodied_entity_id::text LIMIT 1))
          WHEN c.command_type='tabletop.combat.attack' THEN c.result->'result'
          WHEN c.command_type IN ('tabletop.convoy.act','tabletop.convoy.guide')
              THEN c.result->'result'
          WHEN c.command_type='tabletop.shipment.act' THEN c.result#>'{result,summary}'
          WHEN c.command_type IN ('tabletop.quest.accept','tabletop.quest.claim')
             THEN c.result#>'{result,title}'
          WHEN c.command_type='tabletop.dialogue.speak'
             AND c.result#>>'{result,volume}' IN ('NORMAL','LOUD','SHOUT')
             THEN c.result#>'{result,text}'
          WHEN c.command_type='tabletop.party.respond' THEN c.result#>'{result,kind}' END,
          c.committed_at,c.idempotency_key,c.actor_id::text
          FROM sim.command_log c WHERE c.world_id=%s AND c.branch_id=%s AND c.run_id=%s
          AND c.embodied_entity_id=ANY(%s::uuid[]) AND c.result->>'accepted'='true'
          AND c.seq_id > %s ORDER BY c.seq_id""",
            (world, branch, run, list(names), previous),
        )
        events = cur.fetchall()
        cur.execute(
            """SELECT p.observer_entity_id::text,c.seq_id FROM sim.command_log c
          JOIN sim.events e ON (e.run_id,e.actor_id,e.idempotency_key)
            =(c.run_id,c.actor_id,c.idempotency_key)
          JOIN sim.event_perceptions p ON p.event_id=e.event_id
          WHERE c.world_id=%s AND c.branch_id=%s AND c.run_id=%s
          AND c.command_type='tabletop.dialogue.speak' AND p.observer_entity_id=ANY(%s::uuid[])
          AND c.seq_id > %s
          AND p.outcome='DIRECT' AND p.allowed_payload_fields @> ARRAY['text']
          AND NOT p.hidden_payload_fields && ARRAY['text'] AND p.payload_overrides='{}'::jsonb""",
            (world, branch, run, list(names), previous),
        )
        heard = set(cur.fetchall())
        projecting = frozenset(
            names[key] for key in pending_observers(cur, world, branch, list(members.values()))
        )
        # The branch's action clock and the controller's wall clock are
        # independent. Query both in this snapshot, never as a per-seat RPC.
        cur.execute(
            """SELECT entity_id::text FROM cognition.controller_assignments
            WHERE world_id=%s AND branch_id=%s AND run_id=%s
              AND entity_id=ANY(%s::uuid[]) AND payload->>'mode'='AUTONOMOUS'
              AND (payload->>'next_due')::timestamptz > statement_timestamp()""",
            (world, branch, run, list(members.values())),
        )
        cooling = frozenset(names[key] for (key,) in cur.fetchall())
    bodies = raw["tabletop.entities"]
    players = {}
    for name, key in ids.items():
        pos = raw["tabletop.spatial.positions"][key]
        body = bodies[key]
        site = Site(str(pos["zone_id"]), pos["x"], pos["y"], pos.get("z", 0))
        players[name] = Traveller(UUID(key), name, site, body["hp"], capable(body))
    clock = raw["tabletop.clock"]["singleton"]
    records = []
    lines = []
    known: dict[str, list[str]] = {FOE: [], "Mira": []}
    if s.get("escort_ready"):
        known.update({ROYAL: [], CAPTAIN: []})
    beats = dict(s.get("known_beats", {})) if previous else {}
    shipment_steps = dict(s.get("oil_beats", {})) if previous else {}
    witnesses: dict[int, set[str]] = {}
    if previous:
        for npc_name in known:
            known[npc_name] = list(s.get("recent_heard", {}).get(npc_name, []))
    for observer, number in heard:
        witnesses.setdefault(number, set()).add(names[observer])
    for seq, actor, kind, detail, when, command_key, controller in events:
        if controller == s["actor"] and actor in (ids[FOE], ids["Mira"]):
            prefix = f"lantern:{s['id']}:oil-"
            if command_key.startswith(prefix):
                shipment_steps[command_key[len(prefix) :]] = (seq, kind)
            for beat in ("welcome", "challenge", "verdict"):
                if command_key == f"lantern:{s['id']}:{beat_key(s, beat)}":
                    beats[beat] = (seq, kind)
        place = None
        attack = None
        label = kind.removeprefix("tabletop.").replace(".", " ")
        if kind == "tabletop.spatial.move":
            zone, x, y, z = detail
            # An unverified floor must never count as a homecoming.
            place = Site(zone, x, y, z) if z is not None else None
            landmark = next((n for n, xy in SITES.items() if place == Site(s["zone"], *xy)), None)
            label = f"Moved to ({x}, {y})" + (" · " + landmark if landmark else "")
        elif kind == "tabletop.dialogue.speak":
            if not detail:
                continue
            label = detail
            for speaker in known:
                if (ids[speaker], seq) in heard:
                    known[speaker].append(detail)
        elif kind == "tabletop.combat.attack":
            attack = AttackResult.model_validate(detail)
            target = names.get(str(attack.target_id), "a traveller")
            label = f"Rolled {attack.attack_roll} against {target} · {attack.damage} damage"
        elif kind == "tabletop.party.respond":
            label = "Joined the party" if detail == "JOINED" else "Declined the invitation"
        elif kind in ("tabletop.convoy.act", "tabletop.convoy.guide"):
            label = detail["summary"]
            if pos := detail.get("position"):
                place = Site(s["zone"], pos["x"], pos["y"])
        elif kind == "tabletop.shipment.act":
            label = detail
        elif kind in ("tabletop.quest.accept", "tabletop.quest.claim"):
            label = ("Accepted · " if kind.endswith(".accept") else "Claimed reward · ") + detail
        records.append(Record(seq, UUID(actor), kind, place, attack))
        lines.append(dict(id=seq, at=when.isoformat(), name=names[actor], text=label, kind=kind))
        if kind == "tabletop.dialogue.speak":
            # Host-only event-time direct text grants, independent of later positions.
            lines[-1]["heardBy"] = sorted(witnesses.get(seq, set()) - {names[actor]})
        if place and place.zone == s["zone"] and place.z == 0:
            lines[-1]["position"] = dict(x=place.x, y=place.y)
        if attack:
            lines[-1].update(target=names.get(str(attack.target_id)), hp=attack.hp_after)
    state = BranchState(
        world_id=UUID(world), branch_id=UUID(branch), kind=BranchKind.CANONICAL, projections=raw
    )
    npc = players[FOE]
    profile = attack_profile(bodies[ids[FOE]])
    damage = profile.weapon.damage_dice * profile.weapon.damage_sides + profile.damage_bonus
    plan = plan_encounter(
        tuple(players[n] for n in CAST),
        (npc,),
        visible={
            npc.entity: frozenset(
                GridSpatialPerceptionResolver().visible_entities(state, npc.entity)
            )
        },
        parties=tuple(
            frozenset(UUID(i) for i in p["member_ids"])
            for p in raw.get("tabletop.parties", {}).values()
        ),
        damage_limits={npc.entity: damage},
        safe_site=Site(s["zone"], *SITES[INN]),
        strikes_left=int(
            not (previous and s.get("had_attack"))
            and not any(r.attack and r.sequence > s.get("start", 0) for r in records)
        ),
    )
    return Scene(
        players,
        records,
        lines,
        known,
        clock["seconds"],
        plan,
        status,
        session,
        clock["paused"],
        beats,
        witnesses,
        previous,
        {
            q["title"]: q["status"]
            for q in raw.get(QUESTS, {}).values()
            if q["giver_id"] == ids["Mira"] and q["run_id"] == run
        },
        int(bodies[ids["Mira"]].get("gold", 0)),
        Job.model_validate(raw[SHIPMENT][run]) if run in raw.get(SHIPMENT, {}) else None,
        shipment_steps,
        projecting,
        Convoy.model_validate(raw[STORE][run]) if run in raw.get(STORE, {}) else None,
        cooling | frozenset(name for name, p in players.items() if wait_seconds(state, p.entity)),
        frozenset(members) - cooling,
    )
