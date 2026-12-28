"""Basic in-world attempts, without consulting hidden truth to rank or filter choices."""

from __future__ import annotations

from cognition.activities import ActivityWindow
from cognition.choice_state import SPEECH, VOLUMES, ChoiceFrame, choice_frame
from cognition.engine import DecisionAction
from cognition.goal_motivation import LEVEL, MOTIVE_TRAITS
from cognition.journeys import routes
from cognition.models import Observation
from cognition.story_choices import departure_distance, departure_name, route_action_name
from domains.tabletop.campaign.story import CHOOSE, ChooseRoute, StoryOffer
from domains.tabletop.combat import AttackRequest
from domains.tabletop.combat import command_definition as attack_definition
from domains.tabletop.dialogue import SpeechRequest
from domains.tabletop.economy import contact
from domains.tabletop.magic.tactical import InvokeRequest
from domains.tabletop.parties import CreateParty, InviteMember, PartyWaypoint, RespondToInvitation
from domains.tabletop.party_coordination import FollowPlan, PlanParty
from domains.tabletop.quests.contracts import QUESTS, QuestReference
from domains.tabletop.rules import DEFAULT_SPELLS
from domains.tabletop.spatial import MoveRequest, command_definition
from domains.tabletop.spatial.scene import (
    PerceivedScene,
    SceneCoordinate,
    actionable_party_invitations,
)
from kernel.contracts import Actor, BranchKind
from kernel.state import BranchState
from persona.models import CompiledPersona

ACTION_CATALOG_VERSION = "tabletop-character-actions-1.10.0"
_DIRECTIONS = (("north", 0, -1), ("east", 1, 0), ("south", 0, 1), ("west", -1, 0))


def _motive_weight(persona: CompiledPersona, motive: str) -> float:
    # A strong motive can compete with an established movement preference.
    return (
        sum(LEVEL.get(str(persona.deep_traits.get(trait)), 0) for trait in MOTIVE_TRAITS[motive])
        / 32
    )


def _invitation_actions(
    scene: PerceivedScene, persona: CompiledPersona, frame: ChoiceFrame
) -> tuple[DecisionAction, ...]:
    threats = {threat.entity_id for threat in frame.threats}
    actions: list[DecisionAction] = []
    for index, invitation in enumerate(actionable_party_invitations(scene), 1):
        temperament = _motive_weight(persona, invitation.motive)
        hostilities = -1.5 if invitation.inviter_id in threats else 0.0
        for accept, response, direction in ((True, "Accept", 1), (False, "Decline", -1)):
            actions.append(
                DecisionAction(
                    action=f"{response} party invitation {index}",
                    command_type="tabletop.party.respond",
                    parameters=RespondToInvitation(
                        invitation_id=invitation.invitation_id, accept=accept
                    ).model_dump(mode="json"),
                    utility_factors={
                        "offered_motive": direction * temperament,
                        "witnessed_hostility": direction * hostilities,
                    },
                )
            )
    return tuple(actions)


def _party_travel_options(
    scene: PerceivedScene, origin: SceneCoordinate, persona: CompiledPersona
) -> tuple[dict[str, float], tuple[DecisionAction, ...]]:
    move_weights: dict[str, float] = {}
    choices: list[DecisionAction] = []
    for index, party in enumerate(scene.parties, 1):
        waypoint = party.waypoint
        if (
            waypoint is None
            or party.plan_event_id is None
            or (waypoint.zone_id, waypoint.z) != (str(origin.zone_id), origin.z)
            or (waypoint.x, waypoint.y) == (origin.x, origin.y)
        ):
            continue
        if scene.observer_entity_id not in party.following_member_ids:
            choices.append(
                DecisionAction(
                    action=f"Agree to follow party plan {index}",
                    command_type="tabletop.party.follow",
                    parameters=FollowPlan(
                        party_id=party.party_id,
                        plan_event_id=party.plan_event_id,
                        follow=True,
                    ).model_dump(mode="json"),
                    utility_factors={"agreed_goal": _motive_weight(persona, party.motive)},
                )
            )
            continue
        distance = abs(waypoint.x - origin.x) + abs(waypoint.y - origin.y)
        move_weights.update(
            {
                name: 1.5
                for name, dx, dy in _DIRECTIONS
                if abs(waypoint.x - origin.x - dx) + abs(waypoint.y - origin.y - dy) < distance
            }
        )
        break
    return move_weights, tuple(choices)


def _speech_actions() -> tuple[DecisionAction, ...]:
    return tuple(
        DecisionAction(
            action=f"Say {intent.lower()} in a {volume.lower()} voice",
            command_type="tabletop.dialogue.speak",
            parameters=SpeechRequest(text=text, volume=volume).model_dump(mode="json"),
        )
        for intent, text in SPEECH.items()
        for volume in VOLUMES
    )


def _quest_actions(scene: PerceivedScene, state: BranchState) -> tuple[DecisionAction, ...]:
    """Only an observed offer or an owned, ready task with a visible contact."""
    result = []
    seen = set()
    for row in scene.perceived_entities:
        if row.knowledge_state != "VISIBLE" or row.entity_id == scene.observer_entity_id:
            continue
        for offer in row.quest_offers:
            if offer.quest_id in seen:
                continue
            seen.add(offer.quest_id)
            result.append(
                DecisionAction(
                    action=f"Accept quest {len(seen)} · {offer.title}",
                    command_type="tabletop.quest.accept",
                    parameters=QuestReference(quest_id=offer.quest_id).model_dump(mode="json"),
                )
            )
    own = next(
        (r for r in scene.perceived_entities if r.entity_id == scene.observer_entity_id), None
    )
    if own:
        for index, task in enumerate(own.quests, 1):
            if task.status != "READY":
                continue
            raw = state.projections.get(QUESTS, {}).get(str(task.quest_id))
            if not raw or raw.get("owner_id") != str(own.entity_id):
                continue
            for giver in scene.perceived_entities:
                if giver.knowledge_state != "VISIBLE" or str(giver.entity_id) not in (
                    raw["giver_id"],
                    *raw.get("alternate_giver_ids", ()),
                ):
                    continue
                try:
                    contact(state, own.entity_id, giver.entity_id)
                except ValueError:
                    continue
                result.append(
                    DecisionAction(
                        action=f"Claim quest {index} · {task.title}",
                        command_type="tabletop.quest.claim",
                        parameters=QuestReference(quest_id=task.quest_id).model_dump(mode="json"),
                    )
                )
                break
    return tuple(result)


def _party_choices(
    scene: PerceivedScene, actions: tuple[DecisionAction, ...]
) -> tuple[DecisionAction, ...]:
    """Plans use visible landmarks. Only a member's own decision changes their consent."""
    extra: list[DecisionAction] = []
    member = scene.observer_entity_id
    for number, party in enumerate(scene.parties, 1):
        if member not in party.member_ids:
            continue
        if party.plan_event_id and party.waypoint and member in party.following_member_ids:
            extra.append(
                DecisionAction(
                    action=f"Stop following party plan {number}",
                    command_type="tabletop.party.follow",
                    parameters=FollowPlan(
                        party_id=party.party_id, plan_event_id=party.plan_event_id, follow=False
                    ).model_dump(mode="json"),
                )
            )
        if party.leader_id != member:
            continue
        for key, route in routes(scene, actions, None).items():
            if not route.steps:
                continue
            goal = route.journey
            point = PartyWaypoint.model_validate(goal.target.model_dump())
            if point == party.waypoint or len(goal.name) > 120:
                continue
            extra.append(
                DecisionAction(
                    action=f"Set party plan {number} to {goal.name} ({key})",
                    command_type="tabletop.party.plan",
                    parameters=PlanParty(
                        party_id=party.party_id, goal=f"Regroup at {goal.name}.", waypoint=point
                    ).model_dump(mode="json"),
                )
            )
    return tuple(extra)


def peer_actions(
    scene: PerceivedScene, actions: tuple[DecisionAction, ...], *, state: BranchState | None = None
) -> tuple[DecisionAction, ...]:
    """Let a delegated player initiate speech without changing stand-in reply cadence.

    Only extend a nonempty, already authorized menu. Never use unseen bodies to
    decide whether to offer an action. The emission determines who actually hears it.
    """
    if not actions:
        return actions
    busy = any(
        row.entity_id == scene.observer_entity_id and row.action_wait_seconds
        for row in scene.perceived_entities
    )
    if state is not None and not busy:
        actions += _quest_actions(scene, state)
    origin = next(
        (
            row.position
            for row in scene.perceived_entities
            if row.entity_id == scene.observer_entity_id
        ),
        None,
    )
    company = [
        row
        for row in scene.perceived_entities
        if origin
        and row.entity_id != scene.observer_entity_id
        and row.knowledge_state == "VISIBLE"
        and row.apparent_type != "LANDMARK"
        and row.position is not None
        and row.position.zone_id == origin.zone_id
        and (row.health is None or row.health > 0)
        and row.status not in {"DEAD", "DEFEATED", "UNCONSCIOUS", "INCAPACITATED"}
    ]
    if busy:
        return tuple(a for a in actions if company and a.command_type == "tabletop.dialogue.speak")
    if origin and scene.parties:
        actions += _party_choices(scene, actions)
    if origin and company:
        nearby = sorted(
            (
                row.entity_id
                for row in company
                if row.position
                and row.position.z == origin.z
                and max(abs(row.position.x - origin.x), abs(row.position.y - origin.y)) <= 1
            ),
            key=str,
        )
        if nearby and not scene.parties and not actionable_party_invitations(scene):
            actions += (
                DecisionAction(
                    action="Form a travelling party",
                    command_type="tabletop.party.create",
                    parameters=CreateParty(
                        name="Fellow travellers", goal="Keep each other safe on the road."
                    ).model_dump(mode="json"),
                ),
            )
        for number, party in enumerate(scene.parties, 1):
            if scene.observer_entity_id not in party.member_ids:
                continue
            for index, other in enumerate(nearby, 1):
                if other not in party.member_ids:
                    actions += (
                        DecisionAction(
                            action=f"Invite nearby traveller {index} to party {number}",
                            command_type="tabletop.party.invite",
                            parameters=InviteMember(
                                party_id=party.party_id, invitee_id=other
                            ).model_dump(mode="json"),
                        ),
                    )
        if any(a.command_type == "tabletop.dialogue.speak" for a in actions):
            return actions
        return actions + _speech_actions()
    return tuple(a for a in actions if a.command_type != "tabletop.dialogue.speak")


def character_action_candidates(
    scene: PerceivedScene,
    *,
    actor: Actor,
    branch_kind: BranchKind,
    observations: tuple[Observation, ...] = (),
    persona: CompiledPersona | None = None,
    story_offers: tuple[StoryOffer, ...] = (),
    allow_initiation: bool = False,
) -> tuple[DecisionAction, ...]:
    """Caller supplies world-scoped authority, after authorizing this exact scene.

    These are permitted attempts, not promises of success. Hidden obstacles/resources must
    never become an oracle through a missing choice. The kernel revalidates every proposal.
    No account role, protagonist status, class, or species decides who can move.
    """
    definition = command_definition()
    needed = definition.required_capabilities | {
        "action.commit" if branch_kind is BranchKind.CANONICAL else "action.propose"
    }
    if (
        branch_kind not in definition.allowed_branch_kinds
        or not actor.has_capabilities(needed)
        or scene.observer_entity_id not in actor.controlled_entity_ids
    ):
        return ()
    body = next(
        (item for item in scene.perceived_entities if item.entity_id == scene.observer_entity_id),
        None,
    )
    if (
        body is None
        or body.position is None
        or (body.health is not None and body.health <= 0)
        or body.status in {"DEAD", "DEFEATED", "UNCONSCIOUS", "INCAPACITATED"}
    ):
        return ()
    frame = choice_frame(scene, observations)
    window = ActivityWindow(controlled=True, recovering=bool(body.action_wait_seconds))
    if not window.physical:
        # A controller may still have a voice while the body is committed.
        # Stand-ins require a witnessed opening. Delegates may initiate speech
        # subject to peer_actions' visible-company check.
        opportunity = allow_initiation or bool(frame and frame.speech_ready)
        return _speech_actions() if window.eligible(voice_work=opportunity) else ()
    move_weights, party_choices = (
        _party_travel_options(scene, body.position, persona)
        if frame is not None and not frame.threats and persona is not None
        else ({}, ())
    )
    actions = (
        tuple(
            DecisionAction(
                action=f"Try to take one step {name}",
                command_type=definition.command_type,
                parameters=MoveRequest(dx=dx, dy=dy).model_dump(mode="json"),
                utility_factors={"party_waypoint": move_weights[name]}
                if name in move_weights
                else {},
            )
            for name, dx, dy in _DIRECTIONS
        )
        + party_choices
    )
    if frame is not None and persona is not None:
        actions += _invitation_actions(scene, persona, frame)
    if frame is not None and frame.speech_ready:
        actions += _speech_actions()
    if frame is not None and actor.has_capabilities(attack_definition().required_capabilities):
        actions += tuple(
            DecisionAction(
                action=f"Try a basic melee attack against perceived threat {index + 1}",
                command_type="tabletop.combat.attack",
                parameters=AttackRequest(target_id=threat.entity_id).model_dump(mode="json"),
            )
            for index, threat in enumerate(frame.threats)
            if body.attack_reach != 0 and threat.distance <= (body.attack_reach or 1)
        )
    if frame is not None and frame.threats:
        if not frame.guarded:
            actions += (
                DecisionAction(
                    action="Take a defensive guard",
                    command_type="tabletop.combat.guard",
                    parameters={},
                ),
            )
        spells = body.known_spell_ids if body.known_spell_ids is not None else DEFAULT_SPELLS
        if frame.mana >= 2:
            actions += tuple(
                DecisionAction(
                    action=f"Try an arcane bolt at perceived threat {index + 1}",
                    command_type="tabletop.magic.invoke",
                    parameters=InvokeRequest(
                        spell_id="ARCANE_BOLT", target_id=threat.entity_id
                    ).model_dump(mode="json"),
                )
                for index, threat in enumerate(frame.threats)
                if threat.distance <= 6 and "ARCANE_BOLT" in spells
            )
    if frame is not None and (frame.threats or frame.support_targets):
        spells = body.known_spell_ids if body.known_spell_ids is not None else DEFAULT_SPELLS
        if (
            frame.mana >= 2
            and "MEND" in spells
            and body.health is not None
            and body.max_health
            and body.health < body.max_health
        ):
            actions += (
                DecisionAction(
                    action="Try to mend my wounds",
                    command_type="tabletop.magic.invoke",
                    parameters=InvokeRequest(spell_id="MEND", target_id=body.entity_id).model_dump(
                        mode="json"
                    ),
                ),
            )
        actions += tuple(
            DecisionAction(
                action=f"Try to mend the wounds of past helper {index + 1}",
                command_type="tabletop.magic.invoke",
                parameters=InvokeRequest(spell_id="MEND", target_id=target).model_dump(mode="json"),
            )
            for index, target in enumerate(frame.support_targets)
        )
    if branch_kind is BranchKind.CANONICAL and actor.has_capabilities(
        frozenset({"action.propose", "entity.act"})
    ):
        actions += _story_actions(scene, body.position, story_offers, actions[: len(_DIRECTIONS)])
    return actions


def _story_actions(
    scene: PerceivedScene,
    origin: SceneCoordinate,
    offers: tuple[StoryOffer, ...],
    moves: tuple[DecisionAction, ...],
) -> tuple[DecisionAction, ...]:
    actions: list[DecisionAction] = []
    for index, offer in enumerate(offers, 1):
        actions.extend(
            DecisionAction(
                action=route_action_name(index, choice_index),
                command_type=CHOOSE,
                parameters=ChooseRoute(
                    scene_id=offer.scene_id, choice_id=choice.choice_id
                ).model_dump(mode="json"),
            )
            for choice_index, choice in enumerate(offer.choices, 1)
        )
        informants = frozenset(offer.informant_ids)
        before = departure_distance(scene, informants, origin, 0, 0)
        if before is None:
            continue
        departure = None
        for move in moves:
            distance = departure_distance(
                scene, informants, origin, move.parameters["dx"], move.parameters["dy"]
            )
            if distance is not None and distance > before:
                departure = move.model_copy(update={"action": departure_name(index)})
                before = distance
        if departure is not None:
            actions.append(departure)
    return tuple(actions)
