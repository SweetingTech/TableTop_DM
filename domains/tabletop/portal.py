# ruff: noqa: E501 -- SQL statements retain one-to-one column/value alignment.
from __future__ import annotations

import random
import threading
import uuid
from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager, contextmanager
from datetime import UTC, datetime
from typing import Any, Protocol

import psycopg2.extras
from pydantic import BaseModel, ConfigDict, Field, computed_field

from domains.tabletop.character_history import CharacterCardContent, CharacterCardRevision
from domains.tabletop.character_identity import IDENTITY_SHEET_KEY, CharacterIdentity
from identity.models import UserAccount
from identity.repository import IdentityRepository, InMemoryIdentityRepository
from identity.service import IdentityService
from kernel.database import transaction, unit_of_work

ABILITIES = ("strength", "dexterity", "constitution", "intelligence", "wisdom", "charisma")
CLASSES = (
    "Barbarian",
    "Bard",
    "Cleric",
    "Druid",
    "Fighter",
    "Monk",
    "Paladin",
    "Ranger",
    "Rogue",
    "Sorcerer",
    "Warlock",
    "Wizard",
)
SPECIES = ("Dragonborn", "Dwarf", "Elf", "Gnome", "Goliath", "Halfling", "Human", "Orc", "Tiefling")
BACKGROUNDS = (
    "Acolyte",
    "Artisan",
    "Charlatan",
    "Criminal",
    "Entertainer",
    "Farmer",
    "Guard",
    "Guide",
    "Hermit",
    "Merchant",
    "Noble",
    "Sage",
    "Sailor",
    "Scribe",
    "Soldier",
    "Wayfarer",
)


class CharacterRecord(BaseModel):
    model_config = ConfigDict(frozen=True)

    character_id: uuid.UUID
    owner_user_id: uuid.UUID
    world_id: uuid.UUID | None = None
    entity_id: uuid.UUID | None = None
    name: str
    species: str
    class_name: str
    background: str
    level: int
    status: str
    current_hit_points: int
    maximum_hit_points: int
    armor_class: int
    speed: int
    ability_scores: dict[str, int]
    sheet: dict[str, Any] = Field(default_factory=dict)
    authored_identity: CharacterIdentity = Field(default_factory=CharacterIdentity)
    creation_method: str
    source_filename: str | None = None
    created_at: datetime
    updated_at: datetime

    @computed_field  # type: ignore[prop-decorator]
    @property
    def card_version(self) -> str:
        """Content identity, independent of ownership, wounds, timestamps, and runtime binding."""
        return CharacterCardContent.from_record(self).content_hash


class GameMember(BaseModel):
    model_config = ConfigDict(frozen=True)

    user_id: uuid.UUID
    username: str
    display_name: str
    character_id: uuid.UUID | None = None
    character_name: str | None = None
    membership_role: str
    status: str
    joined_at: datetime | None = None

    @property
    def accepted(self) -> bool:
        return self.status in {"JOINED", "READY"}

    @property
    def reserves_place(self) -> bool:
        return self.membership_role == "PLAYER" and (self.accepted or self.status == "INVITED")


class HostedGame(BaseModel):
    model_config = ConfigDict(frozen=True)

    game_id: uuid.UUID
    world_id: uuid.UUID
    host_user_id: uuid.UUID
    name: str
    description: str
    status: str
    max_players: int
    safety_notes: str
    house_rules: str
    members: tuple[GameMember, ...] = ()
    created_at: datetime
    updated_at: datetime

    def member(self, user_id: uuid.UUID) -> GameMember | None:
        return next((row for row in self.members if row.user_id == user_id), None)

    def check_capacity(self, candidate: GameMember | None = None) -> None:
        if candidate is not None and not candidate.reserves_place:
            return  # Allow an overbooked legacy table to release a seat.
        if not 1 <= self.max_players <= 20:
            raise ValueError("player limit must be between 1 and 20")
        occupied = sum(
            row.reserves_place
            for row in self.members
            if candidate is None or row.user_id != candidate.user_id
        )
        if occupied + int(bool(candidate and candidate.reserves_place)) > self.max_players:
            raise ValueError("game is full, including pending player invitations")


class HostedSession(BaseModel):
    model_config = ConfigDict(frozen=True)

    session_id: uuid.UUID
    game_id: uuid.UUID
    title: str
    scheduled_for: datetime | None = None
    status: str
    public_notes: str
    dm_notes: str | None = None
    started_at: datetime | None = None
    ended_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class PortalRepository(Protocol):
    def game_write(
        self, game_id: uuid.UUID, actor_id: uuid.UUID
    ) -> AbstractContextManager[None]: ...
    def list_characters(
        self, *, owner_user_id: uuid.UUID | None = None
    ) -> tuple[CharacterRecord, ...]: ...
    def get_character(self, character_id: uuid.UUID) -> CharacterRecord | None: ...
    def save_character(
        self, character: CharacterRecord, *, actor_id: uuid.UUID | None = None
    ) -> CharacterRecord: ...
    def associate_character(
        self,
        character_id: uuid.UUID,
        world_id: uuid.UUID,
        entity_id: uuid.UUID,
        *,
        actor_id: uuid.UUID,
        source_owner_id: uuid.UUID | None = None,
    ) -> CharacterRecord: ...
    def character_revisions(
        self, character_id: uuid.UUID, *, actor_id: uuid.UUID
    ) -> tuple[CharacterCardRevision, ...]: ...
    def delete_character(
        self, character_id: uuid.UUID, *, actor_id: uuid.UUID | None = None
    ) -> None: ...
    def list_games(self) -> tuple[HostedGame, ...]: ...
    def get_game(self, game_id: uuid.UUID) -> HostedGame | None: ...
    def save_game(self, game: HostedGame) -> HostedGame: ...
    def delete_game(self, game_id: uuid.UUID) -> None: ...
    def set_member(self, game_id: uuid.UUID, member: GameMember) -> None: ...
    def remove_member(self, game_id: uuid.UUID, user_id: uuid.UUID) -> None: ...
    def list_sessions(self, game_id: uuid.UUID) -> tuple[HostedSession, ...]: ...
    def save_session(self, session: HostedSession, *, update: bool) -> HostedSession: ...


class InMemoryPortalRepository:
    def __init__(self) -> None:
        self.characters: dict[uuid.UUID, CharacterRecord] = {}
        self.revisions: dict[uuid.UUID, list[CharacterCardRevision]] = {}
        self._card_lock = threading.RLock()
        self._game_lock = threading.RLock()
        self.protected_characters: set[uuid.UUID] = set()
        self.games: dict[uuid.UUID, HostedGame] = {}
        self.sessions: dict[uuid.UUID, HostedSession] = {}

    def list_characters(
        self, *, owner_user_id: uuid.UUID | None = None
    ) -> tuple[CharacterRecord, ...]:
        rows = self.characters.values()
        return tuple(
            row.model_copy(deep=True)
            for row in rows
            if owner_user_id is None or row.owner_user_id == owner_user_id
        )

    def get_character(self, character_id: uuid.UUID) -> CharacterRecord | None:
        row = self.characters.get(character_id)
        return row.model_copy(deep=True) if row else None

    def associate_character(
        self, character_id, world_id, entity_id, *, actor_id, source_owner_id=None
    ):
        with self._card_lock:
            character = self.get_character(character_id)
            if character is None:
                raise KeyError(character_id)
            if (
                source_owner_id is not None
                and character.owner_user_id != source_owner_id
                and character.world_id != world_id
            ):
                raise PermissionError("character owner or existing world assignment required")
            if character.world_id not in {None, world_id} or character.entity_id not in {
                None,
                entity_id,
            }:
                raise ValueError("character is already associated with another world or body")
            if any(
                row.world_id == world_id
                and row.entity_id == entity_id
                and row.character_id != character_id
                for row in self.characters.values()
            ):
                raise ValueError("body already represents another character card")
            if (character.world_id, character.entity_id) == (world_id, entity_id):
                return character
            return self.save_character(
                character.model_copy(
                    update={
                        "world_id": world_id,
                        "entity_id": entity_id,
                        "updated_at": datetime.now(UTC),
                    }
                ),
                actor_id=actor_id,
            )

    def save_character(
        self, character: CharacterRecord, *, actor_id: uuid.UUID | None = None
    ) -> CharacterRecord:
        with self._card_lock:
            content = CharacterCardContent.from_record(character)
            revisions = self.revisions.setdefault(character.character_id, [])
            if not revisions or revisions[-1].card_version != content.content_hash:
                revisions.append(
                    CharacterCardRevision(
                        revision_id=uuid.uuid4(),
                        character_id=character.character_id,
                        revision_number=len(revisions) + 1,
                        content=content.model_copy(deep=True),
                        recorded_at=datetime.now(UTC),
                    )
                )
            self.characters[character.character_id] = character.model_copy(deep=True)
        return character

    def character_revisions(
        self, character_id: uuid.UUID, *, actor_id: uuid.UUID
    ) -> tuple[CharacterCardRevision, ...]:
        return tuple(row.model_copy(deep=True) for row in self.revisions.get(character_id, ()))

    def delete_character(
        self, character_id: uuid.UUID, *, actor_id: uuid.UUID | None = None
    ) -> None:
        if character_id in self.protected_characters:
            raise ValueError("bound character history is retained; retire the character instead")
        if character_id not in self.characters:
            raise KeyError(character_id)
        del self.characters[character_id]
        self.revisions.pop(character_id, None)

    @contextmanager
    def game_write(self, game_id: uuid.UUID, actor_id: uuid.UUID) -> Iterator[None]:
        with self._game_lock:
            if game_id not in self.games:
                raise KeyError(game_id)
            yield

    def list_games(self) -> tuple[HostedGame, ...]:
        with self._game_lock:
            return tuple(self.games.values())

    def get_game(self, game_id: uuid.UUID) -> HostedGame | None:
        with self._game_lock:
            return self.games.get(game_id)

    def save_game(self, game: HostedGame) -> HostedGame:
        with self._game_lock:
            self.games[game.game_id] = game
        return game

    def delete_game(self, game_id: uuid.UUID) -> None:
        if game_id not in self.games:
            raise KeyError(game_id)
        del self.games[game_id]
        self.sessions = {key: row for key, row in self.sessions.items() if row.game_id != game_id}

    def set_member(self, game_id: uuid.UUID, member: GameMember) -> None:
        with self._game_lock:
            game = self.games[game_id]
            game.check_capacity(member)
            members = {row.user_id: row for row in game.members}
            members[member.user_id] = member
            self.games[game_id] = game.model_copy(
                update={"members": tuple(members.values()), "updated_at": datetime.now(UTC)}
            )

    def remove_member(self, game_id: uuid.UUID, user_id: uuid.UUID) -> None:
        game = self.games.get(game_id)
        if game is None:
            raise KeyError(game_id)
        self.games[game_id] = game.model_copy(
            update={
                "members": tuple(row for row in game.members if row.user_id != user_id),
                "updated_at": datetime.now().astimezone(),
            }
        )

    def list_sessions(self, game_id: uuid.UUID) -> tuple[HostedSession, ...]:
        with self._game_lock:
            return tuple(row for row in self.sessions.values() if row.game_id == game_id)

    def save_session(self, session: HostedSession, *, update: bool) -> HostedSession:
        with self._game_lock:
            previous = self.sessions.get(session.session_id)
            if update != bool(previous) or previous and previous.game_id != session.game_id:
                raise KeyError(session.session_id)
            self.sessions[session.session_id] = session
        return session


class PostgresPortalRepository:
    def __init__(self, dsn: str) -> None:
        self._dsn = dsn

    @contextmanager
    def game_write(self, game_id: uuid.UUID, actor_id: uuid.UUID) -> Iterator[None]:
        with unit_of_work(actor_id=actor_id, dsn=self._dsn) as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT id FROM tabletop.games WHERE id=%s FOR UPDATE", (str(game_id),)
                )
                if cursor.fetchone() is None:
                    raise KeyError(game_id)
            yield

    def list_characters(
        self, *, owner_user_id: uuid.UUID | None = None
    ) -> tuple[CharacterRecord, ...]:
        statement = "SELECT * FROM tabletop.characters"
        parameters: tuple[Any, ...] = ()
        if owner_user_id:
            statement += " WHERE owner_user_id=%s"
            parameters = (str(owner_user_id),)
        statement += " ORDER BY updated_at DESC, name"
        with transaction(dsn=self._dsn) as connection:
            with connection.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cursor:
                cursor.execute(statement, parameters)
                return tuple(self._character(dict(row)) for row in cursor.fetchall())

    def get_character(self, character_id: uuid.UUID) -> CharacterRecord | None:
        with transaction(dsn=self._dsn) as connection:
            with connection.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cursor:
                cursor.execute(
                    "SELECT * FROM tabletop.characters WHERE id=%s", (str(character_id),)
                )
                row = cursor.fetchone()
                return self._character(dict(row)) if row else None

    def associate_character(
        self, character_id, world_id, entity_id, *, actor_id, source_owner_id=None
    ):
        with transaction(actor_id=actor_id, dsn=self._dsn) as connection:
            with connection.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cursor:
                cursor.execute(
                    "SELECT pg_advisory_xact_lock(hashtextextended(%s,0))",
                    (f"character-body:{world_id}:{entity_id}",),
                )
                cursor.execute(
                    "SELECT * FROM tabletop.characters WHERE id=%s FOR UPDATE", (str(character_id),)
                )
                row = cursor.fetchone()
                if row is None:
                    raise KeyError(character_id)
                character = self._character(dict(row))
                if (
                    source_owner_id is not None
                    and character.owner_user_id != source_owner_id
                    and character.world_id != world_id
                ):
                    raise PermissionError("character owner or existing world assignment required")
                if character.world_id not in {None, world_id} or character.entity_id not in {
                    None,
                    entity_id,
                }:
                    raise ValueError("character is already associated with another world or body")
                cursor.execute(
                    "SELECT 1 FROM tabletop.characters WHERE world_id=%s AND entity_id=%s AND id<>%s LIMIT 1",
                    (str(world_id), str(entity_id), str(character_id)),
                )
                if cursor.fetchone() is not None:
                    raise ValueError("body already represents another character card")
                if (character.world_id, character.entity_id) == (world_id, entity_id):
                    return character
                cursor.execute(
                    "UPDATE tabletop.characters SET world_id=%s,entity_id=%s,updated_at=now() WHERE id=%s RETURNING *",
                    (str(world_id), str(entity_id), str(character_id)),
                )
                updated = cursor.fetchone()
                if updated is None:
                    raise RuntimeError("character association was not returned")
                return self._character(dict(updated))

    def save_character(
        self, character: CharacterRecord, *, actor_id: uuid.UUID | None = None
    ) -> CharacterRecord:
        with transaction(actor_id=actor_id, dsn=self._dsn) as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    INSERT INTO tabletop.characters(
                      id,owner_user_id,world_id,entity_id,name,species,class_name,background,level,
                      status,current_hit_points,maximum_hit_points,armor_class,speed,ability_scores,
                      sheet,creation_method,source_filename,created_at,updated_at)
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb,%s::jsonb,%s,%s,%s,%s)
                    ON CONFLICT (id) DO UPDATE SET world_id=excluded.world_id,entity_id=excluded.entity_id,
                      name=excluded.name,species=excluded.species,class_name=excluded.class_name,
                      background=excluded.background,level=excluded.level,status=excluded.status,
                      current_hit_points=excluded.current_hit_points,maximum_hit_points=excluded.maximum_hit_points,
                      armor_class=excluded.armor_class,speed=excluded.speed,ability_scores=excluded.ability_scores,
                      sheet=excluded.sheet,source_filename=excluded.source_filename,updated_at=excluded.updated_at
                    """,
                    (
                        str(character.character_id),
                        str(character.owner_user_id),
                        str(character.world_id) if character.world_id else None,
                        str(character.entity_id) if character.entity_id else None,
                        character.name,
                        character.species,
                        character.class_name,
                        character.background,
                        character.level,
                        character.status,
                        character.current_hit_points,
                        character.maximum_hit_points,
                        character.armor_class,
                        character.speed,
                        psycopg2.extras.Json(character.ability_scores),
                        psycopg2.extras.Json(
                            {
                                **character.sheet,
                                IDENTITY_SHEET_KEY: character.authored_identity.model_dump(
                                    mode="json"
                                ),
                            }
                        ),
                        character.creation_method,
                        character.source_filename,
                        character.created_at,
                        character.updated_at,
                    ),
                )
        return character

    def character_revisions(
        self, character_id: uuid.UUID, *, actor_id: uuid.UUID
    ) -> tuple[CharacterCardRevision, ...]:
        with transaction(actor_id=actor_id, dsn=self._dsn) as connection:
            with connection.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cursor:
                cursor.execute(
                    "SELECT * FROM tabletop.character_card_revisions WHERE character_id=%s ORDER BY revision_number",
                    (str(character_id),),
                )
                return tuple(
                    CharacterCardRevision.model_validate(dict(row)) for row in cursor.fetchall()
                )

    def delete_character(
        self, character_id: uuid.UUID, *, actor_id: uuid.UUID | None = None
    ) -> None:
        with transaction(actor_id=actor_id, dsn=self._dsn) as connection:
            with connection.cursor() as cursor:
                try:
                    cursor.execute(
                        "DELETE FROM tabletop.characters WHERE id=%s", (str(character_id),)
                    )
                except psycopg2.errors.ForeignKeyViolation:
                    raise ValueError(
                        "bound character history is retained; retire the character instead"
                    ) from None
                if cursor.rowcount != 1:
                    raise KeyError(character_id)

    def list_games(self) -> tuple[HostedGame, ...]:
        with transaction(dsn=self._dsn) as connection:
            with connection.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cursor:
                cursor.execute("SELECT * FROM tabletop.games ORDER BY updated_at DESC, name")
                rows = tuple(dict(row) for row in cursor.fetchall())
        return tuple(self._game(row, self._members(uuid.UUID(str(row["id"])))) for row in rows)

    def get_game(self, game_id: uuid.UUID) -> HostedGame | None:
        with transaction(dsn=self._dsn) as connection:
            with connection.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cursor:
                cursor.execute("SELECT * FROM tabletop.games WHERE id=%s", (str(game_id),))
                row = cursor.fetchone()
        return self._game(dict(row), self._members(game_id)) if row else None

    def save_game(self, game: HostedGame) -> HostedGame:
        with transaction(dsn=self._dsn) as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    INSERT INTO tabletop.games(id,world_id,host_user_id,name,description,status,max_players,safety_notes,house_rules,created_at,updated_at)
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                    ON CONFLICT (id) DO UPDATE SET name=excluded.name,description=excluded.description,
                      status=excluded.status,max_players=excluded.max_players,safety_notes=excluded.safety_notes,
                      house_rules=excluded.house_rules,updated_at=excluded.updated_at
                    """,
                    (
                        str(game.game_id),
                        str(game.world_id),
                        str(game.host_user_id),
                        game.name,
                        game.description,
                        game.status,
                        game.max_players,
                        game.safety_notes,
                        game.house_rules,
                        game.created_at,
                        game.updated_at,
                    ),
                )
        return game

    def delete_game(self, game_id: uuid.UUID) -> None:
        with transaction(dsn=self._dsn) as connection:
            with connection.cursor() as cursor:
                cursor.execute("DELETE FROM tabletop.games WHERE id=%s", (str(game_id),))
                if cursor.rowcount != 1:
                    raise KeyError(game_id)

    def set_member(self, game_id: uuid.UUID, member: GameMember) -> None:
        with transaction(dsn=self._dsn) as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT max_players FROM tabletop.games WHERE id=%s FOR UPDATE", (str(game_id),)
                )
                game = cursor.fetchone()
                if game is None:
                    raise KeyError(game_id)
                # Read after locking, on this connection, to see the last seat's commit.
                if member.reserves_place:
                    cursor.execute(
                        "SELECT count(*) FROM tabletop.game_members WHERE game_id=%s "
                        "AND user_id<>%s AND membership_role='PLAYER' AND status IN ('INVITED','JOINED','READY')",
                        (str(game_id), str(member.user_id)),
                    )
                    occupied = cursor.fetchone()
                    if occupied is None or occupied[0] >= game[0]:
                        raise ValueError("game is full, including pending player invitations")
                cursor.execute(
                    """
                    INSERT INTO tabletop.game_members(game_id,user_id,character_id,membership_role,status,joined_at)
                    VALUES (%s,%s,%s,%s,%s,%s)
                    ON CONFLICT (game_id,user_id) DO UPDATE SET character_id=excluded.character_id,
                      membership_role=excluded.membership_role,status=excluded.status,joined_at=excluded.joined_at,updated_at=now()
                    """,
                    (
                        str(game_id),
                        str(member.user_id),
                        str(member.character_id) if member.character_id else None,
                        member.membership_role,
                        member.status,
                        member.joined_at,
                    ),
                )

    def remove_member(self, game_id: uuid.UUID, user_id: uuid.UUID) -> None:
        with transaction(dsn=self._dsn) as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    "DELETE FROM tabletop.game_members WHERE game_id=%s AND user_id=%s",
                    (str(game_id), str(user_id)),
                )

    def list_sessions(self, game_id: uuid.UUID) -> tuple[HostedSession, ...]:
        with transaction(dsn=self._dsn) as connection:
            with connection.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cursor:
                cursor.execute(
                    "SELECT * FROM tabletop.game_sessions WHERE game_id=%s ORDER BY created_at DESC",
                    (str(game_id),),
                )
                return tuple(self._session(dict(row)) for row in cursor.fetchall())

    def save_session(self, session: HostedSession, *, update: bool) -> HostedSession:
        with transaction(dsn=self._dsn) as connection:
            with connection.cursor() as cursor:
                if update:
                    cursor.execute(
                        "UPDATE tabletop.game_sessions SET title=%s,scheduled_for=%s,status=%s,"
                        "public_notes=%s,dm_notes=%s,started_at=%s,ended_at=%s,updated_at=%s "
                        "WHERE game_id=%s AND id=%s",
                        (
                            session.title,
                            session.scheduled_for,
                            session.status,
                            session.public_notes,
                            session.dm_notes or "",
                            session.started_at,
                            session.ended_at,
                            session.updated_at,
                            str(session.game_id),
                            str(session.session_id),
                        ),
                    )
                    if cursor.rowcount != 1:
                        raise KeyError(session.session_id)
                    return session
                cursor.execute(
                    """
                    INSERT INTO tabletop.game_sessions(id,game_id,title,scheduled_for,status,public_notes,dm_notes,started_at,ended_at,created_at,updated_at)
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                    """,
                    (
                        str(session.session_id),
                        str(session.game_id),
                        session.title,
                        session.scheduled_for,
                        session.status,
                        session.public_notes,
                        session.dm_notes or "",
                        session.started_at,
                        session.ended_at,
                        session.created_at,
                        session.updated_at,
                    ),
                )
        return session

    def _members(self, game_id: uuid.UUID) -> tuple[GameMember, ...]:
        with transaction(dsn=self._dsn) as connection:
            with connection.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cursor:
                cursor.execute(
                    """
                    SELECT m.*, u.username, p.display_name, c.name AS character_name
                    FROM tabletop.game_members m JOIN identity.users u ON u.id=m.user_id
                    JOIN identity.user_profiles p ON p.user_id=u.id
                    LEFT JOIN tabletop.characters c ON c.id=m.character_id
                    WHERE m.game_id=%s ORDER BY m.membership_role, p.display_name
                    """,
                    (str(game_id),),
                )
                return tuple(
                    GameMember(
                        user_id=uuid.UUID(str(row["user_id"])),
                        username=str(row["username"]),
                        display_name=str(row["display_name"]),
                        character_id=uuid.UUID(str(row["character_id"]))
                        if row["character_id"]
                        else None,
                        character_name=row["character_name"],
                        membership_role=str(row["membership_role"]),
                        status=str(row["status"]),
                        joined_at=row["joined_at"],
                    )
                    for row in cursor.fetchall()
                )

    @staticmethod
    def _character(row: dict[str, Any]) -> CharacterRecord:
        sheet = dict(row["sheet"])
        identity = CharacterIdentity.model_validate(sheet.pop(IDENTITY_SHEET_KEY, {}))
        return CharacterRecord(
            character_id=uuid.UUID(str(row["id"])),
            owner_user_id=uuid.UUID(str(row["owner_user_id"])),
            world_id=uuid.UUID(str(row["world_id"])) if row["world_id"] else None,
            entity_id=uuid.UUID(str(row["entity_id"])) if row["entity_id"] else None,
            name=str(row["name"]),
            species=str(row["species"]),
            class_name=str(row["class_name"]),
            background=str(row["background"]),
            level=int(row["level"]),
            status=str(row["status"]),
            current_hit_points=int(row["current_hit_points"]),
            maximum_hit_points=int(row["maximum_hit_points"]),
            armor_class=int(row["armor_class"]),
            speed=int(row["speed"]),
            ability_scores=dict(row["ability_scores"]),
            sheet=sheet,
            authored_identity=identity,
            creation_method=str(row["creation_method"]),
            source_filename=row["source_filename"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    @staticmethod
    def _game(row: dict[str, Any], members: tuple[GameMember, ...]) -> HostedGame:
        return HostedGame(
            game_id=uuid.UUID(str(row["id"])),
            world_id=uuid.UUID(str(row["world_id"])),
            host_user_id=uuid.UUID(str(row["host_user_id"])),
            name=str(row["name"]),
            description=str(row["description"]),
            status=str(row["status"]),
            max_players=int(row["max_players"]),
            safety_notes=str(row["safety_notes"]),
            house_rules=str(row["house_rules"]),
            members=members,
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    @staticmethod
    def _session(row: dict[str, Any]) -> HostedSession:
        return HostedSession(
            session_id=uuid.UUID(str(row["id"])),
            game_id=uuid.UUID(str(row["game_id"])),
            title=str(row["title"]),
            scheduled_for=row["scheduled_for"],
            status=str(row["status"]),
            public_notes=str(row["public_notes"]),
            dm_notes=str(row["dm_notes"]),
            started_at=row["started_at"],
            ended_at=row["ended_at"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )


class TabletopPortalService:
    def __init__(self, repository: PortalRepository, identities: IdentityRepository) -> None:
        self.repository = repository
        self.identities = identities
        if isinstance(identities, InMemoryIdentityRepository):
            identities.bind_agent_games(repository.get_game)

    def list_characters(self, actor: UserAccount) -> tuple[CharacterRecord, ...]:
        self._require_player(actor)
        return self.repository.list_characters(
            owner_user_id=None if actor.is_admin else actor.user_id
        )

    def assignable_characters(
        self, actor: UserAccount, game_id: uuid.UUID, user_id: uuid.UUID
    ) -> tuple[CharacterRecord, ...]:
        game = self._hosted(actor, game_id)
        IdentityService.require_world_role(actor, game.world_id, "DM")
        account = self.identities.get_account(user_id)
        if account is None or not account.is_active:
            raise KeyError(user_id)
        if account.agent_game_id:
            raise PermissionError("use the AI player roster")
        if "PLAYER" not in account.roles_for(game.world_id):
            raise PermissionError("current world role required")
        return tuple(
            character
            for character in self.repository.list_characters(owner_user_id=user_id)
            if character.world_id in {None, game.world_id}
        )

    def create_character(
        self, actor: UserAccount, payload: dict[str, Any], *, agent_card_id: uuid.UUID | None = None
    ) -> CharacterRecord:
        self._require_player(actor)
        if (agent_card_id is not None) != (actor.agent_game_id is not None):
            raise PermissionError("agent characters require a reserved seat")
        if agent_card_id is not None and (
            not payload.get("world_id")
            or "PLAYER" not in actor.roles_for(uuid.UUID(str(payload["world_id"])))
        ):
            raise PermissionError("AI player belongs to a different world")
        method = str(payload.get("creation_method", "BUILT")).upper()
        seed = int(payload.get("seed", random.SystemRandom().randrange(1, 2**31)))
        generated = self._generated(seed) if method == "GENERATED" else {}
        values = {**generated, **payload}
        scores = self._scores(values.get("ability_scores", {}))
        maximum = int(values.get("maximum_hit_points", 10))
        current = int(values.get("current_hit_points", maximum))
        now = datetime.now().astimezone()
        character = CharacterRecord(
            character_id=agent_card_id or uuid.uuid4(),
            owner_user_id=actor.user_id,
            world_id=uuid.UUID(str(values["world_id"])) if values.get("world_id") else None,
            name=str(values.get("name") or generated.get("name") or "Unnamed Adventurer").strip(),
            species=str(values.get("species", "Human")),
            class_name=str(values.get("class_name", "Fighter")),
            background=str(values.get("background", "Adventurer")),
            level=int(values.get("level", 1)),
            status=str(values.get("status", "ALIVE")).upper(),
            current_hit_points=current,
            maximum_hit_points=maximum,
            armor_class=int(values.get("armor_class", 10)),
            speed=int(values.get("speed", 30)),
            ability_scores=scores,
            sheet=dict(values.get("sheet", {})),
            authored_identity=CharacterIdentity.model_validate(values.get("authored_identity", {})),
            creation_method=method,
            source_filename=values.get("source_filename"),
            created_at=now,
            updated_at=now,
        )
        self._validate_character(character)
        return self.repository.save_character(character, actor_id=actor.actor_id)

    def update_character(
        self, actor: UserAccount, character_id: uuid.UUID, payload: dict[str, Any]
    ) -> CharacterRecord:
        existing = self._character(character_id)
        if self.identities.agent_setup(existing.owner_user_id) is not None:
            raise PermissionError("agent creation records are immutable")
        if not actor.is_admin and existing.owner_user_id != actor.user_id:
            raise PermissionError("only the character owner can edit this character")
        if existing.entity_id is not None:
            if {
                "status",
                "current_hit_points",
                "maximum_hit_points",
                "armor_class",
                "speed",
                "ability_scores",
            }.intersection(payload):
                raise ValueError("bound character resources must change through world actions")
            if "world_id" in payload and uuid.UUID(str(payload["world_id"])) != existing.world_id:
                raise ValueError(
                    "a bound character cannot be moved to another world by card editing"
                )
        allowed = {
            "name",
            "species",
            "class_name",
            "background",
            "level",
            "status",
            "current_hit_points",
            "maximum_hit_points",
            "armor_class",
            "speed",
            "ability_scores",
            "sheet",
            "authored_identity",
            "world_id",
        }
        updates = {key: value for key, value in payload.items() if key in allowed}
        if "world_id" in updates and updates["world_id"]:
            updates["world_id"] = uuid.UUID(str(updates["world_id"]))
        if "ability_scores" in updates:
            updates["ability_scores"] = self._scores(updates["ability_scores"])
        if "authored_identity" in updates:
            updates["authored_identity"] = CharacterIdentity.model_validate(
                updates["authored_identity"]
            )
        updates["updated_at"] = datetime.now().astimezone()
        character = existing.model_copy(update=updates)
        self._validate_character(character)
        return self.repository.save_character(character, actor_id=actor.actor_id)

    def delete_character(self, actor: UserAccount, character_id: uuid.UUID) -> None:
        existing = self._character(character_id)
        if self.identities.agent_setup(existing.owner_user_id) is not None:
            raise PermissionError("agent creation records are immutable")
        if not actor.is_admin and existing.owner_user_id != actor.user_id:
            raise PermissionError("only the character owner can delete this character")
        self.repository.delete_character(character_id, actor_id=actor.actor_id)

    def bind_character_entity(
        self,
        actor: UserAccount,
        character_id: uuid.UUID,
        *,
        world_id: uuid.UUID,
        entity_id: uuid.UUID,
        require_card_access: bool = False,
    ) -> CharacterRecord:
        """Bind a portal character to its canonical embodied entity as a DM/Admin action."""
        if not actor.is_admin:
            IdentityService.require_world_role(actor, world_id, "DM")
        return self.repository.associate_character(
            character_id,
            world_id,
            entity_id,
            actor_id=actor.actor_id,
            source_owner_id=actor.user_id if require_card_access and not actor.is_admin else None,
        )

    def _current(self, actor: UserAccount) -> UserAccount:
        # A caller's cached grants can only narrow its current authority.
        live = self.identities.get_account(actor.user_id)
        if not live or not live.is_active or not actor.is_active or live.actor_id != actor.actor_id:
            raise PermissionError("active account required")
        return actor.model_copy(
            update={
                "global_roles": actor.global_roles & live.global_roles,
                "world_roles": tuple(
                    grant.model_copy(update={"roles": grant.roles & live.roles_for(grant.world_id)})
                    for grant in actor.world_roles
                ),
            }
        )

    @staticmethod
    def _manages(actor: UserAccount, game: HostedGame) -> bool:
        member = game.member(actor.user_id)
        return actor.is_admin or (
            "DM" in actor.roles_for(game.world_id)
            and (
                actor.user_id == game.host_user_id
                or bool(member and member.accepted and member.membership_role == "CO_DM")
            )
        )

    @staticmethod
    def _plays(actor: UserAccount, game: HostedGame) -> bool:
        member = game.member(actor.user_id)
        return bool(
            member
            and member.accepted
            and member.membership_role == "PLAYER"
            and "PLAYER" in actor.roles_for(game.world_id)
        )

    def list_games(self, actor: UserAccount, *, view: str = "all") -> tuple[HostedGame, ...]:
        actor = self._current(actor)
        if not actor.is_admin and not actor.has_player_role and not actor.has_dm_role:
            raise PermissionError("a Player or Dungeon Master role is required")
        if view not in {"all", "dm", "player"}:
            raise ValueError("unknown game view")
        visible = []
        for game in self.repository.list_games():
            if view != "player" and self._manages(actor, game):
                visible.append(game)
            elif view != "dm" and self._plays(actor, game):
                visible.append(
                    game.model_copy(
                        update={"members": tuple(row for row in game.members if row.accepted)}
                    )
                )
        return tuple(visible)

    def invitations(self, actor: UserAccount) -> list[dict[str, Any]]:
        actor = self._current(actor)
        invitations = []
        for game in self.repository.list_games():
            member = game.member(actor.user_id)
            if member is None or member.status != "INVITED":
                continue
            required = "DM" if member.membership_role == "CO_DM" else "PLAYER"
            if required in actor.roles_for(game.world_id):
                invitations.append(
                    {
                        "game_id": str(game.game_id),
                        "world_id": str(game.world_id),
                        "name": game.name,
                        "membership_role": member.membership_role,
                        "character_name": member.character_name,
                        "character_id": str(member.character_id) if member.character_id else None,
                    }
                )
        return invitations

    def other_assignment(self, game: HostedGame, member: GameMember) -> bool:
        return any(
            other.game_id != game.game_id
            and other.world_id == game.world_id
            and (row := other.member(member.user_id)) is not None
            and row.membership_role == "PLAYER"
            and row.accepted
            and row.character_id == member.character_id
            for other in self.repository.list_games()
        )

    def answer_invitation(
        self,
        actor: UserAccount,
        game_id: uuid.UUID,
        *,
        accept: bool,
        membership_role: str,
        character_id: uuid.UUID | None,
        already_controls: Callable[[uuid.UUID, uuid.UUID, uuid.UUID], bool] | None = None,
    ) -> GameMember:
        with self.repository.game_write(game_id, actor.actor_id):
            actor = self._current(actor)
            game = self._game(game_id)
            member = game.member(actor.user_id)
            if not member or member.status != "INVITED":
                raise PermissionError("pending invitation required")
            required = "DM" if member.membership_role == "CO_DM" else "PLAYER"
            if required not in actor.roles_for(game.world_id):
                raise PermissionError("current world role required")
            if (membership_role, character_id) != (member.membership_role, member.character_id):
                raise ValueError("invitation changed, reload before responding")
            # Earlier installs published control on invite. Don't orphan a live grant
            # by clearing the last pointer to it during a player-only transaction.
            card = self.repository.get_character(character_id) if character_id else None
            if (
                card
                and card.entity_id
                and card.world_id == game.world_id
                and not self.other_assignment(game, member)
                and (
                    already_controls is None
                    or already_controls(game.world_id, card.entity_id, actor.actor_id)
                )
            ):
                raise ValueError(
                    "existing character control requires the DM to remove and resend this invitation"
                )
            # Only the manager's subsequent assignment can create a body or grant control.
            updated = member.model_copy(
                update={
                    "status": "JOINED" if accept else "LEFT",
                    "joined_at": datetime.now(UTC) if accept else None,
                    "character_id": None,
                    "character_name": None,
                }
            )
            self.repository.set_member(game_id, updated)
            return updated

    def create_game(self, actor: UserAccount, payload: dict[str, Any]) -> HostedGame:
        world_id = uuid.UUID(str(payload["world_id"]))
        IdentityService.require_world_role(self._current(actor), world_id, "DM")
        now = datetime.now(UTC)
        game = HostedGame(
            game_id=uuid.uuid4(),
            world_id=world_id,
            host_user_id=actor.user_id,
            name=str(payload["name"]).strip(),
            description=str(payload.get("description", "")),
            status=str(payload.get("status", "PLANNING")).upper(),
            max_players=int(payload.get("max_players", 6)),
            safety_notes=str(payload.get("safety_notes", "")),
            house_rules=str(payload.get("house_rules", "")),
            created_at=now,
            updated_at=now,
        )
        game.check_capacity()
        return self.repository.save_game(game)

    def update_game(
        self, actor: UserAccount, game_id: uuid.UUID, payload: dict[str, Any]
    ) -> HostedGame:
        with self.repository.game_write(game_id, actor.actor_id):
            game = self._hosted(actor, game_id)
            allowed = {
                "name",
                "description",
                "status",
                "max_players",
                "safety_notes",
                "house_rules",
            }
            updates = {key: value for key, value in payload.items() if key in allowed}
            if "status" in updates:
                updates["status"] = str(updates["status"]).upper()
            updates["updated_at"] = datetime.now(UTC)
            updated = game.model_copy(update=updates)
            if "max_players" in updates:
                updated.check_capacity()
            return self.repository.save_game(updated)

    def delete_game(self, actor: UserAccount, game_id: uuid.UUID) -> None:
        with self.repository.game_write(game_id, actor.actor_id):
            game = self._hosted(actor, game_id)
            if any(row.character_id for row in game.members):
                raise ValueError("remove character assignments before deleting a game")
            if self.identities.has_game_agents(game_id):
                raise ValueError("archive games with AI players to retain their rolls")
            self.repository.delete_game(game_id)

    def set_member(
        self, actor: UserAccount, game_id: uuid.UUID, payload: dict[str, Any]
    ) -> HostedGame:
        with self.repository.game_write(game_id, actor.actor_id):
            game, member, _ = self.prepare_member(actor, game_id, payload)
            self.repository.set_member(game_id, member)
            return self.repository.get_game(game_id) or game

    def prepare_member(
        self,
        actor: UserAccount,
        game_id: uuid.UUID,
        payload: dict[str, Any],
        *,
        agent_setup: bool = False,
    ) -> tuple[HostedGame, GameMember, CharacterRecord | None]:
        """Validate a prospective seat without publishing a partially bound character."""
        game = self._hosted(actor, game_id)
        IdentityService.require_world_role(actor, game.world_id, "DM")
        user_id = uuid.UUID(str(payload["user_id"]))
        account = self.identities.get_account(user_id)
        if account is None or not account.is_active:
            raise KeyError(user_id)
        if agent_setup:
            if account.agent_game_id != game_id or not self._plays(account, game):
                raise PermissionError("active AI seat required")
        elif account.agent_game_id is not None:
            raise PermissionError("use the AI player setup for this seat")
        membership_role = str(payload.get("membership_role", "PLAYER")).upper()
        required = "DM" if membership_role == "CO_DM" else "PLAYER"
        if required not in account.roles_for(game.world_id):
            raise PermissionError("current world role required")
        character_id = (
            uuid.UUID(str(payload["character_id"])) if payload.get("character_id") else None
        )
        character = self.repository.get_character(character_id) if character_id else None
        if character_id is not None and character is None:
            raise KeyError(character_id)
        if character and character.owner_user_id != user_id:
            raise ValueError("assigned character must belong to the selected user")
        if character and character.world_id not in {None, game.world_id}:
            raise ValueError("assigned character must belong to this world")
        if character and membership_role != "PLAYER":
            raise ValueError("only player memberships can have an assigned character")
        previous = game.member(user_id)
        accepted = bool(
            previous and previous.accepted and previous.membership_role == membership_role
        )
        if user_id == actor.user_id and payload.get("status") in {"READY", "JOINED"}:
            accepted = True
        if not accepted and payload.get("status") in {"READY", "JOINED"}:
            raise PermissionError("only the invited account can accept a seat")
        status = ("READY" if character else "JOINED") if accepted else "INVITED"
        member = GameMember(
            user_id=user_id,
            username=account.username,
            display_name=account.profile.display_name,
            character_id=character_id,
            character_name=character.name if character else None,
            membership_role=membership_role,
            status=status,
            joined_at=((previous.joined_at if previous else None) or datetime.now(UTC))
            if accepted
            else None,
        )
        game.check_capacity(member)
        return game, member, character

    def remove_member(self, actor: UserAccount, game_id: uuid.UUID, user_id: uuid.UUID) -> None:
        self._hosted(actor, game_id)
        self.repository.remove_member(game_id, user_id)

    def list_sessions(
        self, actor: UserAccount, game_id: uuid.UUID, *, player_view: bool = False
    ) -> tuple[HostedSession, ...]:
        actor = self._current(actor)
        game = self._game(game_id)
        dm_view = not player_view and self._manages(actor, game)
        if not dm_view and not self._plays(actor, game):
            raise PermissionError("accepted game membership and current world role required")
        rows = self.repository.list_sessions(game_id)
        return rows if dm_view else tuple(row.model_copy(update={"dm_notes": None}) for row in rows)

    def save_session(
        self,
        actor: UserAccount,
        game_id: uuid.UUID,
        payload: dict[str, Any],
        session_id: uuid.UUID | None = None,
    ) -> HostedSession:
        with self.repository.game_write(game_id, actor.actor_id):
            self._hosted(actor, game_id)
            return self._write_session(game_id, payload, session_id)

    def finish_session(
        self, actor: UserAccount, game_id: uuid.UUID, session_id: uuid.UUID, notes: dict[str, str]
    ) -> HostedSession:
        """Close one live table and its notes under the same lock. Never end the campaign."""
        with self.repository.game_write(game_id, actor.actor_id):
            game = self._hosted(actor, game_id)
            sessions = self.repository.list_sessions(game_id)
            row = next((s for s in sessions if s.session_id == session_id), None)
            if row is None:
                raise KeyError(session_id)
            if set(notes) - {"public_notes", "dm_notes"}:
                raise ValueError("only session notes can accompany closure")
            if row.status == "COMPLETED" and row.ended_at:
                if any(getattr(row, key) != value for key, value in notes.items()):
                    raise ValueError("completed session has different notes")
                return row  # A late retry must not close the next session.
            if game.status != "LIVE" or row.status != "LIVE" or not row.started_at:
                raise ValueError("a live game and session are required")
            if any(s.status == "LIVE" and s.session_id != session_id for s in sessions):
                raise ValueError("another session is live")
            finished = self._write_session(game_id, {**notes, "status": "COMPLETED"}, session_id)
            self.repository.save_game(
                game.model_copy(update={"status": "LOBBY", "updated_at": datetime.now(UTC)})
            )
            return finished

    def continue_session(
        self, actor: UserAccount, game_id: uuid.UUID, session_id: uuid.UUID
    ) -> HostedSession:
        """Append one playable successor. A late finish still refers to the closed row."""
        with self.repository.game_write(game_id, actor.actor_id):
            game = self._hosted(actor, game_id)
            sessions = {s.session_id: s for s in self.repository.list_sessions(game_id)}
            prior = sessions.get(session_id)
            if prior is None:
                raise KeyError(session_id)
            if prior.status != "COMPLETED" or not prior.ended_at or not prior.started_at:
                raise ValueError("a finished session is required")
            successor = uuid.uuid5(session_id, "ttdm:continuation")
            # A response can be lost after commit but before the host saves its checkpoint.
            current = sessions.get(successor)
            if current is not None:
                if game.status == current.status == "LIVE" and not any(
                    s.status == "LIVE" and s.session_id != successor for s in sessions.values()
                ):
                    return current
                raise ValueError("that continuation is no longer live")
            # A coarse system clock can give a continuation and its parent
            # the same start time. Only a proven chain of finished parents
            # resolves a tie. Unrelated ties and later starts still block.
            parents = {
                uuid.uuid5(s.session_id, "ttdm:continuation"): s.session_id
                for s in sessions.values()
                if s.status == "COMPLETED" and s.ended_at and s.started_at == prior.started_at
            }
            lineage = {session_id}
            child = session_id
            while child in parents and parents[child] not in lineage:
                child = parents[child]
                lineage.add(child)
            if game.status != "LOBBY" or any(
                s.status == "LIVE"
                or (
                    s.started_at
                    and s.started_at >= prior.started_at
                    and s.session_id not in lineage
                )
                for s in sessions.values()
            ):
                raise ValueError("continue only the latest finished session in a waiting game")
            now = datetime.now(UTC)
            row = HostedSession(
                session_id=successor,
                game_id=game_id,
                title=f"Session {1 + sum(s.started_at is not None for s in sessions.values())}",
                status="LIVE",
                public_notes="",
                dm_notes="",
                started_at=now,
                created_at=now,
                updated_at=now,
            )
            self.repository.save_session(row, update=False)
            self.repository.save_game(game.model_copy(update={"status": "LIVE", "updated_at": now}))
            return row

    def _write_session(
        self, game_id: uuid.UUID, payload: dict[str, Any], session_id: uuid.UUID | None
    ) -> HostedSession:
        existing = next(
            (row for row in self.repository.list_sessions(game_id) if row.session_id == session_id),
            None,
        )
        if session_id is not None and existing is None:
            raise KeyError(session_id)
        now = datetime.now(UTC)
        status = str(payload.get("status", existing.status if existing else "SCHEDULED")).upper()
        started = existing.started_at if existing else None
        ended = existing.ended_at if existing else None
        if status == "LIVE" and started is None:
            started = now
        if status in {"COMPLETED", "CANCELLED"} and started is not None:
            ended = ended or now
        else:
            ended = None
        session = HostedSession(
            session_id=session_id or uuid.uuid4(),
            game_id=game_id,
            title=str(payload.get("title", existing.title if existing else "Game Session")),
            scheduled_for=payload.get(
                "scheduled_for", existing.scheduled_for if existing else None
            ),
            status=status,
            public_notes=str(
                payload.get("public_notes", existing.public_notes if existing else "")
            ),
            dm_notes=str(payload.get("dm_notes", existing.dm_notes if existing else "")),
            started_at=started,
            ended_at=ended,
            created_at=existing.created_at if existing else now,
            updated_at=now,
        )
        return self.repository.save_session(session, update=session_id is not None)

    def _hosted(self, actor: UserAccount, game_id: uuid.UUID) -> HostedGame:
        game = self._game(game_id)
        if not self._manages(self._current(actor), game):
            raise PermissionError("DM access to this game is required")
        return game

    def _game(self, game_id: uuid.UUID) -> HostedGame:
        game = self.repository.get_game(game_id)
        if game is None:
            raise KeyError(game_id)
        return game

    def _character(self, character_id: uuid.UUID) -> CharacterRecord:
        character = self.repository.get_character(character_id)
        if character is None:
            raise KeyError(character_id)
        return character

    @staticmethod
    def _require_player(actor: UserAccount) -> None:
        if not actor.is_admin and not actor.has_player_role:
            raise PermissionError("a Player role is required")

    @staticmethod
    def _generated(seed: int) -> dict[str, Any]:
        rng = random.Random(seed)
        class_name = rng.choice(CLASSES)
        species = rng.choice(SPECIES)
        background = rng.choice(BACKGROUNDS)
        names = ("Arden", "Bryn", "Cael", "Dara", "Elian", "Fenn", "Kaia", "Mira", "Orin", "Tamsin")
        scores = [15, 14, 13, 12, 10, 8]
        rng.shuffle(scores)
        maximum = rng.randint(8, 14)
        return {
            "name": rng.choice(names),
            "class_name": class_name,
            "species": species,
            "background": background,
            "ability_scores": dict(zip(ABILITIES, scores, strict=True)),
            "maximum_hit_points": maximum,
            "current_hit_points": maximum,
            "armor_class": rng.randint(11, 16),
            "speed": 30,
            "sheet": {"generation_seed": seed},
        }

    @staticmethod
    def _scores(raw: Any) -> dict[str, int]:
        values = dict(raw) if isinstance(raw, dict) else {}
        return {ability: int(values.get(ability, 10)) for ability in ABILITIES}

    @staticmethod
    def _validate_character(character: CharacterRecord) -> None:
        if IDENTITY_SHEET_KEY in character.sheet:
            raise ValueError("authored identity must use the authored_identity field")
        if not character.name.strip():
            raise ValueError("character name is required")
        if character.level < 1 or character.level > 20:
            raise ValueError("character level must be between 1 and 20")
        if (
            character.maximum_hit_points < 1
            or character.current_hit_points < 0
            or character.current_hit_points > character.maximum_hit_points
        ):
            raise ValueError("character hit points are invalid")
        if any(score < 1 or score > 30 for score in character.ability_scores.values()):
            raise ValueError("ability scores must be between 1 and 30")
