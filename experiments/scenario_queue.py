"""Durable Scenario Lab jobs. RQ carries IDs only, PostgreSQL owns the attempt."""

from __future__ import annotations

import os
import uuid
from collections.abc import Callable
from contextlib import closing
from datetime import UTC, datetime, timedelta

import psycopg2
from redis import Redis, RedisError
from rq import Queue
from rq.exceptions import InvalidJobOperation

from experiments.jobs import JobCancelled, JobManager
from experiments.models import JobRecord, TrialOutput, TrialRecord
from experiments.repository import PostgresExperimentRepository
from kernel.database import database_url, transaction, unit_of_work


def is_dispatched(record: JobRecord) -> bool:
    return record.request.get("delivery") == "rq"


def _lock(job_id: uuid.UUID, attempt: int) -> str:
    return f"tabletop-scenario:{job_id}:{attempt}"


def _queue() -> Queue:
    connection = Redis.from_url(os.environ["REDIS_URL"], socket_connect_timeout=2, socket_timeout=3)
    return Queue("experiments", connection=connection)


def _key(record: JobRecord) -> str:
    return f"scenario-{record.job_id}-{record.attempt}"


def _missing_delivery(record: JobRecord) -> bool:
    # Allow the submitter to publish after its database transaction, and RQ to
    # move a ready item to a worker. Never infer a lost job from a Redis outage.
    try:
        queue = _queue()
        key = _key(record)
        job = queue.fetch_job(key)
        now = datetime.now(UTC)
        if job is not None:
            status = job.get_status()
            if status == "queued":
                if queue.get_job_position(key) is not None:
                    return False
                status = job.get_status()
            if status == "started":
                heartbeat = job.last_heartbeat or job.started_at or now
                return now - heartbeat > timedelta(minutes=2)
            if status != "queued":
                return True
        queued_at = record.checkpoint.get("queued_at")
        return not queued_at or now - datetime.fromisoformat(queued_at) > timedelta(seconds=30)
    except (KeyError, RedisError, InvalidJobOperation):
        return False


def deliver(job_id: str, attempt: int) -> None:
    """A separate DB session owns the job until this worker exits, even on a hard crash."""
    identity = uuid.UUID(job_id)
    with closing(psycopg2.connect(database_url())) as owner:
        owner.autocommit = True
        with owner.cursor() as cursor:
            cursor.execute(
                "SELECT pg_try_advisory_lock(hashtextextended(%s,0))", (_lock(identity, attempt),)
            )
            if cursor.fetchone() != (True,):
                return
        from kernel.api.app import create_app

        app = create_app(restore_inline_jobs=False)
        app.extensions["run_queued_scenario"](identity, attempt)


class ScenarioDispatch:
    def __init__(self, repository: PostgresExperimentRepository, actor: uuid.UUID):
        self.repository = repository
        self.dsn = repository.dsn or database_url()
        self.actor = actor

    def read(self, job_id: uuid.UUID, *, lock: bool = False) -> JobRecord | None:
        with transaction(dsn=self.dsn) as conn, conn.cursor() as cursor:
            cursor.execute(
                "SELECT parameters->'job_record' FROM experiments.jobs WHERE id=%s"
                + (" FOR UPDATE" if lock else ""),
                (str(job_id),),
            )
            row = cursor.fetchone()
            return JobRecord.model_validate(row[0]) if row and row[0] else None

    def submit(self, fresh: JobRecord, pin: Callable[[], str | None]) -> JobRecord:
        # Pin before handing off to another process. Repeated requests keep the first cut.
        prior = self.read(fresh.job_id)
        if prior is None:
            pinned = pin()
            with unit_of_work(actor_id=self.actor, dsn=self.dsn) as conn, conn.cursor() as cursor:
                cursor.execute(
                    "SELECT pg_advisory_xact_lock(hashtextextended(%s,0))",
                    ("launch:" + str(fresh.job_id),),
                )
                prior = self.read(fresh.job_id, lock=True)
                if prior is None:
                    prior = fresh.model_copy(
                        update={
                            "request": {**fresh.request, "snapshot_id": pinned},
                            "checkpoint": {"queued_at": datetime.now(UTC).isoformat()},
                        }
                    )
                    self.repository.save_job(prior)
        return self.schedule(prior)

    def schedule(self, record: JobRecord) -> JobRecord:
        if record.status != "QUEUED":
            return record
        try:
            queue = _queue()
            key = _key(record)
            # A lost Redis entry can be replaced. The database lock and attempt
            # comparison are authoritative even if two deliveries arrive together.
            existing = queue.fetch_job(key)
            if existing is None or existing.get_status() not in ("queued", "started"):
                queue.enqueue_call(
                    deliver,
                    args=(str(record.job_id), record.attempt),
                    job_id=key,
                    timeout=3600,
                    result_ttl=0,
                )
        except Exception:  # noqa: BLE001 - dispatch errors can contain server credentials
            with unit_of_work(actor_id=self.actor, dsn=self.dsn):
                current = self.read(record.job_id, lock=True)
                if current and current.attempt == record.attempt and current.status == "QUEUED":
                    current = current.model_copy(
                        update={"status": "FAILED", "error": "dispatch failed"}
                    )
                    self.repository.save_job(current)
                return current or record
        return record

    def _close_interrupted_trial(self, record: JobRecord) -> None:
        trial = record.checkpoint.get("current_trial")
        if trial:
            with transaction(dsn=self.dsn) as conn, conn.cursor() as cursor:
                cursor.execute(
                    "UPDATE experiments.trials SET status='FAILED',"
                    "failure_code='WorkerInterrupted',"
                    "completed_at=GREATEST(clock_timestamp(),started_at) "
                    "WHERE id=%s AND attempt=%s AND status='RUNNING'",
                    (trial, record.checkpoint.get("trial_attempt", record.attempt)),
                )

    def inspect(self, job_id: uuid.UUID) -> JobRecord | None:
        """An API restart alone must never declare a running worker dead."""
        record = self.read(job_id)
        if not record or not is_dispatched(record) or record.status not in ("QUEUED", "RUNNING"):
            return record
        if record.status == "QUEUED" and not _missing_delivery(record):
            return record
        with unit_of_work(actor_id=self.actor, dsn=self.dsn) as conn, conn.cursor() as cursor:
            cursor.execute(
                "SELECT pg_try_advisory_xact_lock(hashtextextended(%s,0))",
                (_lock(job_id, record.attempt),),
            )
            if cursor.fetchone() != (True,):
                return record
            current = self.read(job_id, lock=True)
            if current and current.attempt == record.attempt and current.status == record.status:
                self._close_interrupted_trial(current)
                current = current.model_copy(
                    update={
                        "status": "CANCELLED" if current.cancellation_requested else "FAILED",
                        "error": "worker stopped"
                        if current.status == "RUNNING"
                        else "dispatch lost",
                    }
                )
                self.repository.save_job(current)
            return current

    def change(self, job_id: uuid.UUID, *, retry: bool) -> JobRecord:
        with unit_of_work(actor_id=self.actor, dsn=self.dsn):
            record = self.read(job_id, lock=True)
            if not record or not is_dispatched(record):
                raise KeyError(job_id)
            if retry:
                manager = JobManager()
                if record.status not in ("FAILED", "CANCELLED"):
                    raise ValueError("only failed or cancelled jobs can be retried")
                manager.restore(record)
                next_record = manager.retry(job_id).model_copy(
                    update={
                        "checkpoint": {"queued_at": datetime.now(UTC).isoformat()},
                        "progress": 0.0,
                    }
                )
            else:
                if record.status not in ("QUEUED", "RUNNING", "CANCELLED"):
                    raise ValueError("terminal jobs cannot be cancelled")
                next_record = record.model_copy(
                    update={
                        "status": "RUNNING" if record.status == "RUNNING" else "CANCELLED",
                        "cancellation_requested": True,
                    }
                )
            self.repository.save_job(next_record)
        return self.schedule(next_record) if retry else next_record

    def begin(self, job_id: uuid.UUID, attempt: int) -> JobRecord | None:
        with unit_of_work(actor_id=self.actor, dsn=self.dsn) as conn, conn.cursor() as cursor:
            record = self.read(job_id, lock=True)
            if (
                not record
                or not is_dispatched(record)
                or record.attempt != attempt
                or record.status != "QUEUED"
                or record.cancellation_requested
            ):
                return None
            # SQL trial uniqueness spans all jobs sharing a scenario, persona and
            # seed. Reserve an ordinal above inline attempts 1–3, including other
            # workers that have started but have yet to insert their first trial.
            cursor.execute(
                "SELECT pg_advisory_xact_lock(hashtextextended('tabletop-trial-attempt',0))"
            )
            cursor.execute(
                "SELECT 1 + GREATEST(3, (SELECT max(attempt) FROM experiments.trials), "
                "(SELECT max((parameters #>> '{job_record,checkpoint,trial_attempt}')::int) "
                "FROM experiments.jobs WHERE status='RUNNING'))"
            )
            reserved = cursor.fetchone()
            if reserved is None:
                raise RuntimeError("trial attempt could not be allocated")
            record = record.model_copy(update={"checkpoint": {"trial_attempt": reserved[0]}})
            self.repository.save_job(record.model_copy(update={"status": "RUNNING"}))
            return record

    def check(self, record: JobRecord, *, lock: bool = False) -> JobRecord:
        current = self.read(record.job_id, lock=lock)
        if (
            not current
            or current.attempt != record.attempt
            or current.status != "RUNNING"
            or current.cancellation_requested
        ):
            raise JobCancelled("queued attempt is no longer active")
        return current

    def publish(
        self,
        record: JobRecord,
        catalog: Callable[[JobRecord], tuple[JobRecord, uuid.UUID | None]] | None = None,
    ) -> None:
        with unit_of_work(actor_id=self.actor, dsn=self.dsn):
            current = self.read(record.job_id, lock=True)
            if not current or current.attempt != record.attempt or current.status != "RUNNING":
                raise JobCancelled("attempt changed")
            if current.cancellation_requested:
                if record.status == "RUNNING":
                    raise JobCancelled("cancellation requested")
                record = current.model_copy(update={"status": "CANCELLED", "result": None})
            artifact = None
            if record.status == "COMPLETED" and catalog is not None:
                record, artifact = catalog(record)
            if record.status in ("FAILED", "CANCELLED"):
                self._close_interrupted_trial(current)
            self.repository.save_job(record, result_artifact_id=artifact)


class QueuedTrials:
    """Publish a running trial and its job pointer atomically for crash recovery."""

    def __init__(self, dispatch: ScenarioDispatch, record: JobRecord):
        self.dispatch = dispatch
        self.record = record

    def save_trial(self, record: TrialRecord) -> None:
        with unit_of_work(actor_id=self.dispatch.actor, dsn=self.dispatch.dsn):
            if record.status == "RUNNING":
                current = self.dispatch.check(self.record, lock=True)
                checkpoint = {**current.checkpoint, "current_trial": str(record.trial_id)}
                self.dispatch.repository.save_job(
                    current.model_copy(update={"checkpoint": checkpoint})
                )
            self.dispatch.repository.save_trial(record)

    def save_output(self, record: TrialRecord, output: TrialOutput) -> None:
        self.dispatch.repository.save_output(record, output)
