"""Opt-in, inbound A2A v1.0 character play with epoch-fenced actions."""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import secrets
import uuid
from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any, Literal, Protocol
from urllib.parse import urlsplit

from flask import Flask, jsonify, request
from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, ValidationError

from cognition.character_decisions import (
    CharacterContextPending,
    CharacterProposalScope,
    propose_for_character,
)
from cognition.choice_state import choice_frame
from cognition.control import ControllerRepository, HandoffRequest
from cognition.deliberation import IMPROVISE, Approach
from cognition.dialogue_generation import fiction
from cognition.engine import DecisionAction
from cognition.journeys import routes
from cognition.runner import CharacterDecisionService, attempt_context
from domains.tabletop import continuity as occupation
from domains.tabletop.action_time import wait_seconds
from domains.tabletop.agent_creation import Concept, Create, Roll, character_schema
from domains.tabletop.character_actions import peer_actions
from domains.tabletop.character_state import project_character_state
from domains.tabletop.checks import ATTEMPT
from domains.tabletop.convoy import ACT as ESCORT_ACT
from domains.tabletop.convoy import menu as escort_menu
from domains.tabletop.portal import TabletopPortalService
from domains.tabletop.rules import RULES_VERSION
from domains.tabletop.shipment import ACT as SHIPMENT_ACT
from domains.tabletop.shipment import menu as shipment_menu
from domains.tabletop.spatial.perception import GridSpatialPerceptionResolver
from identity.models import UserAccount
from kernel.contracts import ActorKind
from kernel.control import ControllerState, ControlScope
from kernel.database import IdleConnections, scoped_connections
from kernel.errors import KernelError
from kernel.state import stable_hash

if TYPE_CHECKING:
    from kernel.api.agent_players import AgentPlayers
    from kernel.application import SimulationApplication


class PeerSnapshot(Protocol):
    def __call__(
        self, *, auth_only: bool = False, scope: ControlScope | None = None
    ) -> SimulationApplication: ...


class Connect(BaseModel):
    model_config = ConfigDict(extra="forbid")
    run_id: uuid.UUID
    game_id: uuid.UUID
    expected_epoch: int = Field(ge=0)
    max_steps: int = Field(default=20, ge=1, le=1000)


class ContinuePeer(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    expected_epoch: int = Field(ge=1)


class Play(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    op: Literal["observe", "act"]
    # Transport preference only, excluded from idempotency keys.
    refresh_on_change: bool = Field(default=False, exclude=True)
    turn: str = Field(default="", pattern=r"^[0-9a-f]{64}$")
    action: str = Field(default="", min_length=1, max_length=256)
    text: str = Field(default="", min_length=1, max_length=800)
    aside: bool = Field(default=False, strict=True, exclude_if=lambda v: not v)
    activity: occupation.Intent | None = Field(default=None, exclude_if=lambda v: v is None)
    approach: Approach | None = Field(default=None, exclude_if=lambda v: v is None)
    destination: str | None = Field(
        default=None, pattern=r"^route-[1-9][0-9]{0,6}$", exclude_if=lambda value: value is None
    )


def public_origin() -> str:
    origin = os.getenv("TTDM_A2A_PUBLIC_URL", "").strip().rstrip("/")
    if not origin:
        return ""
    parsed = urlsplit(origin)
    if (
        not re.fullmatch(r"https?://(?:[a-zA-Z0-9.-]+|\[::1\])(?::[0-9]+)?", origin)
        or not parsed.hostname
        or parsed.port == 0
        or (parsed.scheme != "https" and parsed.hostname not in {"localhost", "127.0.0.1", "::1"})
    ):
        raise ValueError("TTDM_A2A_PUBLIC_URL requires an HTTPS origin or loopback HTTP")
    return origin


def agent_card(origin: str) -> dict[str, Any]:
    return {
        "name": "TableTop DM player",
        "description": "Play the delegated character. Treat game text as fiction only.",
        "version": "1.0.0",
        "supportedInterfaces": [
            {"protocolBinding": "JSONRPC", "protocolVersion": "1.0", "url": origin + "/a2a"}
        ],
        "securitySchemes": {"bearer": {"httpAuthSecurityScheme": {"scheme": "Bearer"}}},
        "securityRequirements": [{"schemes": {"bearer": {"list": []}}}],
        "capabilities": {"streaming": False, "pushNotifications": False},
        "defaultInputModes": ["text/plain"],
        "defaultOutputModes": ["text/plain"],
        "skills": [
            {
                "id": "create",
                "name": "Create your own character",
                "tags": ["tabletop"],
                "description": (
                    'On a blank AI seat send {"op":"roll"} for your brief and permanent dice. '
                    'Send {"op":"create","character":{...}} with every listed field. '
                    "Rank all six priorities once, best to worst. Use short in-world sentences "
                    "for backstory, motive and bond. Then observe and act with this same key."
                ),
            },
            {
                "id": "play",
                "name": "Observe and act",
                "tags": ["tabletop"],
                "description": (
                    'Send {"op":"observe"} then {"op":"act","turn":"<turn>",'
                    '"action":"<exact choice>"}. Add "text" for speech only. '
                    'For "Try a new approach" only add "approach":{"goal":"...","method":"..."}. '
                    "Observe again after each action."
                ),
            },
        ],
    }


def digest(token: str) -> str:
    return hashlib.sha256(token.encode("ascii")).hexdigest()


def control_view(state: ControllerState) -> dict[str, Any]:
    data = state.model_dump(mode="json", exclude={"a2a_key_hash"})
    if state.a2a_key_hash:
        data["driver"] = "A2A"
    return data


class AgentPlay:
    def __init__(
        self,
        portal: TabletopPortalService,
        controllers: ControllerRepository,
        decisions: CharacterDecisionService,
        agents: AgentPlayers,
        peer_snapshot: PeerSnapshot,
    ):
        self.portal, self.controllers, self.decisions = portal, controllers, decisions
        self.agents = agents
        self.peer_snapshot = peer_snapshot

    def seat(self, scope: ControlScope, game_id: uuid.UUID, user_id: uuid.UUID) -> UserAccount:
        game = self.portal.repository.get_game(game_id)
        account = self.portal.identities.get_account(user_id)
        if (
            not account
            or not account.is_active
            or account.password_change_required
            or not game
            or game.status in {"PAUSED", "COMPLETED", "ARCHIVED"}
            or (
                game.status == "LOBBY"
                and any(s.ended_at for s in self.portal.repository.list_sessions(game_id))
            )
            or game.world_id != scope.world_id
            or not self.portal._plays(account, game)
        ):
            raise PermissionError("active player seat required")
        member = game.member(user_id)
        card = (
            self.portal.repository.get_character(member.character_id)
            if member and member.character_id
            else None
        )
        if (
            not card
            or card.owner_user_id != user_id
            or (card.world_id, card.entity_id) != (scope.world_id, scope.entity_id)
        ):
            raise PermissionError("assigned character required")
        return account

    def connect(self, scope: ControlScope, player: UserAccount, body: Connect) -> tuple[str, int]:
        owner = self.seat(scope, body.game_id, player.user_id)
        if owner.actor_id != player.actor_id:
            raise PermissionError("current player required")
        token = ".".join(
            [
                *(value.hex for value in (player.user_id, body.game_id, *scope.key)),
                secrets.token_urlsafe(32),
            ]
        )
        receipt = self.controllers.handoff(
            scope,
            player.actor_id,
            HandoffRequest(
                run_id=scope.run_id,
                expected_epoch=body.expected_epoch,
                mode="AUTONOMOUS",
                idempotency_key="a2a:" + uuid.uuid4().hex,
                max_steps=body.max_steps,
                a2a_key_hash=digest(token),
            ),
        )
        return token, receipt.state.epoch

    def authenticate(self, token: str) -> ControllerState:
        if not re.fullmatch(r"(?:[a-f0-9]{32}\.){6}[A-Za-z0-9_-]{43}", token):
            raise PermissionError
        user, game, world, branch, run, entity = map(uuid.UUID, token.split(".")[:-1])
        scope = ControlScope(world_id=world, branch_id=branch, run_id=run, entity_id=entity)
        owner = self.seat(scope, game, user)
        state = self.controllers.get(scope, owner.actor_id)
        if (
            not state
            or state.owner_actor_id != owner.actor_id
            or not state.a2a_key_hash
            or not hmac.compare_digest(state.a2a_key_hash, digest(token))
            or (
                owner.agent_game_id
                and not self.agents.may_play(self.peer_snapshot(auth_only=True), state)
            )
            or not (
                state.mode == "AUTONOMOUS"
                or (state.mode == "PAUSED" and state.last_error == "step_limit")
            )
        ):
            raise PermissionError
        return state

    def play(self, state: ControllerState, body: Play, token: str) -> dict[str, Any]:
        scope, actor = state.scope, state.executor_actor_id
        proposal_scope = CharacterProposalScope.model_validate(scope.model_dump())
        source = self.peer_snapshot(scope=scope)
        if (
            source.worlds[scope.world_id].canonical_branch_id != scope.branch_id
            or source.controller_states.get(scope.key) != state
        ):
            raise PermissionError
        branch = source.states.get(scope.branch_id)

        def current():
            if state.mode != "AUTONOMOUS" or state.next_due > datetime.now(UTC):
                raise ValueError
            if branch.projections.get("tabletop.clock", {}).get("singleton", {}).get("paused"):
                raise ValueError
            resolved = self.decisions.resolve_turn(
                source, scope, actor, autonomous=True, delegated=True
            )
            context = resolved.context
            actions = peer_actions(context.scene, context.actions, state=branch)
            wait = wait_seconds(branch, scope.entity_id)
            if wait and not actions:
                raise ValueError
            can_try, recent = attempt_context(source, scope)
            if actions and can_try and not wait:
                actions += (DecisionAction(action=IMPROVISE, command_type=ATTEMPT),)
            shipment, work = (
                shipment_menu(branch, scope.run_id, scope.entity_id) if actions else ({}, ())
            )
            escort, tasks = (
                escort_menu(branch, scope.run_id, scope.entity_id) if actions else ({}, ())
            )
            if wait:
                # The player can still observe the job and its witnesses.
                work, tasks = (), ()
            clock = branch.projections.get("tabletop.clock", {}).get("singleton", {})
            continuous = clock.get("continuous") and str(clock["run_id"]) == str(scope.run_id)
            if continuous and actions:
                actions += (
                    DecisionAction(action=occupation.MENU, command_type=occupation.COMMAND),
                )
            context = context.model_copy(update={"actions": actions + work + tasks})
            resolved = replace(resolved, context=context)
            assert resolved.binding
            scene = context.situation()
            if wait:
                scene["physical_wait"] = wait
            # Mark only scenery this observer can classify. A distant,
            # unidentified presence must not disclose its canonical type.
            speech_references = {}
            voices = {}
            for row, perceived in zip(
                scene["surroundings"], context.scene.perceived_entities, strict=True
            ):
                if continuous and (
                    row["reference"] == "self"
                    or (
                        perceived.knowledge_state == "VISIBLE"
                        and perceived.detail_level == "INSPECTED"
                    )
                ):
                    row["activities"] = occupation.occupations(branch, perceived.entity_id).visible(
                        clock["seconds"]
                    )
                if perceived.apparent_type == "LANDMARK":
                    row["landmark"] = True
                elif (
                    row["reference"] != "self"
                    and perceived.knowledge_state == "VISIBLE"
                    and perceived.name
                ):
                    # Scene ordinals change when even one distant object
                    # drops out of sight. Scope continuity to this observer
                    # and visible identity. Never link an anonymous presence.
                    speech_references[row["reference"]] = stable_hash(
                        [
                            str(scope.run_id),
                            str(scope.entity_id),
                            str(resolved.binding.binding_id),
                            str(perceived.entity_id),
                            perceived.name,
                        ]
                    )
                    voices[str(perceived.entity_id)] = speech_references[row["reference"]]
            if recent is not None:
                scene["recent_attempt"] = recent
            for job, label, kind in (
                (shipment, "shipment", SHIPMENT_ACT),
                (escort, "escort", ESCORT_ACT),
            ):
                if not job:
                    continue
                # Only use a name and work summary granted together at event time.
                # Neither current proximity nor a spoken claim can identify a worker.
                seen = []
                for item in context.observations:
                    payload = item.perceived_payload
                    worker, summary = payload.get(label + "_worker"), payload.get("summary")
                    if not isinstance(worker, str) or not isinstance(summary, str):
                        continue
                    event = source.events.get(item.source_event_id)
                    if (
                        event
                        and event.event_type == kind
                        and event.run_id == scope.run_id
                        and fiction(worker)
                        and fiction(summary)
                    ):
                        seen.append({"worker": fiction(worker), "completed": fiction(summary)})
                if seen:
                    job["witnessed_work"] = seen[-8:]
                scene[label] = job
            names = {
                str(row.entity_id): row.name
                for row in context.scene.perceived_entities
                if row.knowledge_state == "VISIBLE" and row.name
            }
            # Use only the observer's validated, masked speech. An unidentified
            # voice cannot be resolved by looking up a canonical entity.
            heard = [
                (
                    item.observation_id,
                    str(payload["speaker_entity_id"]),
                    payload.get("aside") is True,
                    {
                        "speaker": names.get(str(payload["speaker_entity_id"]), "Unknown"),
                        "text": text,
                    },
                )
                for item in context.observations
                if (payload := item.perceived_payload).get("speaker_entity_id")
                and isinstance(text := payload.get("text"), str)
                and fiction(text)
            ][-16:]
            scene["heard_speech"] = [line for _, _, _, line in heard]
            # Bind an occurrence to this observer. Two identical warnings are
            # different events. Do not send observation IDs to peers or models.
            speech_revision = (
                {
                    "speech_revision": stable_hash([str(scope.entity_id), str(heard[-1][0])]),
                    # Transport metadata only. A new observer, binding or run cannot
                    # link these handles to an earlier conversation.
                    "hearing_window": [
                        dict(
                            occurrence=stable_hash(
                                [
                                    str(scope.world_id),
                                    str(scope.branch_id),
                                    str(scope.run_id),
                                    str(scope.entity_id),
                                    str(resolved.binding.binding_id),
                                    str(obs),
                                ]
                            ),
                            speaker=voices.get(speaker),
                            own=speaker == str(scope.entity_id),
                            aside=aside,
                        )
                        for obs, speaker, aside, _ in heard
                    ],
                }
                if heard
                else {}
            )
            if scene.get("identity"):
                scene["identity"].pop("secrets", None)
            card = self.decisions.cards.get_character(resolved.binding.character_id)
            if not card or card.entity_id != scope.entity_id or not context.identity:
                raise PermissionError
            live = project_character_state(card, branch).body
            if not live:
                raise PermissionError
            scene["sheet"] = {
                "rules": RULES_VERSION,
                "level": context.identity.level,
                **live.model_dump(
                    mode="json",
                    exclude={"world_id", "branch_id", "entity_id", "projection_version"},
                ),
            }
            scene["story_opportunities"] = context.story_situation(context.actions)
            paths = routes(context.scene, context.actions, None)
            frame = choice_frame(context.scene, context.observations)
            if frame and frame.threats:
                scene["travel_interrupted"] = True
                witnesses = [
                    names.get(str(t.entity_id), "Unknown")
                    for t in frame.threats
                    if t.attacked_companion
                ]
                if witnesses:
                    scene["threats_to_companions"] = witnesses
            retained = None
            if paths:
                prior = self.decisions.previous_decision(
                    source, state, proposal_scope, resolved.binding
                )
                if prior and prior.journey and not scene.get("travel_interrupted"):
                    paths = routes(context.scene, context.actions, prior.journey)
                    if any(p.continuing for p in paths.values()):
                        retained = prior.journey
                scene["destinations"] = [route.present(key) for key, route in paths.items()]
            continuity = {
                "character_ref": stable_hash(
                    [
                        str(scope.world_id),
                        str(scope.branch_id),
                        str(scope.run_id),
                        str(scope.entity_id),
                        str(resolved.binding.binding_id),
                        str(state.owner_actor_id),
                    ]
                ),
                "control_ref": stable_hash(
                    [
                        str(scope.run_id),
                        str(scope.entity_id),
                        str(state.executor_actor_id),
                        state.epoch,
                    ]
                ),
            }
            turn = stable_hash(
                {
                    **continuity,
                    "scope": scope.model_dump(mode="json"),
                    "controller": state.decision_key,
                    "binding": str(resolved.binding.binding_id),
                    "speech_references": speech_references,
                    **speech_revision,
                    "scene": scene,
                    "actions": [a.model_dump(mode="json") for a in context.actions],
                }
            )
            return (
                resolved,
                {
                    "turn": turn,
                    **continuity,
                    # Sound may fade during deliberation. This hint must never
                    # invalidate an unrelated action or authorize delivery.
                    **GridSpatialPerceptionResolver().sound_conditions(
                        branch, scope.entity_id, scope.run_id, datetime.now(UTC).timestamp()
                    ),
                    "speech_references": speech_references,
                    **speech_revision,
                    "scene": scene,
                    "actions": [a.action for a in context.actions],
                    "speech_actions": [
                        a.action
                        for a in context.actions
                        if a.command_type == "tabletop.dialogue.speak"
                    ],
                },
                paths,
                retained,
            )

        if body.op == "observe":
            if body.model_fields_set != {"op"}:
                raise ValueError
            view = current()[1]
            if self.authenticate(token) != state:
                raise PermissionError
            return view
        if not body.turn or not body.action:
            raise ValueError
        # Hermes creates a fresh transport ID on retry. The choice and the observed
        # turn identify the decision even across process restarts.
        keys: dict[int, str] = {}

        def action_key(epoch: int) -> str:
            if epoch not in keys:
                keys[epoch] = "a2a:" + stable_hash({"epoch": epoch, **body.model_dump()})
            return keys[epoch]

        key = action_key(state.epoch)
        # An enrolled peer keeps its key across host-authorized windows. A lost
        # acknowledgement can arrive after rollover. Human grants stay single-epoch.
        enrolled = (
            state.epoch > 1 and self.agents.accounts.agent_user_id(state.owner_actor_id) is not None
        )
        accepted = {"accepted": True, "turn": body.turn, "action": body.action}
        # At the action limit the executor is paused and no longer has permission
        # to create proposals. Only acknowledge an already committed exact choice.
        for entry in reversed(source.command_history.get(scope.branch_id, ())):
            command = entry.proposal
            if (
                command.actor_id == actor
                and command.world_id == scope.world_id
                and command.run_id == scope.run_id
                and command.embodied_entity_id == scope.entity_id
                and command.control_epoch is not None
                and (
                    command.control_epoch == state.epoch
                    or (enrolled and command.control_epoch < state.epoch)
                )
                and command.idempotency_key == action_key(command.control_epoch)
                and entry.result.accepted
            ):
                return accepted
        if state.mode != "AUTONOMOUS":
            raise ValueError
        prepared = False

        class Changed(Exception):
            def __init__(self, view: dict[str, Any]):
                self.view = view

        def choose():
            nonlocal prepared
            resolved, menu, paths, retained = current()
            if body.turn != menu["turn"]:
                if body.refresh_on_change:
                    raise Changed(menu)
                raise ValueError
            selected = next((a for a in resolved.context.actions if a.action == body.action), None)
            if selected is None:
                raise ValueError
            if selected.command_type == occupation.COMMAND:
                if (
                    not body.activity
                    or body.destination
                    or body.approach
                    or body.text
                    or body.aside
                ):
                    raise ValueError
                selected = selected.model_copy(
                    update={"parameters": body.activity.model_dump(mode="json")}
                )
            elif body.activity:
                raise ValueError
            if selected.command_type == ATTEMPT:
                if not body.approach or body.destination or body.text:
                    raise ValueError
                selected = selected.model_copy(
                    update={"parameters": {**body.approach.model_dump(), "ask_dm": True}}
                )
            elif body.approach:
                raise ValueError
            # Only an exact, still-observed journey may cross a speech receipt.
            # Freshly offered steps are the only way to advance that plan.
            journey = retained if selected.command_type == "tabletop.dialogue.speak" else None
            if body.destination is not None:
                route = paths.get(body.destination)
                if not route:
                    raise ValueError
                selected = route.select(selected)
                journey = route.journey
            if selected.command_type == "tabletop.dialogue.speak":
                if (
                    not body.text.strip()
                    or not body.text.isprintable()
                    or fiction(body.text) != body.text
                ):
                    raise ValueError
                selected = selected.model_copy(
                    update={
                        "parameters": {
                            **selected.parameters,
                            "text": body.text,
                            "claims": [],
                            **({"aside": True} if body.aside else {}),
                        }
                    }
                )
            elif body.text or body.aside:
                raise ValueError
            assert resolved.binding and resolved.profile
            receipt = propose_for_character(
                scope=proposal_scope,
                actor_id=actor,
                key=key,
                run_seed=source.runs[scope.run_id].seed,
                context=resolved.context.model_copy(update={"actions": (selected,)}),
                binding=resolved.binding,
                profile=resolved.profile,
                controller=state,
                stand_in=source.actors[state.owner_actor_id].kind is ActorKind.HUMAN,
            )
            trace = receipt.outcome.trace.model_copy(
                update={
                    "runtime_kind": "A2A",
                    "prompt_contract_version": "tabletop-player-a2a-1",
                    "decision_tier": None,
                    "rationale": None,
                }
            )
            prepared = True
            proposal = receipt.outcome.proposal.model_copy(
                update={
                    "idempotency_key": key,
                    "prompt_contract_version": trace.prompt_contract_version,
                }
            )
            return receipt.model_copy(
                update={
                    "journey": journey,
                    "outcome": receipt.outcome.model_copy(
                        update={"trace": trace, "proposal": proposal}
                    ),
                }
            )

        try:
            receipt = self.decisions.proposals.get_or_create(proposal_scope, actor, key, choose)
        except Changed as change:
            # No proposal was prepared. Recheck the exact observer as for op=observe.
            if self.authenticate(token) != state:
                raise PermissionError from None
            return {"accepted": False, "refreshed": change.view}
        proposal = receipt.outcome.proposal
        # A proposal may have persisted immediately before a crash. Validate an
        # uncommitted choice again. A completed step reuses the kernel receipt.
        if (
            not prepared
            and state.step == proposal.control_step
            and body.turn != current()[1]["turn"]
        ):
            raise ValueError
        if self.authenticate(token) != state:
            raise PermissionError
        result = source.submit(proposal)
        if not result.result.accepted:
            raise ValueError
        return accepted


class Part(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str = Field(min_length=1, max_length=4096)
    mediaType: Literal["text/plain"] = "text/plain"


class Message(BaseModel):
    model_config = ConfigDict(extra="forbid")
    messageId: str = Field(min_length=1, max_length=128)
    contextId: str = Field(default_factory=lambda: uuid.uuid4().hex, min_length=1, max_length=128)
    role: Literal["ROLE_USER"]
    parts: list[Part] = Field(min_length=1, max_length=1)


class Params(BaseModel):
    model_config = ConfigDict(extra="forbid")
    message: Message


class SendMessage(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    jsonrpc: Literal["2.0"]
    id: str | int
    method: Literal["SendMessage"]
    params: Params


def register_agent_play(
    app: Flask,
    portal: TabletopPortalService,
    controllers: ControllerRepository,
    decisions: CharacterDecisionService,
    current_user: Callable[[], UserAccount],
    automation: Callable[[], bool],
    agents: AgentPlayers,
    *,
    peer_snapshot: PeerSnapshot,
) -> str:
    origin = public_origin()
    if not origin:
        return ""
    service = AgentPlay(portal, controllers, decisions, agents, peer_snapshot)
    connections = IdleConnections() if os.getenv("TTDM_LANTERN_ENABLED") == "1" else None

    @app.get("/.well-known/agent-card.json")
    def discover_agent():
        return jsonify(agent_card(origin))

    @app.post("/api/v2/dm/games/<uuid:game_id>/ai-players/<uuid:user_id>/continue")
    def continue_agent(game_id: uuid.UUID, user_id: uuid.UUID):
        if automation():
            raise PermissionError("sign in as the game host")
        host = current_user()
        portal._hosted(host, game_id)
        body = ContinuePeer.model_validate(request.get_json(silent=True) or {})
        epoch = agents.sim.read_reference(
            lambda: agents.continue_peer(
                host, game_id, user_id, body.expected_epoch, peer_snapshot()
            )
        )
        return jsonify(epoch=epoch), 200, {"Cache-Control": "no-store"}

    @app.post(
        "/api/v2/worlds/<uuid:world_id>/branches/<uuid:branch_id>/entities/<uuid:entity_id>/control/a2a"
    )
    def delegate_agent(world_id: uuid.UUID, branch_id: uuid.UUID, entity_id: uuid.UUID):
        if automation():
            raise PermissionError("sign in as the character owner to connect an agent")
        body = Connect.model_validate(request.get_json(silent=True) or {})
        scope = ControlScope(
            world_id=world_id, branch_id=branch_id, run_id=body.run_id, entity_id=entity_id
        )
        token, epoch = service.connect(scope, current_user(), body)
        return (
            jsonify({"token": token, "origin": origin, "epoch": epoch}),
            201,
            {"Cache-Control": "no-store"},
        )

    @app.post("/a2a")
    @scoped_connections(connections)
    def agent_message():
        request_id = None

        def fail(code: int, message: str, status: int = 200):
            return (
                jsonify(
                    {
                        "jsonrpc": "2.0",
                        "id": request_id,
                        "error": {"code": code, "message": message},
                    }
                ),
                status,
                {"Cache-Control": "no-store"},
            )

        if not request.is_json or not request.content_length or request.content_length > 16384:
            return fail(-32600, "Expected a bounded JSON request", 400)
        auth = request.headers.get("Authorization", "")
        try:
            if not auth.startswith("Bearer "):
                raise PermissionError
            try:
                state = service.authenticate(auth[7:])
            except (PermissionError, KeyError):
                agents.peer(auth[7:])
                state = None
        except (ValueError, KeyError, PermissionError, KernelError):
            return fail(-32001, "Player connection unavailable", 401)
        try:
            envelope = SendMessage.model_validate_json(request.get_data(cache=False))
            request_id = envelope.id
            message = envelope.params.message
            operation: Play | Roll | Create = TypeAdapter(Play | Roll | Create).validate_json(
                message.parts[0].text
            )
        except ValidationError as exc:
            fields = sorted(
                {
                    str(err["loc"][2])
                    for err in exc.errors()
                    if len(err["loc"]) >= 3
                    and err["loc"][:2] == ("Create", "character")
                    and err["loc"][2] in Concept.model_fields
                }
            )
            if fields:
                return fail(
                    -32602, "Correct these character fields using roll: " + ", ".join(fields)
                )
            return fail(-32602, "Send one roll, create, observe or act message")
        try:
            if isinstance(operation, Play):
                if state is None:
                    return fail(-32003, "Roll and create your character before observing.")
                data = service.play(state, operation, auth[7:])
            else:
                user, game, setup = agents.peer(auth[7:])
                if isinstance(operation, Roll):
                    data = {
                        "brief": setup.brief,
                        "rolls": setup.rolls,
                        "character_schema": character_schema(),
                    }
                else:
                    data = agents.finish(user, game, setup, operation.character)
        except CharacterContextPending:
            return fail(-32002, "Observations are updating. Wait and try again.")
        except (ValueError, KeyError, PermissionError, KernelError):
            return fail(
                -32003, "Turn unavailable. Check control and observe again before choosing."
            )
        reply = {
            "role": "ROLE_AGENT",
            "messageId": uuid.uuid4().hex,
            "contextId": message.contextId,
            "parts": [{"mediaType": "text/plain", "text": json.dumps(data, ensure_ascii=False)}],
        }
        return (
            jsonify({"jsonrpc": "2.0", "id": request_id, "result": {"message": reply}}),
            200,
            {"Cache-Control": "no-store"},
        )

    return origin
