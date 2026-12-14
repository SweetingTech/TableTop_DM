"""Bounded host decisions for an outing. A suggestion is never an executed action."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from typing import Literal
from uuid import UUID

from domains.tabletop.combat import AttackResult

Resolution = Literal["settled", "withdrew", "exchange", "passed_by"]


@dataclass(frozen=True)
class Site:
    zone: str
    x: int
    y: int
    z: int = 0

    def nearby(self, other: Site, reach: int) -> bool:
        return (
            self.zone == other.zone
            and self.z == other.z
            and max(abs(self.x - other.x), abs(self.y - other.y)) <= reach
        )


@dataclass(frozen=True)
class Traveller:
    entity: UUID
    name: str
    position: Site
    hp: int
    ready: bool = True


@dataclass(frozen=True)
class Challenge:
    challenger: UUID
    target: UUID
    companions: tuple[UUID, ...]
    may_attack: bool


def plan_encounter(
    travellers: tuple[Traveller, ...],
    challengers: tuple[Traveller, ...],
    *,
    visible: dict[UUID, frozenset[UUID]],
    parties: tuple[frozenset[UUID], ...],
    damage_limits: dict[UUID, int],
    safe_site: Site,
    strikes_left: int = 1,
) -> Challenge | None:
    """Prefer a visible group with friends nearby. Only offer low-risk contact.

    Hosts supply eligible NPCs and their own sight lines, never another player's
    observations. Recheck the plan against a fresh view before a physical action.
    """
    by_id = {p.entity: p for p in travellers if p.ready and p.hp > 0 and p.position != safe_site}
    options = []
    for npc in challengers:
        if npc.entity in by_id or not npc.ready or npc.hp <= 0 or npc.position == safe_site:
            continue
        seen = visible.get(npc.entity, frozenset())
        for hero in by_id.values():
            if hero.entity not in seen or not npc.position.nearby(hero.position, 1):
                continue
            nearby = tuple(
                sorted(
                    p.entity
                    for p in by_id.values()
                    if p.entity != hero.entity
                    and p.entity in seen
                    and hero.position.nearby(p.position, 2)
                )
            )
            if not nearby:
                continue
            friends = tuple(
                i for i in nearby if any(hero.entity in party and i in party for party in parties)
            )
            limit = damage_limits.get(npc.entity)
            safe = (
                strikes_left > 0
                and limit is not None
                and 0 < limit < hero.hp
                and npc.hp <= hero.hp
                and bool(friends)
            )
            plan = Challenge(npc.entity, hero.entity, friends, safe)
            options.append(((not safe, -len(friends), -hero.hp, npc.entity, hero.entity), plan))
    return min(options, key=lambda item: item[0])[1] if options else None


@dataclass(frozen=True)
class Record:
    """A host projection of one committed command. Keep only review-safe fields."""

    sequence: int
    actor: UUID
    command: str
    position: Site | None = None
    attack: AttackResult | None = None


@dataclass(frozen=True)
class Outing:
    branch: UUID
    run: UUID
    start: int
    members: tuple[UUID, ...]
    home: Site
    inn: str

    def __post_init__(self) -> None:
        if not self.members or len(set(self.members)) != len(self.members):
            raise ValueError("a distinct roster is required")

    def review(
        self,
        *,
        branch: UUID,
        run: UUID,
        resolved_at: int,
        resolution: Resolution,
        players: tuple[Traveller, ...],
        records: tuple[Record, ...],
    ) -> tuple[str, str]:
        """Require fresh arrivals AND current positions, never text or a prior visit."""
        if (self.branch, self.run) != (branch, run) or resolved_at <= self.start:
            raise ValueError("outdated outing")
        if resolution not in {"settled", "withdrew", "exchange", "passed_by"}:
            raise ValueError("unresolved encounter")
        if len(players) != len(self.members) or {p.entity for p in players} != set(self.members):
            raise ValueError("roster changed")
        previous = self.start
        last = {}
        counts: Counter[tuple[UUID, str]] = Counter()
        hits = []
        names = {p.entity: p.name for p in players}
        for event in records:
            if event.sequence <= previous:
                raise ValueError("duplicate or out of order")
            previous = event.sequence
            counts[event.actor, event.command] += 1
            if event.command == "tabletop.spatial.move":
                last[event.actor] = event
            if event.command == "tabletop.combat.attack" and event.attack:
                attack = event.attack
                if attack.attacker_id != event.actor:
                    raise ValueError("attack identity mismatch")
                hits.append(
                    f"#{event.sequence}  {names.get(event.actor, 'NPC')} to "
                    f"{names.get(attack.target_id, 'NPC')}  d20 {attack.attack_roll}  "
                    f"{'hit' if attack.hit else 'miss'}  {attack.damage} damage  "
                    f"HP {attack.hp_before} → {attack.hp_after}"
                )
        if resolution == "exchange" and not hits:
            raise ValueError("no recorded exchange")
        rows = []
        for player in players:
            arrival = last.get(player.entity)
            if (
                player.position != self.home
                or not arrival
                or arrival.sequence <= resolved_at
                or arrival.position != self.home
            ):
                raise ValueError("not everyone has returned")
            rows.append(
                f"{player.name}  ·  {player.hp} HP  ·  "
                f"{counts[player.entity, 'tabletop.spatial.move']} steps  ·  "
                f"{counts[player.entity, 'tabletop.dialogue.speak']} lines  ·  "
                f"arrival #{arrival.sequence}"
            )
        recap = f"All {len(players)} travellers returned to {self.inn}."
        notes = "\n".join(
            [
                f"Command range {self.start + 1}–{previous}  ·  Closing beat #{resolved_at}",
                f"Encounter outcome  {resolution.replace('_', ' ')}",
                "",
                "Travellers",
                *rows,
                "",
                "Combat",
                *(hits or ["No attacks recorded."]),
                "",
                "What worked",
                "Every arrival matches a committed move and the final map.",
                "",
                "Review together",
                "Did the encounter fit the group? Did everyone get a meaningful choice?",
                "What should we keep or change for the next session?",
            ]
        )
        return recap, notes
