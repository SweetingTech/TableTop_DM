"""Bounded unattended decisions through the normal authorized kernel command path."""

from __future__ import annotations

import time
import uuid
from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, datetime
from functools import partial
from typing import Literal

from cognition.behavior import BehaviorProfile
from cognition.character_decisions import (
    CharacterContextPending,
    CharacterProposalReceipt,
    CharacterProposalRepository,
    CharacterProposalScope,
    propose_for_character,
    require_character_proposal_authority,
    require_projected_character_experience,
)
from cognition.character_plans import CharacterPlan, select_character_plan
from cognition.choices import ChoiceProfile
from cognition.context import CharacterContext
from cognition.control import REPLAN_LIMIT, ControllerRepository
from cognition.conversation import due_reply
from cognition.creature_agency import creature_options
from cognition.deliberation import DeliberationProvider
from cognition.dialogue_generation import DialogueProvider, fiction
from cognition.npc_agency import resident_options
from cognition.recovery import CharacterStalled, progress_constraints
from cognition.store import MindStore
from domains.tabletop.action_time import wait_seconds
from domains.tabletop.campaign.operator.principal import grant_status, principal_id
from domains.tabletop.character_bindings import CharacterBinding, CharacterBindingRepository
from domains.tabletop.character_context import (
    ProfileReader,
    ResolvedCharacterContext,
    resolve_character_context,
)
from domains.tabletop.checks import latest
from domains.tabletop.creatures import CREATURES, Creature
from domains.tabletop.portal import PortalRepository
from domains.tabletop.rules import incapacitated
from domains.tabletop.spatial.service import build_perceived_scene
from kernel.application import SimulationApplication
from kernel.contracts import ActorKind
from kernel.control import ControllerState, ControlScope
from kernel.errors import (
    ActionRejectedAtRevision,
    BodyActionPending,
    BodyIncapacitated,
    BodyOutsideRelevance,
    BodySleeping,
    KernelError,
    WorldClockPaused,
)
from kernel.worker_status import WorkerHeartbeat
from persona.models import CompiledPersona
from population.life import due_obligation
from population.routines import uses_offscreen_routine


def attempt_context(source: SimulationApplication, scope: ControlScope) -> tuple[bool, dict | None]:
    world = scope.world_id
    active = grant_status(world, source.world_authorities.get((world, principal_id(world)))).enabled
    current = latest(source.states.get(scope.branch_id), scope.run_id, scope.entity_id)
    if not current:
        return active, None
    # Keep tools, thresholds, costs, books and controller details out of character knowledge.
    return active and current.outcome != "PENDING", {
        "goal": fiction(current.goal),
        "method": fiction(current.method),
        "outcome": current.outcome,
        "clarify": current.question,
        **({"possible_action": current.action} if current.action else {}),
    }


class CharacterDecisionService:
    def __init__(
        self,
        *,
        snapshot: Callable[[], SimulationApplication],
        read_minds: Callable[[ControlScope, uuid.UUID], MindStore],
        bindings: CharacterBindingRepository,
        cards: PortalRepository,
        profiles: ProfileReader,
        proposals: CharacterProposalRepository,
        reference: SimulationApplication | None,
        behavior_reader: Callable[
            [
                SimulationApplication,
                ControlScope,
                uuid.UUID,
                CharacterContext,
                CharacterBinding,
                CompiledPersona,
            ],
            BehaviorProfile,
        ]
        | None = None,
        choice_reader: Callable[..., ChoiceProfile] | None = None,
        dialogue_provider: DialogueProvider | None = None,
        deliberation_provider: DeliberationProvider | None = None,
        deliberation_kind: Literal["LOCAL_LLM", "HOSTED_LLM"] = "HOSTED_LLM",
        provider_reader: Callable[[], tuple[DialogueProvider | None, DeliberationProvider | None]]
        | None = None,
        fixed_deliberation: bool = False,
    ) -> None:
        self.snapshot, self.read_minds = snapshot, read_minds
        self.bindings, self.cards, self.profiles = bindings, cards, profiles
        self.proposals, self.reference = proposals, reference
        self.behavior_reader = behavior_reader
        self.choice_reader = choice_reader
        self.dialogue_provider = dialogue_provider
        self.deliberation_provider = deliberation_provider
        self.deliberation_kind = deliberation_kind
        self.provider_reader = provider_reader
        self.fixed_deliberation = fixed_deliberation

    def previous_decision(
        self,
        source: SimulationApplication,
        controller: ControllerState,
        scope: CharacterProposalScope,
        binding: CharacterBinding,
        *,
        through_speech: bool = False,
    ) -> CharacterProposalReceipt | None:
        if controller.step == 0:
            return None
        expected_step = controller.step - 1
        for record in reversed(source.command_history.get(controller.branch_id, [])):
            command = record.proposal
            if (
                command.world_id == controller.world_id
                and command.run_id == controller.run_id
                and command.actor_id == controller.executor_actor_id
                and command.embodied_entity_id == controller.entity_id
                and command.decision_authorship == "CHARACTER_POLICY"
                and command.control_epoch == controller.epoch
                and command.control_step == expected_step
                and command.decision_trace_id is not None
                and record.result.accepted
            ):
                prior = self.proposals.find_decision(
                    scope, controller.executor_actor_id, command.decision_trace_id
                )
                if (
                    prior is not None
                    and prior.binding_id == binding.binding_id
                    and prior.outcome.proposal.command_id == command.command_id
                ):
                    if (
                        through_speech
                        and expected_step > 0
                        and prior.plan is None
                        and command.command_type == "tabletop.dialogue.speak"
                    ):
                        expected_step -= 1
                        continue
                    return prior
                break
        return None

    def _previous_plan(
        self,
        source: SimulationApplication,
        controller: ControllerState,
        scope: CharacterProposalScope,
        binding: CharacterBinding,
    ) -> tuple[CharacterPlan, uuid.UUID] | None:
        prior = self.previous_decision(source, controller, scope, binding, through_speech=True)
        if prior is None or prior.plan is None:
            return None
        return prior.plan, prior.outcome.proposal.command_id

    def resolve_turn(
        self,
        source: SimulationApplication,
        scope: ControlScope,
        actor_id: uuid.UUID,
        *,
        autonomous: bool,
        resident_turn: bool = False,
        delegated: bool = False,
    ) -> ResolvedCharacterContext:
        proposal_scope = CharacterProposalScope.model_validate(scope.model_dump())
        require_character_proposal_authority(source, proposal_scope, actor_id)
        if source.runs[scope.run_id].status not in {"ACTIVE", "RUNNING"}:
            raise ValueError("character proposals require an active run")
        branch = source.states.get(scope.branch_id)
        if autonomous and uses_offscreen_routine(branch, scope.entity_id):
            raise BodyOutsideRelevance("body is following its background routine")
        minds = self.read_minds(scope, actor_id)
        scene = build_perceived_scene(
            source,
            minds,
            world_id=scope.world_id,
            branch_id=scope.branch_id,
            observer_entity_id=scope.entity_id,
            actor_id=actor_id,
        )
        require_projected_character_experience(source, minds, proposal_scope, actor_id)
        resolved = resolve_character_context(
            simulation=source,
            scene=scene,
            minds=minds,
            actor_id=actor_id,
            run_id=scope.run_id,
            bindings=self.bindings,
            cards=self.cards,
            profile_reader=self.profiles,
            allow_initiation=delegated,
        )
        if resolved.binding is None or resolved.profile is None:
            raise ValueError("a pinned character binding is required")
        body = branch.projections.get("tabletop.entities", {}).get(str(scope.entity_id), {})
        if incapacitated(body):
            raise BodyIncapacitated("body is incapacitated")
        if wait_seconds(branch, scope.entity_id) and (
            resident_turn
            or not resolved.context.actions
            or any(a.command_type != "tabletop.dialogue.speak" for a in resolved.context.actions)
        ):
            raise BodyActionPending("body is still completing its previous action")
        if resident_turn:
            raw = branch.projections.get(CREATURES, {}).get(str(scope.entity_id))
            if raw:
                row = Creature.model_validate(raw)
                if row.order and row.order.run_id != scope.run_id:
                    row = row.model_copy(update={"order": None})
                context = creature_options(
                    resolved.context,
                    resolved.profile,
                    row,
                    lambda who: minds.relationship(scope.entity_id, who, branch_id=scope.branch_id),
                )
                return replace(resolved, context=context)
            now = (
                branch.projections.get("tabletop.clock", {}).get("singleton", {}).get("seconds", 0)
            )
            context = resident_options(
                resolved.context,
                resolved.profile,
                relationship=lambda who: minds.relationship(
                    scope.entity_id, who, branch_id=scope.branch_id
                ),
                obligation=due_obligation(branch, str(scope.entity_id), now) is not None,
                event_order={
                    key: index
                    for index, (key, event) in enumerate(source.events.items())
                    if event.run_id == scope.run_id and event.branch_id == scope.branch_id
                },
            )
            return replace(resolved, context=context)
        return resolved

    def decide(
        self,
        scope: ControlScope,
        actor_id: uuid.UUID,
        key: str,
        controller: ControllerState | None = None,
    ) -> CharacterProposalReceipt:
        proposal_scope = CharacterProposalScope.model_validate(scope.model_dump())
        reference = self.reference

        def prepare() -> Callable[[], CharacterProposalReceipt]:
            source = self.snapshot()
            entity = source.entities.get((scope.branch_id, scope.entity_id))
            resident_turn = (
                controller is not None
                and entity is not None
                and entity.entity_type != "PLAYER_CHARACTER"
            )
            resolved = self.resolve_turn(
                source,
                scope,
                actor_id,
                autonomous=controller is not None,
                resident_turn=resident_turn,
            )
            assert resolved.binding is not None and resolved.profile is not None
            body = (
                source.states.get(scope.branch_id)
                .projections.get("tabletop.entities", {})
                .get(str(scope.entity_id), {})
            )
            creature = (
                source.states.get(scope.branch_id)
                .projections.get(CREATURES, {})
                .get(str(scope.entity_id))
                if resident_turn
                else None
            )
            busy = bool(wait_seconds(source.states.get(scope.branch_id), scope.entity_id))
            plan = (
                select_character_plan(
                    resolved.context,
                    controller,
                    hunger=max(0, int(body.get("hunger", 0))),
                    fatigue=max(0, int(body.get("fatigue", 0))),
                    previous=self._previous_plan(
                        source, controller, proposal_scope, resolved.binding
                    ),
                )
                if controller is not None and not creature and not busy
                else None
            )
            reply = None
            recovery = None
            if controller is not None and not creature:
                reply = due_reply(
                    resolved.context, controller, source.events.get, now=datetime.now(UTC)
                )
                if busy and reply is None:
                    raise BodyActionPending("body is still completing its previous action")
                if busy and controller.max_steps - controller.step == 1:
                    # Speech is untimed, but still consumes an authorized step. Preserve
                    # the last one for reassessment once the withdrawal has completed.
                    prior = self._previous_plan(
                        source, controller, proposal_scope, resolved.binding
                    )
                    if prior and prior[0].status == "ACTIVE" and prior[0].action == "WITHDRAW":
                        raise BodyActionPending("pending recovery requires a ready body")
                recovery = progress_constraints(
                    controller,
                    resolved.context,
                    source.command_history.get(scope.branch_id, ()),
                    reply,
                    source.events.get,
                )
            entity = source.entities[(scope.branch_id, scope.entity_id)]
            owner = (
                source.actors.get(entity.controller_actor_id)
                if entity.controller_actor_id
                else None
            )
            dialogue, deliberation = self.dialogue_provider, self.deliberation_provider
            kind = self.deliberation_kind
            if self.provider_reader is not None:
                voice, planner = self.provider_reader()
                if voice is not None:
                    dialogue = voice
                if planner is not None and not self.fixed_deliberation:
                    deliberation = planner
                    kind = (
                        "LOCAL_LLM"
                        if getattr(planner, "runtime_kind", None) == "LOCAL_LLM"
                        else "HOSTED_LLM"
                    )
            can_try, recent = (False, None) if creature or busy else attempt_context(source, scope)
            if creature and not (
                creature["intelligence"] == "REASONING"
                and len(resolved.context.actions) > 1
                and all(
                    a.command_type == "tabletop.creature.answer" for a in resolved.context.actions
                )
            ):
                deliberation = None
            return partial(
                propose_for_character,
                creature_turn=bool(creature),
                resident_turn=resident_turn,
                can_improvise=can_try,
                recent_attempt=recent,
                scope=proposal_scope,
                actor_id=actor_id,
                key=key,
                run_seed=source.runs[scope.run_id].seed,
                context=resolved.context,
                binding=resolved.binding,
                profile=resolved.profile,
                controller=controller,
                stand_in=(
                    entity.entity_type == "PLAYER_CHARACTER"
                    and owner is not None
                    and owner.kind is ActorKind.HUMAN
                ),
                dialogue_provider=dialogue,
                deliberation_provider=deliberation,
                deliberation_kind=kind,
                plan=plan,
                reply=reply,
                recovery_constraints=recovery,
                human_epoch=source.controller_states[scope.key].epoch
                if scope.key in source.controller_states
                else None,
                behavior=self.behavior_reader(
                    source, scope, actor_id, resolved.context, resolved.binding, resolved.profile
                )
                if self.behavior_reader
                else None,
                choices=self.choice_reader(
                    source, scope, actor_id, resolved.context, resolved.binding, resolved.profile
                )
                if self.choice_reader
                else None,
            )

        def generate() -> CharacterProposalReceipt:
            decision = reference.read_reference(prepare) if reference else prepare()
            receipt = decision()
            if reference is not None:
                current = reference.read_reference(
                    lambda: self.bindings.latest(scope.key, actor_id=actor_id)
                )
                if current is None or current.binding_id != receipt.binding_id:
                    raise ValueError("character binding changed while preparing the proposal")
            return receipt

        def check_reference() -> None:
            if reference is not None:
                reference.read_reference(
                    lambda: require_character_proposal_authority(
                        reference, proposal_scope, actor_id
                    )
                )

        check_reference()
        receipt = self.proposals.get_or_create(proposal_scope, actor_id, key, generate)
        check_reference()
        return receipt


class CharacterRunner:
    def __init__(
        self,
        controllers: ControllerRepository,
        decisions: CharacterDecisionService,
        snapshot: Callable[[], SimulationApplication],
        may_play: Callable[[SimulationApplication, ControllerState], bool] | None = None,
    ) -> None:
        self.controllers, self.decisions, self.snapshot = controllers, decisions, snapshot
        self.may_play = may_play

    def run_once(self) -> int:
        committed = 0
        for controller in self.controllers.due():
            try:
                source = self.snapshot()
                if self.may_play and not self.may_play(source, controller):
                    continue
                clock = (
                    source.states.get(controller.branch_id)
                    .projections.get("tabletop.clock", {})
                    .get("singleton")
                )
                if clock is not None and clock["paused"]:
                    continue
                body = (
                    source.states.get(controller.branch_id)
                    .projections.get("tabletop.entities", {})
                    .get(str(controller.entity_id), {})
                )
                if body.get("asleep") or incapacitated(body):
                    continue
                receipt = self.decisions.decide(
                    controller.scope,
                    controller.executor_actor_id,
                    controller.decision_key,
                    controller,
                )
                try:
                    current = self.snapshot()
                    if self.may_play and not self.may_play(current, controller):
                        continue
                    current.submit(receipt.outcome.proposal)
                except ActionRejectedAtRevision as error:
                    if error.revision <= receipt.projection_version:
                        raise
                    self.controllers.defer(
                        controller, "action_invalidated", retry_limit=REPLAN_LIMIT
                    )
                    continue
                committed += 1
            except BodyOutsideRelevance:
                self.controllers.defer(controller, None)
            except (WorldClockPaused, BodySleeping, BodyIncapacitated, BodyActionPending):
                # Pause may win after the initial check, including during model generation.
                # Keep epoch/step, mode and failure budget intact for clock resume.
                continue
            except CharacterContextPending:
                self.controllers.defer(controller, "character_context_pending", retry_limit=39)
            except CharacterStalled as error:
                self.controllers.defer(controller, error.reason)
            except (ValueError, PermissionError, KernelError):
                # Diagnostic details may contain hidden state. Store a stable operator code.
                self.controllers.defer(controller, "action_failed")
        return committed

    def run_forever(self) -> None:
        heartbeat = WorkerHeartbeat("runner")
        while True:
            self.run_once()
            heartbeat.pulse()
            time.sleep(0.25)
