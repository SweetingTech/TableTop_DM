from __future__ import annotations

import uuid

import pytest

from cognition.engine import SubjectiveStatePipeline
from cognition.perception import PerceptionProfile
from domains.tabletop import register_tabletop
from domains.tabletop.spatial.perception import GridSpatialPerceptionResolver
from identity.repository import kernel_authority
from kernel.command_bus import CommandBus
from kernel.contracts import Actor, ActorKind, BranchKind, CommandProposal
from kernel.errors import AuthorizationDenied
from kernel.perception_contracts import EventEmission, SensoryModality
from kernel.state import BranchState, InMemoryStateStore

pytestmark = pytest.mark.unit


def _world():
    world_id, branch_id, run_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    speaker, listener, back_room = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    source_actor, listener_actor, system_actor = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    portal_id = uuid.uuid4()
    state = BranchState(
        world_id=world_id,
        branch_id=branch_id,
        kind=BranchKind.CANONICAL,
        projections={
            "tabletop.entities": {
                str(speaker): {"name": "NPC 1", "x": 1, "y": 1, "zone_id": "common"},
                str(listener): {"name": "Player 1", "x": 2, "y": 1, "zone_id": "common"},
                str(back_room): {"name": "Player 2", "x": 1, "y": 1, "zone_id": "back"},
            },
            "tabletop.spatial.zones": {
                "common": {"name": "Tavern common room"},
                "back": {"name": "Back room"},
            },
            "tabletop.spatial.portals": {
                str(portal_id): {
                    "from_zone_id": "common",
                    "to_zone_id": "back",
                    "kind": "DOOR",
                    "state": "CLOSED",
                    "sight_transmission": 0,
                    "sound_transmission": 1,
                    "movement_allowed": False,
                }
            },
            "tabletop.sensory_profiles": {
                str(speaker): {"controller_actor_id": str(source_actor)},
                str(listener): {"controller_actor_id": str(listener_actor)},
                str(back_room): {"controller_actor_id": str(system_actor)},
            },
        },
    )
    store = InMemoryStateStore()
    store.add(state)
    bus = register_tabletop(CommandBus(store))
    actor = Actor(
        actor_id=source_actor,
        kind=ActorKind.AGENT,
        display_name="NPC controller",
        capabilities=frozenset({"action.propose", "action.commit", "entity.act"}),
        controlled_entity_ids=frozenset({speaker}),
    )
    return {
        "world": world_id,
        "branch": branch_id,
        "run": run_id,
        "speaker": speaker,
        "listener": listener,
        "back_room": back_room,
        "source_actor": source_actor,
        "listener_actor": listener_actor,
        "system_actor": system_actor,
        "portal": portal_id,
        "state": state,
        "bus": bus,
        "actor": actor,
    }


def _speak(fixture, key: str, volume: str = "NORMAL"):
    return fixture["bus"].execute(
        CommandProposal(
            command_type="tabletop.dialogue.speak",
            world_id=fixture["world"],
            branch_id=fixture["branch"],
            run_id=fixture["run"],
            actor_id=fixture["source_actor"],
            embodied_entity_id=fixture["speaker"],
            parameters={
                "text": "The king is dead.",
                "volume": volume,
                "language": "common",
                "claims": [
                    {
                        "subject_type": "person",
                        "predicate": "king_status",
                        "value": "DEAD",
                    }
                ],
            },
            idempotency_key=key,
        ),
        fixture["actor"],
    )


def test_closed_room_freezes_entity_level_witnesses_and_keeps_raw_acl_narrow():
    fixture = _world()
    receipt = _speak(fixture, "closed-normal")

    grants = {grant.observer_entity_id: grant for grant in receipt.perceptions}
    assert set(grants) == {fixture["speaker"], fixture["listener"]}
    assert fixture["back_room"] not in grants
    assert receipt.event.visible_to == (fixture["source_actor"],)
    assert set(receipt.event.observed_by) == {
        fixture["source_actor"],
        fixture["listener_actor"],
    }

    # Entering the room later cannot alter the frozen event-time audience.
    fixture["state"].projections["tabletop.entities"][str(fixture["back_room"])]["zone_id"] = (
        "common"
    )
    assert fixture["back_room"] not in {item.observer_entity_id for item in receipt.perceptions}


@pytest.mark.parametrize("modality,key", [("SIGHT", "sight_acuity"), ("SOUND", "hearing_acuity")])
@pytest.mark.parametrize("acuity", [0, -1, float("nan"), float("inf"), "invalid", None, 1e-12])
def test_event_grants_require_positive_finite_adjusted_sensation(modality, key, acuity):
    fixture = _world()
    fixture["state"].projections["tabletop.sensory_profiles"][str(fixture["listener"])][key] = (
        acuity
    )
    resolution = GridSpatialPerceptionResolver().resolve(
        event_id=uuid.uuid4(),
        proposal=CommandProposal(
            command_type="tabletop.dialogue.speak",
            world_id=fixture["world"],
            branch_id=fixture["branch"],
            run_id=fixture["run"],
            actor_id=fixture["source_actor"],
            embodied_entity_id=fixture["speaker"],
            parameters={"text": "A sensory event"},
            idempotency_key="limited-senses",
        ),
        emission=EventEmission(
            anchor={"entity_id": fixture["speaker"]},
            modalities=(SensoryModality(modality),),
        ),
        before=fixture["state"],
        after=fixture["state"],
    )
    assert fixture["listener"] not in {grant.observer_entity_id for grant in resolution.perceptions}
    assert all(grant.confidence > 0 for grant in resolution.perceptions)


@pytest.mark.parametrize(
    "zero_key,remaining", [("sight_acuity", "SOUND"), ("hearing_acuity", "SIGHT")]
)
def test_mixed_emission_grants_only_the_perceived_modality(zero_key, remaining):
    fixture = _world()
    fixture["state"].projections["tabletop.sensory_profiles"][str(fixture["listener"])][
        zero_key
    ] = 0
    resolution = GridSpatialPerceptionResolver().resolve(
        event_id=uuid.uuid4(),
        proposal=CommandProposal(
            command_type="tabletop.dialogue.speak",
            world_id=fixture["world"],
            branch_id=fixture["branch"],
            run_id=fixture["run"],
            actor_id=fixture["source_actor"],
            embodied_entity_id=fixture["speaker"],
            parameters={"text": "A mixed event"},
            idempotency_key="mixed-senses",
        ),
        emission=EventEmission(
            anchor={"entity_id": fixture["speaker"]},
            modalities=(SensoryModality.SIGHT, SensoryModality.SOUND),
        ),
        before=fixture["state"],
        after=fixture["state"],
    )
    grant = next(g for g in resolution.perceptions if g.observer_entity_id == fixture["listener"])
    assert grant.modalities == (SensoryModality(remaining),)
    assert grant.confidence > 0


@pytest.mark.parametrize("reverse", [False, True])
def test_hearing_uses_strongest_portal_path_independent_of_order(reverse):
    fixture = _world()
    paths = [("common", "back", 0.1), ("common", "hall", 0.9), ("hall", "back", 0.9)]
    fixture["state"].projections["tabletop.spatial.portals"] = {
        str(uuid.UUID(int=index + 1)): {
            "from_zone_id": left,
            "to_zone_id": right,
            "kind": "OPENING",
            "state": "OPEN",
            "sound_transmission": strength,
        }
        for index, (left, right, strength) in enumerate(reversed(paths) if reverse else paths)
    }
    receipt = _speak(fixture, "strongest-portal")
    grant = next(g for g in receipt.perceptions if g.observer_entity_id == fixture["back_room"])
    assert grant.confidence == round(1 - 4 / (8 * 0.81), 6)
    assert grant.resolver_version == "grid-spatial-perception-1.7.0"


def test_open_door_or_shout_changes_hearing_deterministically():
    opened = _world()
    opened["state"].projections["tabletop.spatial.portals"][str(opened["portal"])]["state"] = "OPEN"
    first = _speak(opened, "open-normal")
    assert opened["back_room"] in {grant.observer_entity_id for grant in first.perceptions}

    closed = _world()
    shout = _speak(closed, "closed-shout", "SHOUT")
    assert closed["back_room"] in {grant.observer_entity_id for grant in shout.perceptions}

    repeated_shout = _speak(closed, "closed-shout", "SHOUT")
    assert repeated_shout.perceptions == shout.perceptions


def test_one_controller_with_multiple_bodies_does_not_share_physical_knowledge():
    fixture = _world()
    second_system_body = uuid.uuid4()
    fixture["state"].projections["tabletop.entities"][str(second_system_body)] = {
        "name": "Goblin B",
        "x": 8,
        "y": 8,
        "zone_id": "back",
    }
    fixture["state"].projections["tabletop.sensory_profiles"][str(second_system_body)] = {
        "controller_actor_id": str(fixture["system_actor"])
    }
    receipt = _speak(fixture, "multi-body")
    observed_entities = {grant.observer_entity_id for grant in receipt.perceptions}
    assert fixture["back_room"] not in observed_entities
    assert second_system_body not in observed_entities


@pytest.mark.parametrize("acuity,expected", [(1.0, "DIRECT"), (0.5, "PARTIAL")])
def test_adjacent_whisper_respects_hearing_acuity(acuity, expected):
    fixture = _world()
    profile = fixture["state"].projections["tabletop.sensory_profiles"][str(fixture["listener"])]
    profile["hearing_acuity"] = acuity
    receipt = _speak(fixture, "whisper", volume="WHISPER")
    grant = next(p for p in receipt.perceptions if p.observer_entity_id == fixture["listener"])
    assert grant.outcome == expected
    assert ("text" in grant.allowed_payload_fields) == (expected == "DIRECT")


def test_partial_voice_stays_indistinct_after_approach_and_legacy_read():
    from cognition.context import validated_observations
    from cognition.perception import PerceptionEngine

    fixture = _world()
    listener = fixture["listener"]
    row = fixture["state"].projections["tabletop.entities"][str(listener)]
    row["x"] = 4
    receipt = _speak(fixture, "partial")
    grant = next(p for p in receipt.perceptions if p.observer_entity_id == listener)
    assert grant.outcome == "PARTIAL"
    row["x"] = 2
    profile = PerceptionProfile(
        observer_entity_id=listener, observer_actor_id=fixture["listener_actor"]
    )
    observed = PerceptionEngine().observe(receipt.event, profile, grant=grant)
    assert observed.perceived_payload == {"summary": "Indistinct voices nearby."}
    legacy = grant.model_copy(update={"allowed_payload_fields": None, "payload_overrides": {}})
    old = PerceptionEngine().observe(receipt.event, profile, grant=legacy)
    assert old.perceived_payload["text"]
    assert not validated_observations(
        (old,),
        world_id=fixture["world"],
        branch_id=fixture["branch"],
        entity_id=listener,
        actor_id=fixture["listener_actor"],
        event_reader=lambda _: receipt.event,
        grant_reader=lambda *_: legacy,
    )


def test_testimony_evidence_names_the_speaker_without_claiming_direct_witness():
    fixture = _world()
    receipt = _speak(fixture, "testimony")
    grant = next(
        item for item in receipt.perceptions if item.observer_entity_id == fixture["listener"]
    )
    update = SubjectiveStatePipeline().process(
        receipt.event,
        PerceptionProfile(
            observer_entity_id=fixture["listener"],
            observer_actor_id=fixture["listener_actor"],
        ),
        grant=grant,
    )
    assert update.evidence
    assert update.evidence[0].evidence_type == "TESTIMONY"
    assert update.evidence[0].immediate_source_entity_id == fixture["speaker"]
    assert update.evidence[0].direct_witness is False
    assert update.evidence[0].claimed_origin_event_id is None


def test_current_scene_sight_does_not_reveal_entities_behind_a_zone_boundary():
    fixture = _world()
    visible = GridSpatialPerceptionResolver().visible_entities(
        fixture["state"], fixture["listener"]
    )
    assert fixture["speaker"] in visible
    assert fixture["back_room"] not in visible


@pytest.mark.parametrize(
    "profile", [{"blinded": True}, {"sight_acuity": 0}, {"sight_acuity": float("nan")}]
)
def test_current_scene_sight_respects_observer_visual_limits(profile):
    fixture = _world()
    fixture["state"].projections["tabletop.sensory_profiles"][str(fixture["listener"])].update(
        profile
    )
    visible = GridSpatialPerceptionResolver().visible_entities(
        fixture["state"], fixture["listener"]
    )
    assert visible == {fixture["listener"]: 1.0}


def test_current_scene_sight_acuity_reduces_detail_confidence():
    fixture = _world()
    resolver = GridSpatialPerceptionResolver()
    before = resolver.visible_entities(fixture["state"], fixture["listener"])
    fixture["state"].projections["tabletop.sensory_profiles"][str(fixture["listener"])][
        "sight_acuity"
    ] = 0.25
    after = resolver.visible_entities(fixture["state"], fixture["listener"])
    assert after[fixture["speaker"]] == round(before[fixture["speaker"]] * 0.25, 6)
    assert after[fixture["listener"]] == 1.0


def test_player_role_can_act_only_through_an_explicitly_assigned_body():
    roles, capabilities = kernel_authority(is_admin=False, world_roles=frozenset({"PLAYER"}))
    assert roles == frozenset({"PLAYER"})
    assert "entity.act" in capabilities
    assert "entity.control" not in capabilities

    fixture = _world()
    other = fixture["actor"].model_copy(
        update={"controlled_entity_ids": frozenset({fixture["listener"]})}
    )
    with pytest.raises(AuthorizationDenied, match="does not control"):
        fixture["bus"].execute(
            CommandProposal(
                command_type="tabletop.spatial.move",
                world_id=fixture["world"],
                branch_id=fixture["branch"],
                run_id=fixture["run"],
                actor_id=fixture["source_actor"],
                embodied_entity_id=fixture["speaker"],
                parameters={"dx": 1, "dy": 0},
                idempotency_key="foreign-body",
            ),
            other,
        )


def test_sleeping_observer_receives_no_ambient_sight_or_sound_and_old_audience_stays_frozen():
    fixture = _world()
    state = fixture["state"]
    state.projections["tabletop.entities"][str(fixture["listener"])]["asleep"] = True
    resolver = GridSpatialPerceptionResolver()
    assert resolver.visible_entities(state, fixture["listener"]) == {fixture["listener"]: 1.0}
    quiet = _speak(fixture, "sleeping-listener")
    assert fixture["listener"] not in {grant.observer_entity_id for grant in quiet.perceptions}
    state.projections["tabletop.entities"][str(fixture["listener"])]["asleep"] = False
    awake = _speak(fixture, "awake-listener")
    assert fixture["listener"] in {grant.observer_entity_id for grant in awake.perceptions}
    assert fixture["listener"] not in {grant.observer_entity_id for grant in quiet.perceptions}


def test_waking_human_movement_preserves_own_event_time_perception():
    fixture = _world()
    fixture["state"].projections["tabletop.entities"][str(fixture["speaker"])]["asleep"] = True
    receipt = fixture["bus"].execute(
        CommandProposal(
            command_type="tabletop.spatial.move",
            world_id=fixture["world"],
            branch_id=fixture["branch"],
            run_id=fixture["run"],
            actor_id=fixture["source_actor"],
            embodied_entity_id=fixture["speaker"],
            parameters={"dx": 0, "dy": 1},
            idempotency_key="wake-by-moving",
        ),
        fixture["actor"],
    )
    assert fixture["speaker"] in {grant.observer_entity_id for grant in receipt.perceptions}
    assert not fixture["state"].projections["tabletop.entities"][str(fixture["speaker"])]["asleep"]


def test_only_clear_work_sight_freezes_the_performers_visible_name():
    fixture = _world()
    state, worker, listener = fixture["state"], fixture["speaker"], fixture["listener"]
    profiles = state.projections["tabletop.sensory_profiles"]
    emission = EventEmission(
        anchor={"entity_id": worker, "phase": "AFTER"},
        modalities=(SensoryModality.SIGHT,),
        max_range=2,
        allowed_payload_fields=("summary",),
    )

    def grants(step="brace", command_type="tabletop.shipment.act"):
        resolution = GridSpatialPerceptionResolver().resolve(
            event_id=uuid.uuid4(),
            proposal=CommandProposal(
                command_type=command_type,
                world_id=fixture["world"],
                branch_id=fixture["branch"],
                run_id=fixture["run"],
                actor_id=fixture["source_actor"],
                embodied_entity_id=worker,
                parameters={"step": step},
                idempotency_key="work",
            ),
            emission=emission,
            before=state,
            after=state,
        )
        return {g.observer_entity_id: g.payload_overrides for g in resolution.perceptions}

    # One tile away receives a partial summary without the name.
    assert grants()[listener] == {}
    assert grants("scout", "tabletop.convoy.act")[listener] == {}
    state.projections["tabletop.entities"][str(listener)]["x"] = 1
    direct = grants()
    assert direct[listener] == {"shipment_worker": "NPC 1"}
    assert fixture["back_room"] not in direct
    assert grants("ask")[listener] == {}
    escort = grants("guard", "tabletop.convoy.act")
    assert escort[listener] == {"escort_worker": "NPC 1"}
    assert grants("yield", "tabletop.convoy.act")[listener] == {}
    state.projections["tabletop.entities"][str(worker)]["name"] = "Later name"
    profiles[str(listener)]["blinded"] = True
    assert listener not in grants()
    assert listener not in grants("guard", "tabletop.convoy.act")
    assert escort[listener] == {"escort_worker": "NPC 1"}
    assert direct[listener] == {"shipment_worker": "NPC 1"}
