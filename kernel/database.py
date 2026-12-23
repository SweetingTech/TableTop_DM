"""Small, explicit PostgreSQL boundary used by the kernel repositories.

The process never connects as the schema owner in normal operation.  Actor
identity is transaction-local so row-level security fails closed when callers
forget to supply it.
"""

from __future__ import annotations

import os
import threading
import time
import uuid
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import Any, Literal

import psycopg2
import psycopg2.extras
from psycopg2.extensions import connection as PgConnection


@dataclass
class _UnitOfWork:
    connection: PgConnection
    dsn: str
    actor_id: uuid.UUID
    failed: bool = False
    after_commit: list[Callable[[], object]] = field(default_factory=list)


_unit: ContextVar[_UnitOfWork | None] = ContextVar("tabletop_database_unit", default=None)


@contextmanager
def unit_of_work(*, actor_id: uuid.UUID, dsn: str) -> Iterator[PgConnection]:
    """Explicitly compose same-actor repository writes into one outer commit.

    Ordinary transactions remain independent. A nested failure makes this entire unit
    rollback-only, even if a repository catches the exception. Actor/DSN switching is
    forbidden while sharing a connection; no RLS identity can bleed across callers.
    """
    if _unit.get() is not None:
        raise RuntimeError("nested database units are not supported")
    with transaction(actor_id=actor_id, dsn=dsn) as connection:
        active = _UnitOfWork(connection, dsn, actor_id)
        token = _unit.set(active)
        try:
            yield connection
            if active.failed:
                raise RuntimeError("database unit was rolled back after a nested failure")
        finally:
            _unit.reset(token)
    for callback in active.after_commit:
        callback()


def after_commit(callback: Callable[[], object]) -> bool:
    """Defer in-process publication until the explicitly composed DB unit commits."""
    active = _unit.get()
    if active is None:
        return False
    active.after_commit.append(callback)
    return True


def database_url() -> str:
    value = os.environ.get("DATABASE_URL", "").strip()
    if not value:
        raise RuntimeError("DATABASE_URL is required for durable storage")
    return value


class IdleConnections:
    """Bounded idle PostgreSQL sessions for a running host. Never cache a transaction."""

    def __init__(self, limit: int = 16):
        self.limit = limit
        self._lock = threading.Lock()
        self._idle: list[tuple[float, tuple[str, uuid.UUID | None], PgConnection]] = []

    def borrow(self, key: tuple[str, uuid.UUID | None]) -> PgConnection | None:
        with self._lock:
            cutoff = time.monotonic() - 30
            while self._idle and self._idle[0][0] < cutoff:
                self._idle.pop(0)[2].close()
            for i in reversed(range(len(self._idle))):
                if self._idle[i][1] == key:
                    conn = self._idle.pop(i)[2]
                    break
            else:
                return None
        # A database restart may have invalidated an otherwise clean socket.
        # Only reconnect before beginning a transaction, never replay a query.
        try:
            conn.reset()
        except psycopg2.Error:
            conn.close()
            return None
        return conn

    def release(self, key: tuple[str, uuid.UUID | None], conn: PgConnection) -> None:
        try:
            # reset() alone leaves temporary tables and prepared statements.
            conn.autocommit = True
            with conn.cursor() as cur:
                cur.execute("DISCARD ALL")
        except psycopg2.Error:
            conn.close()
            return
        with self._lock:
            self._idle.append((time.monotonic(), key, conn))
            if len(self._idle) > self.limit:
                self._idle.pop(0)[2].close()

    def close(self) -> None:
        with self._lock:
            for _, _, conn in self._idle:
                conn.close()
            self._idle.clear()


@dataclass
class _RequestConnections:
    pool: IdleConnections | None = None
    owner: int = field(default_factory=threading.get_ident)
    idle: dict[tuple[str, uuid.UUID | None], PgConnection] = field(default_factory=dict)


_request: ContextVar[_RequestConnections | None] = ContextVar("peer_connections", default=None)


@contextmanager
def scoped_connections(pool: IdleConnections | None = None) -> Iterator[None]:
    """Give a synchronous RPC exclusive use of its checked-out connections."""
    cache = _RequestConnections(pool=pool)
    token = _request.set(cache)
    try:
        yield
    finally:
        _request.reset(token)
        for key, conn in cache.idle.items():
            if pool is None:
                conn.close()
            else:
                pool.release(key, conn)
        cache.idle.clear()


@contextmanager
def transaction(
    *,
    actor_id: uuid.UUID | None = None,
    dsn: str | None = None,
    isolation: Literal["REPEATABLE READ"] | None = None,
) -> Iterator[PgConnection]:
    active = _unit.get()
    if active is not None:
        try:
            if (dsn or database_url()) != active.dsn or actor_id not in {None, active.actor_id}:
                raise RuntimeError("database unit cannot switch actor or database")
            if isolation is not None:
                raise RuntimeError("database unit isolation must be selected before opening it")
            yield active.connection
        except BaseException:
            active.failed = True
            raise
        return
    cache = _request.get()
    if cache and cache.owner != threading.get_ident():
        cache = None
    key = (dsn or database_url(), actor_id)
    connection = cache.idle.pop(key, None) if cache else None
    if connection is None and cache and cache.pool:
        connection = cache.pool.borrow(key)
    if connection is None or connection.closed:
        connection = psycopg2.connect(key[0], application_name="tabletop-dm-kernel")
    reusable = False
    try:
        connection.autocommit = False
        if isolation is not None:
            connection.set_session(isolation_level=isolation)
        if actor_id is not None:
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT set_config('app.actor_id', %s, true)",
                    (str(actor_id),),
                )
        yield connection
        connection.commit()
        reusable = True
    except BaseException:
        connection.rollback()
        raise
    finally:
        if (
            cache is not None
            and reusable
            and not connection.closed
            and key not in cache.idle
            and len(cache.idle) < 8
        ):
            try:
                # Clear session settings, temp state and isolation before reuse.
                connection.reset()
            except psycopg2.Error:
                # Commit is already definitive. Discard a broken connection.
                connection.close()
            else:
                cache.idle[key] = connection
        else:
            connection.close()


def execute_one(
    statement: str,
    parameters: Sequence[Any] = (),
    *,
    actor_id: uuid.UUID | None = None,
    dsn: str | None = None,
) -> dict[str, Any] | None:
    with transaction(actor_id=actor_id, dsn=dsn) as connection:
        with connection.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cursor:
            cursor.execute(statement, tuple(parameters))
            row = cursor.fetchone()
            return dict(row) if row is not None else None
