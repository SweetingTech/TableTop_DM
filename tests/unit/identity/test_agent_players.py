from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import pytest

from domains.tabletop.portal import InMemoryPortalRepository, TabletopPortalService
from identity.models import UserProfile
from identity.repository import InMemoryIdentityRepository
from identity.service import AuthenticationError, IdentityService

pytestmark = pytest.mark.unit


def setup_game(repo, games, world):
    service = IdentityService(repo)
    admin, _ = service.login("admin", "admin123")
    dm = service.create_user(
        admin,
        username="table.host",
        temporary_password="Test-Host-Only-2026!",
        profile=UserProfile(display_name="Table host"),
    )
    dm = service.set_world_roles(admin, dm.user_id, world, frozenset({"DM"}))
    portal = TabletopPortalService(games, repo)
    game = portal.create_game(dm, {"name": "The crossing", "world_id": world})
    return service, admin, dm, game


def agent_request(game, **changes):
    return {
        "user_id": uuid.uuid4(),
        "game_id": game.game_id,
        "world_id": game.world_id,
        "actor_user_id": game.host_user_id,
        "display_name": "Mira",
        "setup": {"seed": 84, "private": {"digest": "credential-digest"}},
        **changes,
    }


def check_isolation(service, admin, game, agent):
    repo = service.repository
    assert agent.agent_game_id == game.game_id and not agent.is_admin
    assert agent.roles_for(game.world_id) == {"PLAYER"}
    assert agent.roles_for(uuid.uuid4()) == frozenset()
    assert repo.get_account(agent.user_id) == agent
    assert agent not in service.list_users(admin)
    assert repo.has_game_agents(game.game_id) and not repo.has_game_agents(uuid.uuid4())
    assert repo.agent_setup(admin.user_id) is None
    assert "credential-digest" not in str(repo.audit_entries())
    assert "credential-digest" not in agent.model_dump_json()
    assert repo.get_credentials(agent.username.upper()) is None
    with pytest.raises(AuthenticationError):
        service.login(agent.username, "anything")
    with pytest.raises(PermissionError):
        repo.create_session(
            agent.user_id,
            "1" * 64,
            datetime.now(UTC) + timedelta(hours=1),
            user_agent=None,
            remote_address=None,
        )
    with pytest.raises(PermissionError):
        service.reset_password(admin, agent.user_id, "Another-Secure-Password-2026!")
    with pytest.raises(PermissionError):
        service.update_user(admin, agent.user_id, username="borrowed")
    with pytest.raises(PermissionError):
        service.set_global_roles(admin, agent.user_id, frozenset({"ADMIN"}))
    with pytest.raises(PermissionError):
        service.set_world_roles(admin, agent.user_id, game.world_id, frozenset({"DM"}))
    with pytest.raises(PermissionError):
        service.delete_user(admin, agent.user_id)
    assert repo.get_account(agent.user_id) == agent


def exercise_reservation(service, admin, dm, game, games):
    repo = service.repository
    request = agent_request(game)
    with games.game_write(game.game_id, dm.actor_id):
        agent = repo.create_agent(**request)
    request["setup"]["private"]["digest"] = "caller-change"
    data = repo.agent_setup(agent.user_id)
    assert data["private"]["digest"] == "credential-digest"
    data["private"]["digest"] = "copy-change"
    with games.game_write(game.game_id, dm.actor_id):
        assert agent == repo.create_agent(**{**request, "setup": {"seed": 102}})
    assert repo.agent_setup(agent.user_id) == agent_request(game)["setup"]
    with pytest.raises(ValueError):
        repo.create_agent(**{**request, "display_name": "Replacement"})
    with pytest.raises(ValueError):
        repo.create_agent(**{**request, "user_id": dm.user_id})
    with pytest.raises(PermissionError):
        repo.create_agent(**agent_request(game, world_id=uuid.uuid4()))
    with pytest.raises(PermissionError):
        repo.create_agent(**agent_request(game, actor_user_id=agent.user_id))
    check_isolation(service, admin, game, agent)
    return agent


def test_agent_private_setup_identity_and_revocation():
    repo = InMemoryIdentityRepository()
    games = InMemoryPortalRepository()
    service, admin, dm, game = setup_game(repo, games, uuid.uuid4())
    first = exercise_reservation(service, admin, dm, game, games)
    second = repo.create_agent(**agent_request(game))
    assert first.actor_id != second.actor_id and first.user_id != second.user_id
    service.set_world_roles(admin, dm.user_id, game.world_id, frozenset({"PLAYER"}))
    with pytest.raises(PermissionError):
        repo.create_agent(**agent_request(game))
    with pytest.raises(PermissionError):
        repo.create_agent(**agent_request(game, user_id=first.user_id))


def test_creation_requires_known_game_and_valid_private_setup():
    repo = InMemoryIdentityRepository()
    games = InMemoryPortalRepository()
    _, _, _, game = setup_game(repo, games, uuid.uuid4())
    with pytest.raises(PermissionError):
        repo.create_agent(**agent_request(game, game_id=uuid.uuid4()))
    for invalid in (None, [], {"value": float("nan")}):
        request = agent_request(game, setup=invalid)
        with pytest.raises(ValueError):
            repo.create_agent(**request)
        assert repo.get_account(request["user_id"]) is None
    assert not repo.has_game_agents(game.game_id)


def test_agent_creation_requires_current_accepted_co_dm():
    repo = InMemoryIdentityRepository()
    games = InMemoryPortalRepository()
    service, admin, dm, game = setup_game(repo, games, uuid.uuid4())
    peer = service.create_user(
        admin,
        username="table.assistant",
        temporary_password="Test-Peer-Only-2026!",
        profile=UserProfile(display_name="Assistant"),
    )
    peer = service.set_world_roles(admin, peer.user_id, game.world_id, frozenset({"DM"}))
    request = agent_request(game, actor_user_id=peer.user_id)
    portal = TabletopPortalService(games, repo)
    portal.set_member(dm, game.game_id, {"user_id": peer.user_id, "membership_role": "CO_DM"})
    with pytest.raises(PermissionError):
        repo.create_agent(**request)
    portal.answer_invitation(
        peer, game.game_id, accept=True, membership_role="CO_DM", character_id=None
    )
    assert repo.create_agent(**request).agent_game_id == game.game_id
    service.update_user(admin, peer.user_id, is_active=False)
    with pytest.raises(PermissionError):
        repo.create_agent(**request)
