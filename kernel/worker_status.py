"""Short-lived operational signals from actual worker loops."""

from __future__ import annotations

import os
import time
from datetime import UTC, datetime
from hashlib import sha256
from typing import Literal

from psycopg2 import ProgrammingError
from psycopg2.extensions import parse_dsn
from pydantic import AwareDatetime, BaseModel, ValidationError
from redis import Redis
from redis.exceptions import RedisError

WorkerKind = Literal["world-runner", "runner", "projector", "operator-runner"]
WORKERS: tuple[WorkerKind, ...] = ("world-runner", "runner", "projector", "operator-runner")
PULSE_INTERVAL = 5
PULSE_LIFETIME = 45


class ModelObservation(BaseModel):
    available: bool
    observed_at: AwareDatetime


class WorkerPulse(BaseModel):
    observed_at: AwareDatetime
    model_configured: bool | None = None
    model_observation: ModelObservation | None = None


class WorkerStatus(BaseModel):
    storage: Literal["READY", "UNAVAILABLE", "UNCONFIGURED"]
    pulses: dict[WorkerKind, WorkerPulse | None]


class WorkerStatusStore:
    def __init__(self, redis: Redis, namespace: str) -> None:
        self.redis = redis
        self.namespace = namespace

    @classmethod
    def from_environment(cls, dsn: str | None = None) -> WorkerStatusStore | None:
        database = dsn or os.environ.get("DATABASE_URL")
        redis_url = os.environ.get("REDIS_URL")
        if not database or not redis_url:
            return None
        try:
            target = parse_dsn(database)
            redis = Redis.from_url(redis_url, socket_connect_timeout=0.3, socket_timeout=0.3)
        except (ProgrammingError, ValueError):
            return None
        database_key = "\0".join(target.get(field, "") for field in ("host", "port", "dbname"))
        namespace = sha256(database_key.encode()).hexdigest()
        return cls(redis, f"ttdm:worker-status:{namespace}")

    def key(self, kind: WorkerKind) -> str:
        return f"{self.namespace}:{kind}"

    def publish(self, kind: WorkerKind, pulse: WorkerPulse) -> None:
        try:
            self.redis.set(self.key(kind), pulse.model_dump_json(), ex=PULSE_LIFETIME)
        except RedisError:
            return  # Telemetry availability cannot stop a campaign worker.

    def read(self) -> WorkerStatus:
        pulses: dict[WorkerKind, WorkerPulse | None] = dict.fromkeys(WORKERS)
        try:
            rows = self.redis.mget([self.key(kind) for kind in WORKERS])
        except RedisError:
            return WorkerStatus(storage="UNAVAILABLE", pulses=pulses)
        for kind, row in zip(WORKERS, rows, strict=True):
            if row is not None:
                try:
                    pulses[kind] = WorkerPulse.model_validate_json(row)
                except ValidationError:
                    continue
        return WorkerStatus(storage="READY", pulses=pulses)


class WorkerHeartbeat:
    def __init__(self, kind: WorkerKind, *, model_configured: bool | None = None) -> None:
        self.kind = kind
        self.store = WorkerStatusStore.from_environment()
        self.model_configured = model_configured
        self.model_observation: ModelObservation | None = None
        self.next_pulse = 0.0

    def model_observed(self, available: bool) -> None:
        self.model_observation = ModelObservation(
            available=available, observed_at=datetime.now(UTC)
        )

    def pulse(self) -> None:
        now = time.monotonic()
        if self.store is None or now < self.next_pulse:
            return
        self.next_pulse = now + PULSE_INTERVAL
        self.store.publish(
            self.kind,
            WorkerPulse(
                observed_at=datetime.now(UTC),
                model_configured=self.model_configured,
                model_observation=self.model_observation,
            ),
        )
