"""Voluntary decisions for a resident's own controller. Never a command executor."""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from uuid import UUID

from cognition.choice_state import choice_frame
from cognition.context import CharacterContext
from cognition.engine import DecisionAction
from cognition.goal_motivation import LEVEL
from cognition.models import RelationshipVector
from domains.tabletop.dialogue import SpeechRequest
from domains.tabletop.parties import LeaveParty
from domains.tabletop.party_coordination import FollowPlan
from domains.tabletop.spatial.scene import actionable_party_invitations
from persona.models import CompiledPersona

VERSION = "resident-agency-2"
SPEAK = "tabletop.dialogue.speak"
MOVE = "tabletop.spatial.move"
RESPONSE = "tabletop.party.respond"
FOLLOW = "tabletop.party.follow"
YIELD = "I yield. I won't strike again if you let me go."
TRUCE = "Hold on. Can we settle this without another blow?"
LOSS = "Someone has died here. We need to stop and take stock."
TERMS = "What are the wages, and what risks would I be taking?"


@dataclass(frozen=True)
class Appeal:
    speaker: UUID
    words: str
    delivery: str

    def mentions(self, pattern: str) -> bool:
        return bool(
            re.search(r"\b(?:" + pattern + r")\b", self.words.replace("’", "'"), re.IGNORECASE)
        )

    @property
    def pressure(self) -> bool:
        return self.mentions(
            r"or else|or die|obey me|(?:i|we)(?:'ll| will| shall| can| am going to| are going to)"
            r" (?:kill|hurt) you"
            r"|(?:i|we) threaten you"
        )

    @property
    def wage_offer(self) -> bool:
        # Only a negation in the payment clause disqualifies an offer.
        words = self.words.casefold().replace("’", "'")
        for clause in re.split(r"[,.!?;]|\b(?:and|but|yet)\b", words):
            offer = re.search(
                r"\b(?:pay you|offer you|wages of) "
                r"(?:[1-9][0-9]*|one|two|three|four|five|six|seven|eight|nine|ten) "
                r"(?:gold|coins?|silver|coppers?)\b",
                clause,
            )
            if offer and not re.search(
                r"\b(?:no|not|never|nothing|cannot|unpaid|without)\b|n't\b", clause[: offer.start()]
            ):
                return True
        return False

    @property
    def favor(self) -> float:
        if self.pressure:
            return -1.5
        # How it sounded, never whether the statement was true.
        return {"ASSURED": 0.65, "HESITANT": -0.65, "MIXED": -0.2}.get(self.delivery, 0.0)


def reply_action(label: str, words: str, priority: float) -> DecisionAction:
    return DecisionAction(
        action="Respond: " + label,
        command_type=SPEAK,
        parameters=SpeechRequest(text=words).model_dump(mode="json"),
        utility_factors={"social_response": priority},
    )


def response(appeal: Appeal, bond: RelationshipVector, disposition: float) -> DecisionAction | None:
    """A bid can open a conversation. It grants no consent, items or allegiance."""
    if appeal.pressure:
        if bond.fear >= 20:
            return reply_action("ask for safe passage", "Let me leave in peace.", 1.8)
        return reply_action("reject the threat", "Threats won't win my help.", 1.8)
    if appeal.mentions("flirt|kiss|date with me|beautiful|court you|seduce"):
        if (bond.attraction or 0) > 0 and disposition > 0 and bond.fear == 0:
            return reply_action(
                "show interest", "I like your company. Let's talk a little longer.", 1.6
            )
        return reply_action("set a boundary", "I'm not interested. Please respect that.", 1.6)
    if appeal.mentions("coin|coins|gold|pay|wages|hire|price|bargain"):
        if disposition < 0:
            return reply_action("decline the terms", "I won't take those terms.", 1.5)
        return reply_action("negotiate terms", "What would you expect of me for that price?", 1.5)
    if appeal.mentions("trust me|believe me|i swear|my word|i promise"):
        if disposition < 0.25 or bond.suspicion > 15:
            return reply_action("ask for evidence", "What proof can you show me?", 1.5)
        return reply_action("hear the claim", "I'm listening. Tell me what you know.", 1.5)
    if appeal.mentions("please|join us|help us|come with|persuade|side with"):
        if disposition <= 0:
            return reply_action("refuse the request", "No. I have my own reasons.", 1.4)
        return reply_action("consider the request", "I might help. What do you have in mind?", 1.4)
    return None


def affinity(bond: RelationshipVector) -> float:
    return max(
        -1.5,
        min(
            1.5,
            (
                bond.trust
                + bond.affection / 2
                + bond.obligation / 2
                - bond.resentment
                - bond.suspicion
                - bond.fear / 2
            )
            / 35,
        ),
    )


def resident_options(
    context: CharacterContext,
    profile: CompiledPersona,
    *,
    relationship: Callable[[UUID], RelationshipVector],
    obligation: bool,
    event_order: dict[UUID, int],
) -> CharacterContext:
    """Score and constrain only already authorized, physically perceived options."""
    scene = context.scene
    me = scene.observer_entity_id
    frame = choice_frame(scene, context.observations)
    if not frame or not context.actions:
        return context
    visible = {r.entity_id: r for r in scene.perceived_entities if r.knowledge_state == "VISIBLE"}
    body = visible.get(me)
    if not body or not body.position:
        return context
    traits = profile.deep_traits
    cautious = LEVEL.get(str(traits.get("risk_tolerance")), 0) < 0
    loyal = LEVEL.get(str(traits.get("community_loyalty")), 0) / 40
    agreeable = LEVEL.get(str(traits.get("agreeableness")), 0) / 50
    values = context.identity.authored_identity if context.identity else None
    interests = (
        set(
            re.findall(
                r"[a-z]{4,}", " ".join((*values.motives, *values.values, *values.bonds)).casefold()
            )
        )
        if values
        else set()
    )
    interests -= {"with", "from", "will", "they", "them", "their", "this", "that", "never"}
    threats = {t.entity_id for t in frame.threats}
    losses = {who for who, row in visible.items() if row.status == "DEAD"}
    attacked_by: set[UUID] = set()
    appeal = None
    last_spoken = ""
    stood_down = False
    heard: dict[UUID, tuple[int, Appeal]] = {}
    noticed_loss = False
    asked_wages = -1
    for item in context.observations:
        if item.observer_entity_id != me or item.source_event_id not in event_order:
            continue
        index = event_order[item.source_event_id]
        data = item.perceived_payload
        attacker = data.get("attacker_id") or (
            data.get("caster_id") if data.get("effect") == "DAMAGE" else None
        )
        if attacker and str(data.get("target_id")) == str(me):
            attacked_by.add(UUID(str(attacker)))
            stood_down = False
        if not data.get("speaker_entity_id") or not isinstance(data.get("text"), str):
            continue
        sender = UUID(str(data["speaker_entity_id"]))
        if sender == me:
            last_spoken = data["text"]
            stood_down |= last_spoken in {YIELD, TRUCE}
            noticed_loss |= last_spoken == LOSS
            if last_spoken == TERMS:
                asked_wages = index
            appeal = None
        elif not data.get("directed") or data.get("delivery"):
            appeal = Appeal(sender, data["text"], data.get("delivery", ""))
            if appeal.delivery:
                heard[sender] = (index, appeal)

    options: list[DecisionAction] = []
    extras: list[DecisionAction] = []
    wounded = bool(
        body.max_health and body.health is not None and body.health * 2 <= body.max_health
    )
    shaken = wounded or bool(losses) or any(relationship(t).fear >= 20 for t in threats)
    invitations = {str(i.invitation_id): i for i in actionable_party_invitations(scene)}
    speaking = None
    if appeal and appeal.speaker in visible:
        bond = relationship(appeal.speaker)
        speaking = response(appeal, bond, affinity(bond) + agreeable + appeal.favor)
        if speaking:
            extras.append(speaking)
    concerns = []
    if obligation:
        concerns.append("I have a commitment due now.")
    if stood_down:
        concerns.append("I have offered to stop fighting.")
    if losses and not noticed_loss and not threats:
        extras.append(reply_action("acknowledge a visible death", LOSS, 1.7))

    if threats and not stood_down:
        extras.append(reply_action("offer a truce", TRUCE, 0.45 if cautious else -0.2))
        if shaken:
            extras.append(reply_action("yield and disengage", YIELD, 2.0 if cautious else 0.6))

    departing = set()
    for number, party in enumerate(scene.parties, 1):
        peers = set(party.member_ids) - {me}
        betrayed = bool(peers & attacked_by)
        distrust = any(relationship(who).trust <= -30 for who in peers)
        if betrayed or distrust:
            concerns.append(f"I no longer trust party {number}.")
        loss = bool(losses & peers)
        leave = betrayed or distrust or obligation or (cautious and wounded and bool(threats))
        if leave:
            departing.add(str(party.party_id))
        reason = (
            "I was attacked by one of our own."
            if betrayed
            else "I have a commitment to keep."
            if obligation
            else "I no longer trust this company."
            if distrust
            else "I need to get somewhere safe."
            if wounded
            else "I need to go my own way."
        )
        extras.append(
            DecisionAction(
                action=f"Leave party {number}",
                command_type="tabletop.party.leave",
                parameters=LeaveParty(
                    party_id=party.party_id, reason=reason, hostile=betrayed
                ).model_dump(mode="json"),
                utility_factors={
                    "betrayal": 4.0 if betrayed else 0.0,
                    "duty_or_safety": 2.5 if leave else -1.2,
                    "loyalty": -loyal,
                },
            )
        )
        if me in party.following_member_ids and party.plan_event_id and party.waypoint:
            extras.append(
                DecisionAction(
                    action=f"Stop following party plan {number}",
                    command_type=FOLLOW,
                    parameters=FollowPlan(
                        party_id=party.party_id, plan_event_id=party.plan_event_id, follow=False
                    ).model_dump(mode="json"),
                    utility_factors={"reconsider_route": 1.8 if loss or threats else -0.6},
                )
            )

    origin = body.position

    def nearest(dx: int, dy: int) -> int:
        return min(
            max(abs(origin.x + dx - p.x), abs(origin.y + dy - p.y))
            for t in threats
            if (p := visible[t].position)
        )

    for option in context.actions:
        kind = option.command_type
        params = dict(option.parameters)
        factors = dict(option.utility_factors)
        if kind == RESPONSE:
            invitation = invitations.get(str(params["invitation_id"]))
            if not invitation:
                continue
            host = invitation.inviter_id
            bond = relationship(host)
            offered_at = event_order.get(invitation.invitation_id)
            recent = heard.get(host)
            pitch = (
                recent[1] if recent and offered_at is not None and recent[0] > offered_at else None
            )
            conflict = bool(scene.parties) or obligation or invitation.terms_changed
            unsafe = (
                host in attacked_by
                or host in threats
                or bond.trust <= -30
                or bool(pitch and pitch.pressure)
                or bool(appeal and appeal.speaker == host and appeal.pressure)
            )
            unsigned = invitation.role == "HIRELING" and not (pitch and pitch.wage_offer)
            if (
                unsigned
                and not conflict
                and not unsafe
                and offered_at is not None
                and asked_wages < offered_at
                and not any(a.parameters.get("text") == TERMS for a in extras)
            ):
                extras.append(reply_action("ask about wages", TERMS, 2.8))
            if params["accept"]:
                if conflict or unsafe or unsigned:
                    continue
                params["expected_goal"] = invitation.goal
            direction = 1 if params["accept"] else -1
            shared = bool(
                interests.intersection(re.findall(r"[a-z]{4,}", invitation.goal.casefold()))
            )
            factors.update(
                trust=direction * affinity(bond),
                shared_interest=direction * (0.45 if shared else 0.0),
                commitment=3.0 if conflict or unsafe or unsigned else 0.0,
                heard_offer=direction * (pitch.favor if pitch else 0.0),
                answer=0.25,
            )
        if kind == FOLLOW and (
            str(params["party_id"]) in departing or (losses and not noticed_loss)
        ):
            continue
        if kind == MOVE:
            if threats and nearest(params["dx"], params["dy"]) > nearest(0, 0):
                factors["retreat"] = 1.25 if stood_down or shaken else 0.15 if cautious else -0.1
            if departing or (losses and not noticed_loss):
                factors.pop("party_waypoint", None)
        if kind == SPEAK and (speaking or stood_down):
            continue
        if stood_down and (
            kind == "tabletop.combat.attack"
            or (kind == "tabletop.magic.invoke" and params.get("spell_id") != "MEND")
        ):
            continue
        options.append(option.model_copy(update={"utility_factors": factors, "parameters": params}))
    return context.model_copy(
        update={"actions": tuple(options + extras), "personal_concerns": tuple(concerns)}
    )
