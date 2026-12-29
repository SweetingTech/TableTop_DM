"""Level-one TTDM character choices. Models can allocate, never supply stat totals."""

from __future__ import annotations

import uuid
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from domains.tabletop.portal import (
    ABILITIES,
    BACKGROUNDS,
    CLASSES,
    SPECIES,
    CharacterRecord,
    HostedGame,
    TabletopPortalService,
)
from domains.tabletop.rules import RULES_VERSION
from kernel.control import ControlScope
from kernel.state import stable_hash

POLICY = "ttdm-standard-array-1"
PROMPT = "ttdm-agent-creation-1"
SCORES = (15, 14, 13, 12, 10, 8)


class Reservation(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    request_id: uuid.UUID
    display_name: str = Field(min_length=1, max_length=60)
    provider: Literal["LOCAL", "HOSTED", "A2A"]
    cadence: Literal["standard", "responsive"] = "standard"

    @field_validator("cadence")
    @classmethod
    def peer_cadence(cls, value, info):
        if value == "responsive" and info.data.get("provider") != "A2A":
            raise ValueError("Only a peer reservation can request a responsive interval")
        return value

    @property
    def interval_ms(self) -> int:
        if self.provider != "A2A":
            return 5000
        return 250 if self.cadence == "responsive" else 1000


class Setup(Reservation):
    """Private immutable grant. Never serialize into an HTTP response."""

    host_id: uuid.UUID
    scope: ControlScope
    continuation_epoch: int
    seed: int
    model: str
    author_fingerprint: str = ""
    token_hash: str | None = Field(repr=False)
    policy: str = POLICY
    prompt_version: str = PROMPT
    rules_version: str = RULES_VERSION
    brief: dict[str, Any]
    rolls: dict[str, int]


class Concept(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=80)
    species: str
    class_name: str
    background: str
    backstory: str = Field(min_length=1, max_length=800)
    motive: str = Field(min_length=1, max_length=300)
    bond: str = Field(min_length=1, max_length=300)
    priorities: list[str] = Field(min_length=6, max_length=6)

    @field_validator("name", "backstory", "motive", "bond")
    @classmethod
    def plain_text(cls, value: str) -> str:
        if not value.isprintable():
            raise ValueError("use plain text")
        return value

    @field_validator("species", "class_name", "background", "priorities")
    @classmethod
    def legal(cls, value, info):
        if info.field_name == "priorities":
            if sorted(value) != sorted(ABILITIES):
                raise ValueError("rank every ability once")
        elif (
            value
            not in {"species": SPECIES, "class_name": CLASSES, "background": BACKGROUNDS}[
                info.field_name
            ]
        ):
            raise ValueError("choose a listed option")
        return value

    def card(self, setup: Setup) -> dict[str, Any]:
        return {
            "creation_method": "GENERATED",
            "seed": setup.seed,
            "world_id": setup.scope.world_id,
            "name": self.name,
            "species": self.species,
            "class_name": self.class_name,
            "background": self.background,
            "level": 1,
            "maximum_hit_points": 7 + setup.rolls["hp_die"],
            "current_hit_points": 7 + setup.rolls["hp_die"],
            "armor_class": 10 + setup.rolls["armor_die"],
            "ability_scores": dict(zip(self.priorities, SCORES, strict=True)),
            "authored_identity": {
                "backstory": self.backstory,
                "motives": [self.motive],
                "bonds": [self.bond],
            },
            "sheet": {
                "generation_seed": setup.seed,
                "creation": {
                    "provider": setup.provider,
                    "model": setup.model,
                    "prompt": setup.prompt_version,
                    "policy": setup.policy,
                    "rules": setup.rules_version,
                    "rolls": setup.rolls,
                    "brief_hash": stable_hash(setup.brief),
                    "concept_hash": stable_hash(self.model_dump()),
                },
            },
        }


class Roll(BaseModel):
    model_config = ConfigDict(extra="forbid")
    op: Literal["roll"]


class Create(BaseModel):
    model_config = ConfigDict(extra="forbid")
    op: Literal["create"]
    character: Concept


def character_schema() -> dict[str, Any]:
    """Constrain compatible generators to choices the server can actually accept."""
    schema = Concept.model_json_schema()
    fields = schema["properties"]
    fields["species"]["enum"] = list(SPECIES)
    fields["class_name"]["enum"] = list(CLASSES)
    fields["background"]["enum"] = list(BACKGROUNDS)
    fields["priorities"]["items"]["enum"] = list(ABILITIES)
    fields["priorities"]["uniqueItems"] = True
    return schema


def roll(seed: int) -> dict[str, int]:
    # Reuse the exact generator and RNG sequence used by the human character builder.
    stats = TabletopPortalService._generated(seed)
    return {"hp_die": stats["maximum_hit_points"] - 7, "armor_die": stats["armor_class"] - 10}


def brief(game: HostedGame, world_name: str) -> dict[str, Any]:
    return {
        "world": world_name,
        "game": game.name,
        "premise": game.description,
        "safety": game.safety_notes,
        "house_rules": game.house_rules,
        "rules": RULES_VERSION,
        "level": 1,
        "species": list(SPECIES),
        "class_name": list(CLASSES),
        "background": list(BACKGROUNDS),
        "priorities": list(ABILITIES),
        "scores_in_priority_order": list(SCORES),
        "policy": POLICY,
        "dice": "HP = 7 + 1d7, armor = 10 + 1d6. Fixed at reservation.",
        "fields": list(Concept.model_fields),
    }


def sheet(card: CharacterRecord) -> dict[str, Any]:
    return {
        **card.model_dump(
            mode="json",
            include={
                "name",
                "species",
                "class_name",
                "background",
                "level",
                "ability_scores",
                "maximum_hit_points",
                "armor_class",
            },
        ),
        "backstory": card.authored_identity.backstory,
        "motive": card.authored_identity.motives[0],
        "bond": card.authored_identity.bonds[0],
        "rolls": card.sheet["creation"]["rolls"],
    }
