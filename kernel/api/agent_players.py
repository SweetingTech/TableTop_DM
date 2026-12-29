"""Host-authorized, recoverable AI player enrollment. Network I/O never holds game locks."""

from __future__ import annotations

import hmac
import secrets
import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from flask import Flask, jsonify, request

from cognition.agent_creation import author, configured_author
from cognition.control import ControlConflict, ControllerRepository, HandoffRequest
from cognition.dialogue_generation import fiction
from cognition.openai_compatible import OpenAICompatibleChat
from domains.tabletop.agent_creation import (
    POLICY,
    PROMPT,
    Concept,
    Reservation,
    Setup,
    brief,
    roll,
    sheet,
)
from domains.tabletop.portal import GameMember, HostedGame, TabletopPortalService
from domains.tabletop.rules import RULES_VERSION
from identity.models import UserAccount
from kernel.api.agent_play import digest, public_origin
from kernel.application import SimulationApplication
from kernel.contracts import ActorKind, RunKind
from kernel.control import ControllerState, ControlScope
from kernel.state import stable_hash

AGENT_STEP_WINDOW = 1000


def card_id(user_id: uuid.UUID) -> uuid.UUID:
    return uuid.uuid5(user_id, "ttdm:agent-character")


class AgentPlayers:
    def __init__(
        self,
        portal: TabletopPortalService,
        simulation: SimulationApplication,
        controllers: ControllerRepository,
        assign: Callable[[uuid.UUID, UserAccount, uuid.UUID, uuid.UUID, ControlScope], None],
        hydrate: Callable[[], None],
        author_provider: Callable[[], OpenAICompatibleChat | None] = configured_author,
    ):
        self.portal = portal
        self.accounts = portal.identities
        self.repo = portal.repository
        self.sim = simulation
        self.controllers = controllers
        self.assign = assign
        self.hydrate = hydrate
        self.author_provider = author_provider

    def register(
        self, app: Flask, current_user: Callable[[], UserAccount], automation: Callable[[], bool]
    ) -> None:
        @app.route("/api/v2/dm/games/<uuid:game_id>/ai-players", methods=["GET", "POST"])
        def ai_players(game_id: uuid.UUID):
            if automation():
                raise PermissionError("sign in as the game manager")
            host = current_user()
            game = self.portal._hosted(host, game_id)
            origin = public_origin()
            if request.method != "POST":
                try:
                    provider = self.author_provider()
                except ValueError:
                    provider = None
                items = []
                for row in game.members:
                    if not row.accepted:
                        continue
                    raw = self.accounts.agent_setup(row.user_id)
                    if raw:
                        items.append(self.view(row.user_id, Setup.model_validate(raw)))
                return (
                    jsonify(
                        origin=origin,
                        local_model=provider.model_version
                        if provider and provider.runtime_kind == "LOCAL_LLM"
                        else "",
                        hosted_model=provider.model_version
                        if provider and provider.runtime_kind == "HOSTED_LLM"
                        else "",
                        items=items,
                    ),
                    200,
                    {"Cache-Control": "no-store"},
                )
            body = Reservation.model_validate(request.get_json(force=True))
            provider = None if body.provider == "A2A" else self.author_provider()
            if (body.provider == "A2A" and not origin) or (
                body.provider != "A2A"
                and (provider is None or provider.runtime_kind != f"{body.provider}_LLM")
            ):
                raise ValueError("enable the selected AI player provider on the host")
            model = provider.model_version if provider else "A2A"
            fingerprint = (
                stable_hash([provider.runtime_kind, provider.base_url, model]) if provider else ""
            )
            user, setup, token = self.sim.read_reference(
                lambda: self.reserve(game_id, host, body, model, fingerprint)
            )
            if provider:
                # Retrying after a partial save must reuse the first authored card.
                choice = None if self.repo.get_character(card_id(user)) else author(provider, setup)
                self.finish(user, game_id, setup, choice)
            data = {"origin": origin, "seat": self.view(user, setup)}
            if token:
                data["token"] = token
            return jsonify(data), 201, {"Cache-Control": "no-store"}

    def view(self, user: uuid.UUID, setup: Setup) -> dict[str, Any]:
        card = self.repo.get_character(card_id(user))
        state = self.controller(user, setup) if card and card.entity_id else None
        status = "WAITING"
        if state:
            status = (
                "READY"
                if (state.mode == "AUTONOMOUS" and state.a2a_key_hash == setup.token_hash)
                else "PAUSED"
            )
        return {
            "user_id": str(user),
            "request_id": str(setup.request_id),
            "display_name": setup.display_name,
            "provider": setup.provider,
            "model": setup.model,
            "status": status,
            "character": sheet(card) if card else None,
        }

    def controller(self, user: uuid.UUID, setup: Setup):
        account = self.accounts.get_account(user)
        if not account:
            raise PermissionError
        try:
            return self.controllers.get(setup.scope, account.actor_id)
        except (PermissionError, KeyError):
            return None

    def continue_peer(
        self,
        host: UserAccount,
        game_id: uuid.UUID,
        user: uuid.UUID,
        expected_epoch: int,
        source: SimulationApplication,
    ) -> int:
        """Start another bounded window for an exhausted game-owned peer only."""
        self.portal._hosted(host, game_id)
        raw = self.accounts.agent_setup(user)
        if not raw:
            raise PermissionError("an enrolled AI player is required")
        setup = Setup.model_validate(raw)
        if setup.host_id != host.user_id or setup.provider != "A2A" or not setup.token_hash:
            raise PermissionError("only the enrolling host can continue this peer")
        _, account, _ = self.authorized(user, game_id, setup, source)
        scope = setup.scope
        # The AI account owns the original handoff. Serialize against game status
        # and membership changes under that same RLS identity.
        with self.repo.game_write(game_id, account.actor_id):
            state = self.controllers.get(scope, account.actor_id)
            if (
                not state
                or state.owner_actor_id != account.actor_id
                or state.a2a_key_hash != setup.token_hash
                or not self.may_play(source, state)
                or source.runs[scope.run_id].status not in {"ACTIVE", "RUNNING"}
                or source.states.get(scope.branch_id)
                .projections.get("tabletop.clock", {})
                .get("singleton", {})
                .get("paused")
            ):
                raise PermissionError("a live enrolled peer is required")
            if state.epoch == expected_epoch:
                if (
                    state.mode != "PAUSED"
                    or state.last_error != "step_limit"
                    or state.step != state.max_steps
                    or state.next_due > datetime.now(UTC)
                ):
                    raise ControlConflict("only an exhausted action window can continue")
            elif state.epoch != expected_epoch + 1:
                raise ControlConflict("controller changed")
            # A duplicate request retrieves the original receipt. The handoff
            # repository checks the expected epoch under the branch lock.
            receipt = self.controllers.handoff(
                scope,
                account.actor_id,
                HandoffRequest(
                    run_id=scope.run_id,
                    expected_epoch=expected_epoch,
                    mode="AUTONOMOUS",
                    idempotency_key=f"agent-continue:{expected_epoch}",
                    max_steps=state.max_steps,
                    interval_ms=state.interval_ms,
                    a2a_key_hash=setup.token_hash,
                ),
            )
            return receipt.state.epoch

    def reserve(
        self, game_id: uuid.UUID, host: UserAccount, body: Reservation, model: str, fingerprint: str
    ) -> tuple[uuid.UUID, Setup, str | None]:
        self.hydrate()
        user = uuid.uuid5(game_id, f"ttdm:agent:{body.request_id}")
        with self.repo.game_write(game_id, host.actor_id):
            game = self.portal._hosted(host, game_id)
            world = self.sim.worlds[game.world_id]
            previous = self.accounts.agent_setup(user)
            if previous:
                setup = Setup.model_validate(previous)
                if (
                    setup.host_id != host.user_id
                    or setup.display_name != body.display_name
                    or setup.provider != body.provider
                    or setup.cadence != body.cadence
                    or setup.model != model
                    or (setup.author_fingerprint and setup.author_fingerprint != fingerprint)
                    or not any(m.user_id == user and m.accepted for m in game.members)
                ):
                    raise ValueError("AI reservation changed or was removed")
                self.authorized(user, game_id, setup)
                return user, setup, None
            if game.status in {"COMPLETED", "ARCHIVED"}:
                raise ValueError("choose an active game")
            runs = [
                r
                for r in self.sim.runs.values()
                if (r.world_id, r.branch_id) == (game.world_id, world.canonical_branch_id)
                and r.kind is RunKind.LIVE
                and r.status in {"ACTIVE", "RUNNING", "PAUSED", "QUEUED"}
            ]
            if not runs:
                raise ValueError("start a live run in this world before adding AI players")
            scope = ControlScope(
                world_id=game.world_id,
                branch_id=world.canonical_branch_id,
                run_id=max(runs, key=lambda r: (r.started_at, r.run_id)).run_id,
                entity_id=uuid.uuid5(
                    uuid.NAMESPACE_URL,
                    f"tabletop-dm:character-entity:{game.world_id}:{card_id(user)}",
                ),
            )
            member = GameMember(
                user_id=user,
                username=f"agent-{user.hex}",
                display_name=body.display_name,
                membership_role="PLAYER",
                status="JOINED",
                joined_at=datetime.now(UTC),
            )
            game.check_capacity(member)
            token = None
            if body.provider == "A2A":
                token = ".".join(
                    [*(v.hex for v in (user, game_id, *scope.key)), secrets.token_urlsafe(32)]
                )
            seed = secrets.randbits(63)
            setup = Setup(
                **body.model_dump(),
                host_id=host.user_id,
                scope=scope,
                continuation_epoch=world.continuation_epoch,
                model=model,
                author_fingerprint=fingerprint,
                seed=seed,
                rolls=roll(seed),
                token_hash=digest(token) if token else None,
                brief=brief(game, world.name),
            )
            self.accounts.create_agent(
                user_id=user,
                game_id=game_id,
                world_id=game.world_id,
                actor_user_id=host.user_id,
                display_name=body.display_name,
                setup=setup.model_dump(mode="json"),
            )
            self.repo.set_member(game_id, member)
            return user, setup, token

    def authorized(
        self,
        user: uuid.UUID,
        game_id: uuid.UUID,
        setup: Setup,
        source: SimulationApplication | None = None,
    ) -> tuple[UserAccount, UserAccount, HostedGame]:
        host = self.accounts.get_account(setup.host_id)
        account = self.accounts.get_account(user)
        if not host or not account or account.agent_game_id != game_id or not account.is_active:
            raise PermissionError
        game = self.portal._hosted(host, game_id)
        source = source or self.sim
        world = source.worlds[game.world_id]
        scope = setup.scope
        run = source.runs.get(scope.run_id)
        if (
            not self.portal._plays(account, game)
            or game.status in {"COMPLETED", "ARCHIVED"}
            or (scope.world_id, scope.branch_id) != (game.world_id, world.canonical_branch_id)
            or world.continuation_epoch != setup.continuation_epoch
            or not run
            or run.kind is not RunKind.LIVE
            or (run.world_id, run.branch_id) != (scope.world_id, scope.branch_id)
            or run.status not in {"ACTIVE", "RUNNING", "PAUSED", "QUEUED"}
            or setup.policy != POLICY
            or setup.prompt_version != PROMPT
            or setup.rules_version != RULES_VERSION
        ):
            raise PermissionError("AI reservation is no longer current")
        return host, account, game

    def may_play(self, source: SimulationApplication, state: ControllerState) -> bool:
        # Ordinary NPCs and human stand-ins follow their existing control policy.
        owner = source.actors.get(state.owner_actor_id)
        if owner is None or owner.kind != ActorKind.AGENT:
            return True
        user = self.accounts.agent_user_id(state.owner_actor_id)
        if user is None:
            return True
        account = self.accounts.get_account(user)
        if not account or not account.agent_game_id:
            return False
        setup = Setup.model_validate(self.accounts.agent_setup(user))
        try:
            _, _, game = self.authorized(user, account.agent_game_id, setup, source)
        except (KeyError, PermissionError):
            return False
        member = game.member(user)
        return bool(
            setup.scope == state.scope
            and setup.token_hash == state.a2a_key_hash
            and game.status == "LIVE"
            and member
            and member.status == "READY"
            and member.character_id == card_id(user)
        )

    def peer(self, token: str) -> tuple[uuid.UUID, uuid.UUID, Setup]:
        if len(token) != 241 or not token.isascii():
            raise PermissionError
        user, game_id = map(uuid.UUID, token.split(".")[:2])
        raw = self.accounts.agent_setup(user)
        if not raw:
            raise PermissionError
        setup = Setup.model_validate(raw)
        if setup.provider != "A2A" or not hmac.compare_digest(
            setup.token_hash or "", digest(token)
        ):
            raise PermissionError

        def validate():
            self.hydrate()
            self.authorized(user, game_id, setup)
            card = self.repo.get_character(card_id(user))
            if card and card.entity_id:
                state = self.controller(user, setup)
                if state and state.a2a_key_hash != setup.token_hash:
                    raise PermissionError

        self.sim.read_reference(validate)
        return user, game_id, setup

    def finish(
        self, user: uuid.UUID, game_id: uuid.UUID, setup: Setup, concept: Concept | None
    ) -> dict[str, Any]:
        def bind():
            self.hydrate()
            host, account, game = self.authorized(user, game_id, setup)
            # The archive must be written as its owner. Different API processes serialize
            # creation here; the kernel then owns spawn, persona, control and retries.
            with self.repo.game_write(game_id, account.actor_id):
                self.authorized(user, game_id, setup)
                card = self.repo.get_character(card_id(user))
                if card:
                    if card.owner_user_id != user or card.world_id != game.world_id:
                        raise PermissionError
                    if (
                        concept
                        and setup.provider == "A2A"
                        and (
                            card.sheet["creation"]["concept_hash"]
                            != stable_hash(concept.model_dump())
                        )
                    ):
                        raise ValueError("this player already chose a character")
                else:
                    if not concept or any(
                        fiction(value) != value
                        for value in (concept.name, concept.backstory, concept.motive, concept.bond)
                    ):
                        raise ValueError("choose in-world character details")
                    card = self.portal.create_character(
                        account, concept.card(setup), agent_card_id=card_id(user)
                    )
            scope = setup.scope
            member = game.member(user)
            if not member or member.character_id != card.character_id or member.status != "READY":
                self.assign(game_id, host, user, card.character_id, scope)
            self.authorized(user, game_id, setup)
            if not self.controller(user, setup):
                self.controllers.handoff(
                    scope,
                    account.actor_id,
                    HandoffRequest(
                        run_id=scope.run_id,
                        expected_epoch=0,
                        mode="AUTONOMOUS",
                        max_steps=AGENT_STEP_WINDOW,
                        # Peers have their own scheduler, like directly connected
                        # seats. Keep the slower cadence of background AI workers.
                        interval_ms=setup.interval_ms,
                        idempotency_key=f"agent-start:{user}",
                        a2a_key_hash=setup.token_hash,
                    ),
                )
            return {"status": "READY", "character": sheet(card)}

        return self.sim.read_reference(bind)
