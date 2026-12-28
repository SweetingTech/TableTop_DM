from __future__ import annotations

import copy
import uuid
from collections import Counter
from collections.abc import Callable, Iterable
from decimal import ROUND_HALF_UP, Decimal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from cognition.beliefs import BeliefClaim
from cognition.engine import DecisionAction
from cognition.knowledge import KnownLore, knowledge_from_validated, search_known_lore
from cognition.models import Belief, Memory, MindState, Observation
from cognition.perception import PerceptionEngine, PerceptionProfile
from cognition.story_choices import departure_name, route_action_name
from domains.tabletop.campaign.story import StoryOffer
from domains.tabletop.character_history import CharacterCardContent
from domains.tabletop.spatial.scene import PerceivedScene, actionable_party_invitations
from kernel.contracts import EventEnvelopeV2
from kernel.perception_contracts import NON_SENSORY_TAGS, PerceptionGrant, PerceptionOutcome
from kernel.state import stable_hash

EventReader = Callable[[uuid.UUID], EventEnvelopeV2 | None]
GrantReader = Callable[[uuid.UUID, uuid.UUID], PerceptionGrant | None]
ActionProvider = Callable[[PerceivedScene], tuple[DecisionAction, ...]]


class CharacterContextPending(ValueError):
    """Retry a dependent character read after physical evidence has projected."""


def require_projected_experience(
    *,
    world_id: uuid.UUID,
    branch_id: uuid.UUID,
    entity_id: uuid.UUID,
    actor_id: uuid.UUID,
    grants: Iterable[PerceptionGrant],
    event_reader: EventReader,
    observation_exists: Callable[[uuid.UUID], bool],
    recorded_observations: Iterable[Observation] = (),
    stored_confidence_precision: bool = False,
) -> None:
    profile = PerceptionProfile(observer_entity_id=entity_id, observer_actor_id=actor_id)
    recorded = tuple(recorded_observations) if stored_confidence_precision else ()
    for grant in grants:
        if (grant.world_id, grant.branch_id, grant.observer_entity_id) != (
            world_id,
            branch_id,
            entity_id,
        ):
            continue
        event = event_reader(grant.event_id)
        if event is None or (event.world_id, event.branch_id) != (world_id, branch_id):
            raise CharacterContextPending(
                "character observations are still updating; retry this request"
            )
        if not grant.modalities or NON_SENSORY_TAGS.intersection(event.domain_tags):
            continue
        expected = PerceptionEngine().observe(event, profile, grant=grant)
        if expected is not None and not observation_exists(expected.observation_id):
            # Historical PostgreSQL fields store four decimals, while immutable
            # observation IDs used six. Preserve both the IDs and frozen audiences.
            # Compatibility requires complete same-event/body/mask/time evidence.
            if any(
                row.source_event_id == event.event_id
                and row.observer_entity_id == entity_id
                and row.observed_at == event.created_at
                and stable_hash(row.perceived_payload) == stable_hash(expected.perceived_payload)
                and Decimal(str(row.confidence)).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)
                == Decimal(str(expected.confidence)).quantize(
                    Decimal("0.0001"), rounding=ROUND_HALF_UP
                )
                and observation_exists(row.observation_id)
                for row in recorded
            ):
                continue
            raise CharacterContextPending(
                "character observations are still updating; retry this request"
            )


def validated_observations(
    observations: tuple[Observation, ...],
    *,
    world_id: uuid.UUID,
    branch_id: uuid.UUID,
    entity_id: uuid.UUID,
    actor_id: uuid.UUID,
    event_reader: EventReader,
    grant_reader: GrantReader,
) -> tuple[Observation, ...]:
    """Validate recorded experience against its frozen grant, never the current audience."""
    profile = PerceptionProfile(observer_entity_id=entity_id, observer_actor_id=actor_id)
    result: dict[uuid.UUID, Observation] = {}
    for observation in observations:
        if observation.observer_entity_id != entity_id:
            continue
        event = event_reader(observation.source_event_id)
        grant = grant_reader(observation.source_event_id, entity_id)
        if (
            event is None
            or grant is None
            or not grant.modalities
            or (event.world_id, event.branch_id) != (world_id, branch_id)
            or NON_SENSORY_TAGS.intersection(event.domain_tags)
        ):
            continue
        masked = PerceptionEngine().observe(event, profile, grant=grant)
        if masked is None:
            continue
        if (
            event.event_type == "tabletop.dialogue.speak"
            and grant.outcome != PerceptionOutcome.DIRECT
            and masked.perceived_payload != {"summary": "Indistinct voices nearby."}
        ):
            # Old saves can carry verbatim words on a partial grant. Do not
            # convert those observations into active memories or reply offers.
            continue
        # A stored summary/override is not authority to add facts to physical evidence.
        # Keep any narrower recorded mask; do not reveal additional grant-allowed fields.
        payload = {
            key: copy.deepcopy(masked.perceived_payload[key])
            for key, value in observation.perceived_payload.items()
            if key in masked.perceived_payload and value == masked.perceived_payload[key]
        }
        result[observation.observation_id] = observation.model_copy(
            update={
                "perceived_payload": payload,
                "confidence": min(observation.confidence, grant.confidence),
                "observed_at": event.created_at,
            }
        )
    return tuple(
        sorted(result.values(), key=lambda item: (item.observed_at, str(item.observation_id)))
    )


def experience_summary(observation: Observation) -> str:
    payload = observation.perceived_payload
    for key in ("summary", "text"):
        if isinstance(payload.get(key), str):
            return str(payload[key])
    destination = payload.get("destination")
    if isinstance(destination, dict) and "x" in destination and "y" in destination:
        return f"Movement to ({destination['x']}, {destination['y']})."
    return "An event was perceived."


def distinguish_targets(actions: tuple[DecisionAction, ...]) -> tuple[DecisionAction, ...]:
    """Name repeated choices by a stable local ordinal without exposing body IDs."""
    counts = Counter(a.action for a in actions)
    if len(counts) == len(actions):
        return actions
    reserved = set(counts)
    named = list(actions)
    for label, count in counts.items():
        if count < 2:
            continue
        indexes = sorted(
            (i for i, a in enumerate(actions) if a.action == label),
            key=lambda i: stable_hash(actions[i].model_dump(mode="json")),
        )
        ordinal = 0
        for i in indexes:
            ordinal += 1
            while f"{label} ({ordinal})" in reserved:
                ordinal += 1
            name = f"{label} ({ordinal})"
            reserved.add(name)
            named[i] = actions[i].model_copy(update={"action": name})
    return tuple(named)


class CharacterContext(BaseModel):
    model_config = ConfigDict(frozen=True)

    context_version: str = "character-context-1.10.0"
    scene: PerceivedScene
    observations: tuple[Observation, ...]
    beliefs: tuple[Belief, ...]
    memories: tuple[Memory, ...]
    actions: tuple[DecisionAction, ...] = ()
    personal_concerns: tuple[str, ...] = Field(default=(), exclude_if=lambda v: not v)
    identity: CharacterCardContent | None = None
    known_lore: tuple[KnownLore, ...] = ()
    story_offers: tuple[StoryOffer, ...] = Field(default=(), exclude_if=lambda offers: not offers)

    @field_validator("actions")
    @classmethod
    def unique_choices(cls, actions: tuple[DecisionAction, ...]) -> tuple[DecisionAction, ...]:
        return distinguish_targets(actions)

    def story_situation(self, actions: tuple[DecisionAction, ...]) -> list[dict]:
        allowed = {action.action for action in actions}
        result = []
        for index, offer in enumerate(self.story_offers, 1):
            choices = [
                {"action": name, "text": choice.text}
                for choice_index, choice in enumerate(offer.choices, 1)
                if (name := route_action_name(index, choice_index)) in allowed
            ]
            departure = departure_name(index)
            if choices or departure in allowed:
                result.append(
                    {
                        "title": offer.title,
                        "clue": offer.clue,
                        "choices": choices,
                        **({"walk_away": departure} if departure in allowed else {}),
                    }
                )
        return result

    @property
    def evidence_hash(self) -> str:
        payload = self.model_dump(mode="json")
        payload["scene"].pop("generated_at")
        payload["scene"].pop("available_viewpoints")
        return stable_hash(payload)

    def situation(self) -> dict:
        """Model-facing fiction, excluding controller, ledger, version, and timeline metadata."""
        observer = self.scene.observer_entity_id
        subjects = {entity.entity_id for entity in self.scene.perceived_entities}
        subjects.update(
            belief.subject_id for belief in self.beliefs if belief.subject_id is not None
        )
        references = {observer: "self"}
        references.update(
            {
                subject: f"subject-{index}"
                for index, subject in enumerate(sorted(subjects - {observer}, key=str), 1)
            }
        )
        zones = {
            str(entity.position.zone_id)
            for entity in self.scene.perceived_entities
            if entity.position is not None
        }
        areas = {zone: f"area-{index}" for index, zone in enumerate(sorted(zones), 1)}
        perceived_references = {
            str(entity.entity_id): references[entity.entity_id]
            for entity in self.scene.perceived_entities
        }
        action_targets = {}
        for action in distinguish_targets(self.actions):
            key = "invitee_id" if action.command_type == "tabletop.party.invite" else "target_id"
            target = perceived_references.get(str(action.parameters.get(key)))
            if target is not None:
                action_targets[action.action] = target
        invitations = actionable_party_invitations(self.scene)
        return {
            "identity": {
                "name": self.identity.name,
                "species": self.identity.species,
                "class_name": self.identity.class_name,
                "background": self.identity.background,
                **self.identity.authored_identity.model_dump(
                    mode="json", exclude={"initial_known_facts"}
                ),
                "starting_knowledge_claims": list(
                    self.identity.authored_identity.initial_known_facts
                ),
            }
            if self.identity
            else None,
            "surroundings": [
                {
                    "reference": references[entity.entity_id],
                    **entity.model_dump(
                        mode="json",
                        exclude_none=True,
                        exclude={
                            "entity_id",
                            "apparent_type",
                            "observed_at",
                            "knowledge_state",
                            "detail_level",
                            "position_confidence",
                            "position",
                            "trade_offers",
                            "quest_offers",
                            "quests",
                        },
                    ),
                    **(
                        {
                            "position": {
                                **entity.position.model_dump(mode="json", exclude={"zone_id"}),
                                "area": areas[str(entity.position.zone_id)],
                            }
                        }
                        if entity.position is not None
                        else {}
                    ),
                    "quest_offers": [
                        {
                            "reference": f"{references[entity.entity_id]}-task-{index + 1}",
                            **quest.model_dump(mode="json", exclude={"quest_id"}),
                        }
                        for index, quest in enumerate(entity.quest_offers)
                    ],
                    "quests": [
                        {
                            "reference": f"personal-task-{index + 1}",
                            **quest.model_dump(mode="json", exclude={"quest_id"}),
                        }
                        for index, quest in enumerate(entity.quests)
                    ],
                    "trade_offers": [
                        {
                            "reference": f"{references[entity.entity_id]}-offer-{index + 1}",
                            **offer.model_dump(mode="json", exclude={"offer_id"}),
                        }
                        for index, offer in enumerate(entity.trade_offers)
                    ],
                }
                for entity in self.scene.perceived_entities
            ],
            "action_targets": action_targets,
            **(
                {"personal_concerns": list(self.personal_concerns)}
                if self.personal_concerns
                else {}
            ),
            **(
                {
                    "party_invitations": [
                        {
                            "reference": f"party invitation {index}",
                            "name": invitation.name,
                            "goal": invitation.goal,
                            "motive": invitation.motive,
                            "role": invitation.role,
                            "inviter": references.get(invitation.inviter_id),
                        }
                        for index, invitation in enumerate(invitations, 1)
                    ]
                }
                if invitations
                else {}
            ),
            **(
                {
                    "party_plans": [
                        {
                            "reference": f"party plan {index}",
                            "name": party.name,
                            "goal": party.goal,
                            "motive": party.motive,
                            "role": party.roles.get(observer, "COMPANION"),
                            "waypoint": party.waypoint.model_dump(exclude={"zone_id"})
                            if party.waypoint
                            else None,
                            "following": observer in party.following_member_ids,
                        }
                        for index, party in enumerate(self.scene.parties, 1)
                    ]
                }
                if self.scene.parties
                else {}
            ),
            "experiences": [experience_summary(item) for item in self.observations],
            "beliefs": [
                {
                    "subject_reference": references.get(belief.subject_id, belief.subject_type)
                    if belief.subject_id
                    else "self"
                    if belief.subject_type == "self"
                    else belief.subject_type,
                    **belief.model_dump(
                        mode="json",
                        include={
                            "subject_type",
                            "predicate",
                            "value",
                            "confidence",
                        },
                    ),
                }
                for belief in self.beliefs
            ],
            "memories": [memory.summary for memory in self.memories],
            "known_lore": [item.fiction() for item in search_known_lore(self.known_lore, limit=12)],
        }


def build_character_context(
    *,
    scene: PerceivedScene,
    mind: MindState,
    observations: tuple[Observation, ...],
    actor_id: uuid.UUID,
    event_reader: EventReader,
    grant_reader: GrantReader,
    action_provider: ActionProvider | None = None,
    identity: CharacterCardContent | None = None,
    event_order: dict[uuid.UUID, int] | None = None,
) -> CharacterContext:
    """Read-only context assembly; all readers/providers are trusted server dependencies."""
    entity_id = scene.observer_entity_id
    if mind.entity_id != entity_id:
        raise ValueError("mind does not belong to the scene observer")
    eligible = validated_observations(
        observations,
        world_id=scene.world_id,
        branch_id=scene.branch_id,
        entity_id=entity_id,
        actor_id=actor_id,
        event_reader=event_reader,
        grant_reader=grant_reader,
    )
    # A partial ledger index cannot order the whole set. Retain the validated
    # event timestamps and stable observation tie-break for all rows in that case.
    if event_order is not None and all(row.source_event_id in event_order for row in eligible):
        eligible = tuple(sorted(eligible, key=lambda row: event_order[row.source_event_id]))
    by_id = {item.observation_id: item for item in eligible}
    beliefs: list[Belief] = []
    for belief in mind.beliefs:
        source = by_id.get(belief.source_observation_id) if belief.source_observation_id else None
        if source is None or belief.entity_id != entity_id or belief.contradicted_by_event_id:
            continue
        try:
            claims = tuple(
                BeliefClaim.model_validate(claim)
                for claim in source.perceived_payload.get("claims", ())
            )
        except (ValidationError, TypeError):
            continue
        if any(
            (claim.subject_type, claim.subject_id, claim.predicate, stable_hash(claim.value))
            == (belief.subject_type, belief.subject_id, belief.predicate, stable_hash(belief.value))
            for claim in claims
        ):
            beliefs.append(belief.model_copy(deep=True))
    memories: list[Memory] = []
    for memory in sorted(mind.memories, key=lambda item: (item.created_at, str(item.memory_id))):
        source = by_id.get(memory.source_observation_id) if memory.source_observation_id else None
        if (
            source is not None
            and memory.entity_id == entity_id
            and memory.source_event_id == source.source_event_id
        ):
            memories.append(
                memory.model_copy(update={"summary": experience_summary(source)}, deep=True)
            )
    return CharacterContext(
        identity=identity.model_copy(deep=True) if identity is not None else None,
        scene=scene.model_copy(deep=True),
        observations=eligible[-80:],
        beliefs=tuple(sorted(beliefs, key=lambda item: str(item.belief_id))),
        memories=tuple(memories[-80:]),
        known_lore=knowledge_from_validated(eligible, identity),
        actions=tuple(action.model_copy(deep=True) for action in action_provider(scene))
        if action_provider is not None
        else (),
    )
