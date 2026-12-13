from __future__ import annotations

import shutil
import uuid
from contextlib import closing

import psycopg2
import pytest
from psycopg2 import sql
from psycopg2.extensions import make_dsn

from domains.tabletop.portal import PostgresPortalRepository, TabletopPortalService
from identity.repository import PLAYER_CAPABILITIES, PostgresIdentityRepository
from infra.migrate import DEFAULT_MIGRATIONS_DIR, discover, migrate
from kernel.database import transaction
from tests.unit.identity.test_agent_players import (
    agent_request,
    exercise_reservation,
    setup_game,
)

pytestmark = pytest.mark.integration


def new_world(dsn):
    world = uuid.uuid4()
    with transaction(dsn=dsn) as connection, connection.cursor() as cursor:
        cursor.execute(
            "INSERT INTO sim.worlds(id,slug,name) VALUES (%s,%s,'Harbor')",
            (str(world), "harbor-" + world.hex),
        )
    return world


def test_non_login_agent_survives_restart_and_failed_reservation(isolated_integration_stack):
    dsn = isolated_integration_stack.database_url
    repo = PostgresIdentityRepository(dsn)
    games = PostgresPortalRepository(dsn)
    world = new_world(dsn)
    service, admin, dm, game = setup_game(repo, games, world)
    request = agent_request(game)
    with (
        pytest.raises(RuntimeError, match="abort reservation"),
        games.game_write(game.game_id, dm.actor_id),
    ):
        repo.create_agent(**request)
        raise RuntimeError("abort reservation")
    assert repo.get_account(request["user_id"]) is None
    assert not repo.has_game_agents(game.game_id)
    agent = exercise_reservation(service, admin, dm, game, games)
    resumed = PostgresIdentityRepository(dsn)
    assert resumed.get_account(agent.user_id) == agent
    assert resumed.agent_setup(agent.user_id) == agent_request(game)["setup"]
    assert resumed.get_credentials(agent.username) is None
    with transaction(dsn=dsn) as connection, connection.cursor() as cursor:
        cursor.execute(
            "SELECT a.actor_kind,a.auth_subject,u.password_hash FROM sim.actors a "
            "JOIN identity.users u ON a.id=u.actor_id WHERE u.id=%s",
            (str(agent.user_id),),
        )
        assert cursor.fetchone() == ("AGENT", None, None)
        cursor.execute(
            "SELECT world_id,capability FROM sim.actor_capabilities WHERE actor_id=%s",
            (str(agent.actor_id),),
        )
        assert set(cursor.fetchall()) == {(str(world), c) for c in PLAYER_CAPABILITIES}
        cursor.execute(
            "SELECT world_id,role FROM sim.actor_roles WHERE actor_id=%s", (str(agent.actor_id),)
        )
        assert cursor.fetchall() == [(str(world), "PLAYER")]
    portal = TabletopPortalService(games, resumed)
    card = portal.create_character(
        agent, {"world_id": world, "name": "Reed"}, agent_card_id=uuid.uuid4()
    )
    assert card.owner_user_id == agent.user_id
    assert len(games.character_revisions(card.character_id, actor_id=dm.actor_id)) == 1
    service.set_world_roles(admin, dm.user_id, game.world_id, frozenset())
    with pytest.raises(PermissionError):
        resumed.create_agent(**agent_request(game))


def test_runtime_cannot_repurpose_an_agent(isolated_integration_stack):
    dsn = isolated_integration_stack.database_url
    repo, games = PostgresIdentityRepository(dsn), PostgresPortalRepository(dsn)
    world, other = new_world(dsn), new_world(dsn)
    _, admin, dm, game = setup_game(repo, games, world)
    another = TabletopPortalService(games, repo).create_game(
        dm, {"name": "Other", "world_id": world}
    )
    agent = repo.create_agent(**agent_request(game))
    target, actor = str(agent.user_id), str(agent.actor_id)
    for statement, parameters in (
        ("UPDATE identity.users SET agent_setup='{}' WHERE id=%s", (target,)),
        ("UPDATE identity.users SET password_hash=repeat('a',64) WHERE id=%s", (target,)),
        ("UPDATE identity.users SET agent_game_id=NULL WHERE id=%s", (target,)),
        ("UPDATE identity.users SET password_hash=NULL WHERE id=%s", (str(dm.user_id),)),
        (
            "INSERT INTO identity.sessions(user_id,token_hash,expires_at) "
            "VALUES (%s,repeat('1',64),now()+interval '1 day')",
            (target,),
        ),
        ("INSERT INTO identity.global_roles(user_id,role) VALUES (%s,'ADMIN')", (target,)),
        (
            "INSERT INTO identity.world_roles(world_id,user_id,role) VALUES (%s,%s,'PLAYER')",
            (str(other), target),
        ),
        (
            "INSERT INTO identity.world_roles(world_id,user_id,role) VALUES (%s,%s,'DM')",
            (str(world), target),
        ),
        ("UPDATE sim.actors SET actor_kind='HUMAN' WHERE id=%s", (actor,)),
        (
            "INSERT INTO sim.actor_roles(world_id,actor_id,role) VALUES (%s,%s,'GM')",
            (str(world), actor),
        ),
        (
            "INSERT INTO sim.actor_capabilities(world_id,actor_id,capability) "
            "VALUES (%s,%s,'mind.write.all')",
            (str(world), actor),
        ),
        (
            "INSERT INTO tabletop.game_members(game_id,user_id) VALUES (%s,%s)",
            (str(another.game_id), target),
        ),
        (
            "INSERT INTO tabletop.characters(owner_user_id,world_id,name,species,class_name) "
            "VALUES (%s,%s,'Reed','Elf','Bard')",
            (target, str(other)),
        ),
    ):
        with (
            pytest.raises(psycopg2.errors.CheckViolation),
            transaction(dsn=dsn, actor_id=admin.actor_id) as connection,
            connection.cursor() as cursor,
        ):
            cursor.execute(statement, parameters)
    with transaction(dsn=dsn, actor_id=dm.actor_id) as connection, connection.cursor() as cursor:
        cursor.execute(
            "INSERT INTO tabletop.game_members(game_id,user_id,status) VALUES (%s,%s,'JOINED')",
            (str(game.game_id), target),
        )
        cursor.execute("SELECT identity.manages_agent_game(%s)", (str(game.game_id),))
        assert cursor.fetchone() == (True,)
    assert repo.get_account(agent.user_id) == agent


def test_039_preserves_existing_passwords_and_games_on_upgrade(integration_stack, tmp_path):
    name = "ttdm_agent_upgrade_" + uuid.uuid4().hex
    owner = make_dsn(integration_stack.admin_url, dbname=name)
    runtime = make_dsn(integration_stack.database_url, dbname=name)
    migrations = discover(DEFAULT_MIGRATIONS_DIR)
    prior = tmp_path / "prior"
    prior.mkdir()
    for item in migrations[:38]:
        shutil.copy2(item.path, prior)
    with closing(psycopg2.connect(integration_stack.admin_url)) as maintenance:
        maintenance.autocommit = True
        with maintenance.cursor() as cursor:
            cursor.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
        try:
            assert migrate(owner, prior) == 38
            repo, games = PostgresIdentityRepository(runtime), PostgresPortalRepository(runtime)
            service, _, dm, game = setup_game(repo, games, new_world(runtime))
            shutil.copy2(migrations[38].path, prior)
            assert migrate(owner, prior) == 1 and migrate(owner, prior) == 0
            assert games.get_game(game.game_id) == game
            signed_in, _ = service.login(dm.username, "Test-Host-Only-2026!")
            assert signed_in.user_id == dm.user_id and signed_in.password_change_required
            assert signed_in.agent_game_id is None and repo.agent_setup(dm.user_id) is None
            agent = repo.create_agent(**agent_request(game))
            assert repo.get_credentials(agent.username) is None
        finally:
            with maintenance.cursor() as cursor:
                cursor.execute(
                    sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(name))
                )
