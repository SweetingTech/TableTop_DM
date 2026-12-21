"""Decision features derived only from validated character experience and perceived bodies."""

from __future__ import annotations

import re
import uuid
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from cognition.behavior import MovementFrame, movement_frame
from cognition.models import Observation
from domains.tabletop.rules import DEFAULT_SPELLS, SPELLS
from domains.tabletop.spatial.scene import PerceivedScene

SPEECH = {
    "GREET": "Hello. Good to see you.",
    "ASK": "What do you need?",
    "DEESCALATE": "I do not want to fight. Can we talk?",
    "ASSERT": "Stay back. I am ready to defend myself.",
}
VOLUMES = ("WHISPER", "NORMAL", "LOUD", "SHOUT")
SpeechCadence = Literal["BRIEF", "BALANCED", "ELABORATE"]
_CADENCE_LINES = {
    "BRIEF": {
        "GREET": "Hello.",
        "ASK": "What is it?",
        "DEESCALATE": "Let's talk.",
        "ASSERT": "Stay back.",
    },
    "BALANCED": {"ASK": "Tell me, what do you need?"},
    "ELABORATE": {
        "GREET": "Hello. I am glad our paths crossed. It is good to see you here today.",
        "ASK": "Tell me what you came here for. Is there something I can do to help you?",
        "DEESCALATE": "I do not want a fight. Let us put that aside and talk for a moment.",
        "ASSERT": "Stay back. If you come any closer, I will defend myself. Keep your distance.",
    },
}


def speech_intent(text: str) -> str:
    lowered = text.lower()
    if re.search(r"\b(?:peace|calm|talk|don['’]t fight|do not want|sorry)\b", lowered):
        return "DEESCALATE"
    if "?" in text:
        return "ASK"
    if re.search(r"\b(?:back|fight|attack|defend|stop)\b", lowered):
        return "ASSERT"
    return "GREET"


def speech_cadence(text: str) -> SpeechCadence:
    words = len(text.split())
    if words <= 4:
        return "BRIEF"
    if words >= 12:
        return "ELABORATE"
    return "BALANCED"


def cadence_line(text: str, cadence: SpeechCadence) -> str:
    # Only substitute interchangeable stock lines. Preserve offers, details and warnings.
    if text not in SPEECH.values():
        return text
    return _CADENCE_LINES.get(cadence, {}).get(speech_intent(text), text)


class KnownThreat(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    entity_id: uuid.UUID
    distance: int = Field(ge=0)
    wounded: bool
    attacked_companion: bool = Field(default=False, exclude_if=lambda value: not value)


class ChoiceFrame(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    spatial: MovementFrame
    threats: tuple[KnownThreat, ...]
    speech_ready: bool
    mana: int = Field(default=0, ge=0)
    guarded: bool = False
    support_targets: tuple[uuid.UUID, ...] = Field(
        default=(), max_length=2, exclude_if=lambda targets: not targets
    )

    @property
    def signature(self) -> tuple:
        spatial = self.spatial
        return (
            spatial.zone,
            spatial.injured,
            spatial.company,
            spatial.layout,
            min(2, len(self.threats)),
            self.speech_ready,
            min(3, self.mana // 2),
            self.guarded,
        )


def choice_frame(
    scene: PerceivedScene, observations: tuple[Observation, ...]
) -> ChoiceFrame | None:
    spatial = movement_frame(scene)
    body = next(
        (row for row in scene.perceived_entities if row.entity_id == scene.observer_entity_id), None
    )
    if spatial is None or body is None or body.position is None:
        return None
    attacks: dict[uuid.UUID, int] = {}
    companions = {
        member
        for party in scene.parties
        if body.entity_id in party.member_ids
        for member in party.member_ids
        if member != body.entity_id
    }
    witnessed: set[uuid.UUID] = set()
    companion_ids = {str(member) for member in companions}
    helpers: set[uuid.UUID] = set()
    own_speech = -1
    other_speech = own_speech
    # The trusted resolver supplies canonical source-event order, including clock ties.
    for index, observation in enumerate(observations):
        if observation.observer_entity_id != body.entity_id:
            continue
        payload = observation.perceived_payload
        attacker_id = payload.get("attacker_id") or (
            payload.get("caster_id") if payload.get("effect") == "DAMAGE" else None
        )
        if (
            payload.get("spell_id") == "MEND"
            and payload.get("effect") == "HEAL"
            and payload.get("caster_id")
            and str(payload.get("target_id")) == str(body.entity_id)
        ):
            try:
                helpers.add(uuid.UUID(str(payload["caster_id"])))
            except ValueError:
                pass
        target = str(payload.get("target_id"))
        if attacker_id and (target == str(body.entity_id) or target in companion_ids):
            try:
                attacker = uuid.UUID(str(attacker_id))
            except ValueError:
                continue
            if target in companion_ids:
                if attacker in companions or attacker == body.entity_id:
                    continue
                witnessed.add(attacker)
            attacks[attacker] = index
        if payload.get("speaker_entity_id") and isinstance(payload.get("text"), str):
            if str(payload["speaker_entity_id"]) == str(body.entity_id):
                own_speech = index
            elif not payload.get("directed") or payload.get("delivery"):
                other_speech = index
    threats = []
    support = []
    mend = SPELLS["MEND"]
    known_spells = body.known_spell_ids if body.known_spell_ids is not None else DEFAULT_SPELLS
    can_mend = (body.mana or 0) >= mend.mana_cost and "MEND" in known_spells
    for row in scene.perceived_entities:
        if (
            row.entity_id == body.entity_id
            or row.position is None
            or row.knowledge_state != "VISIBLE"
            or row.position.zone_id != body.position.zone_id
            or row.position.z != body.position.z
        ):
            continue
        distance = max(abs(row.position.x - body.position.x), abs(row.position.y - body.position.y))
        if row.entity_id in attacks:
            if row.status not in {"DEAD", "DEFEATED", "UNCONSCIOUS", "INCAPACITATED"} and (
                row.health is None or row.health > 0
            ):
                threats.append(
                    KnownThreat(
                        entity_id=row.entity_id,
                        attacked_companion=row.entity_id in witnessed,
                        distance=distance,
                        wounded=bool(
                            row.health is not None
                            and row.max_health
                            and row.health < row.max_health / 2
                        ),
                    )
                )
        elif (
            can_mend
            and row.entity_id in helpers
            and distance <= mend.reach
            and row.status != "DEAD"
            and row.health is not None
            and row.max_health is not None
            and 0 <= row.health < row.max_health
        ):
            support.append((distance, row.entity_id))
    threats.sort(key=lambda row: (row.distance, str(row.entity_id)))
    support.sort()
    latest_attack = max((attacks[row.entity_id] for row in threats), default=own_speech)
    return ChoiceFrame(
        spatial=spatial,
        threats=tuple(threats[:8]),
        speech_ready=bool(spatial.company and max(other_speech, latest_attack) > own_speech),
        mana=body.mana or 0,
        guarded=bool(body.guarded),
        support_targets=tuple(target for _, target in support[:2]),
    )
