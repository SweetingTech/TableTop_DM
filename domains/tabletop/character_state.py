"""Allowlisted read projection; authored cards never own a bound body's resources."""

from __future__ import annotations

import uuid
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from domains.tabletop.portal import CharacterRecord
from domains.tabletop.recovery import VITALS
from domains.tabletop.rules import (
    SPELLS,
    AbilityScores,
    BodyTraining,
    SpellRule,
    attack_profile,
    body_training,
    conditions,
    dead,
    incapacitated,
    known_spells,
)
from kernel.contracts import BranchKind
from kernel.state import BranchState


class CharacterBodyUnavailable(ValueError):
    """A bound card must not fall back to stale authored resource values."""


class DeathSaveView(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    status: Literal["DYING", "STABLE"]
    successes: int = Field(ge=0, le=3)
    failures: int = Field(ge=0, le=3)


class LiveBodyState(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    world_id: uuid.UUID
    branch_id: uuid.UUID
    entity_id: uuid.UUID
    projection_version: int = Field(ge=0)
    status: Literal["ALIVE", "ASLEEP", "INCAPACITATED", "DEFEATED", "DEAD"]
    hp: int = Field(ge=0)
    max_hp: int = Field(ge=0)
    armor: int
    speed: int = Field(ge=0)
    mana: int = Field(ge=0)
    max_mana: int | None = Field(default=None, ge=0)
    gold: int
    death_saves: DeathSaveView | None = None
    inventory: dict[str, int]
    equipped_weapon: str
    known_spells: tuple[str, ...]
    spell_rules: tuple[SpellRule, ...]
    conditions: tuple[str, ...]
    ability_scores: dict[str, int] | None = None
    ability_modifiers: dict[str, int] | None = None
    initiative_bonus: int | None = None
    training: BodyTraining | None = None
    attack_ability: Literal["strength", "dexterity"] | None = None
    attack_reach: int | None = None
    attack_disadvantage: bool | None = None
    proficiency_bonus: int | None = None
    attack_bonus: int | None = None
    damage_bonus: int | None = None


class CharacterStateView(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    character_id: uuid.UUID
    card_version: str
    source: Literal["AUTHORED", "KERNEL"]
    body: LiveBodyState | None = None

    @model_validator(mode="after")
    def consistent_source(self) -> CharacterStateView:
        if (self.source == "KERNEL") != (self.body is not None):
            raise ValueError("character state source and body disagree")
        return self


def project_character_state(
    character: CharacterRecord, state: BranchState | None
) -> CharacterStateView:
    """API composition authorizes owner, world and body before this pure read."""
    if character.entity_id is None:
        return CharacterStateView(
            character_id=character.character_id,
            card_version=character.card_version,
            source="AUTHORED",
        )
    if (
        state is None
        or state.world_id != character.world_id
        or state.kind is not BranchKind.CANONICAL
    ):
        raise CharacterBodyUnavailable("the bound canonical body is unavailable")
    body = state.projections.get("tabletop.entities", {}).get(str(character.entity_id))
    if body is None:
        raise CharacterBodyUnavailable("the bound canonical body is unavailable")
    hp = body.get("hp", 0)
    status = (
        "DEAD"
        if dead(body)
        else "DEFEATED"
        if body.get("defeated") or hp <= 0
        else "INCAPACITATED"
        if incapacitated(body)
        else "ASLEEP"
        if body.get("asleep")
        else "ALIVE"
    )
    try:
        profile = attack_profile(body)
    except ValueError:
        profile = None
    scores = modifiers = training = None
    if "ability_scores" in body:
        scores = AbilityScores.model_validate(body["ability_scores"]).model_dump()
        modifiers = {ability: (score - 10) // 2 for ability, score in scores.items()}
        try:
            training = body_training(body)
        except ValueError:
            # Incomplete legacy training must not prevent reading the rest of the body.
            training = None
    spells = known_spells(body)
    vitals = state.projections.get(VITALS, {}).get(str(character.entity_id), {})
    saves = None
    if status == "DEFEATED" and hp == 0 and vitals.get("status") in {"DYING", "STABLE"}:
        saves = DeathSaveView(
            status=vitals["status"],
            successes=vitals.get("successes", 0),
            failures=vitals.get("failures", 0),
        )
    return CharacterStateView(
        character_id=character.character_id,
        card_version=character.card_version,
        source="KERNEL",
        body=LiveBodyState(
            world_id=state.world_id,
            branch_id=state.branch_id,
            entity_id=character.entity_id,
            projection_version=state.version,
            status=status,
            hp=hp,
            max_hp=body.get("max_hp", hp),
            armor=body.get("armor", 10),
            speed=body.get("speed", 0),
            mana=body.get("mana", 0),
            max_mana=body.get("max_mana"),
            gold=body.get("gold", 0),
            death_saves=saves,
            inventory=dict(sorted(body.get("inventory", {}).items())),
            equipped_weapon=str(body.get("equipped_weapon", "UNARMED")),
            known_spells=spells,
            spell_rules=tuple(SPELLS[spell] for spell in spells),
            conditions=tuple(sorted(conditions(body))),
            ability_scores=scores,
            ability_modifiers=modifiers,
            initiative_bonus=modifiers["dexterity"] if modifiers else None,
            training=training,
            attack_ability=profile.ability if profile else None,
            attack_reach=profile.reach if profile else None,
            attack_disadvantage=profile.disadvantage if profile else None,
            proficiency_bonus=profile.proficiency_bonus if profile else None,
            attack_bonus=profile.attack_bonus if profile else None,
            damage_bonus=profile.damage_bonus if profile else None,
        ),
    )
