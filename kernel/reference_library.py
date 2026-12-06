"""Private campaign PDFs and page-addressed reference retrieval."""

from __future__ import annotations

import hashlib
import io
import json
import os
import uuid
from concurrent.futures import ThreadPoolExecutor
from typing import Annotated, Literal

from psycopg2.extras import RealDictCursor
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from pypdf import PdfReader
from pypdf.errors import PyPdfError
from redis import Redis
from rq import Queue
from rq.job import Job
from rq.timeouts import JobTimeoutException

from kernel.database import transaction

Section = Literal["DM_BOOKS", "LORE"]
SECTIONS: tuple[Section, ...] = ("DM_BOOKS", "LORE")
QUEUE = "reference-library"
MAX_PDF_BYTES = 64 * 1024 * 1024
MAX_PAGES = 1000
MAX_TEXT = 3_000_000
LIBRARY_CAPABILITIES = frozenset({"world.read.all", "entity.control"})
_SUMMARY = "id, section, title, edition, source_hash, status, page_count, failure"


class UploadMetadata(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    section: Section
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]
    edition: Annotated[str, StringConstraints(strip_whitespace=True, max_length=120)] = ""


class ReferenceDocument(UploadMetadata):
    id: uuid.UUID
    source_hash: str
    status: Literal["QUEUED", "READY", "NEEDS_OCR", "FAILED"]
    page_count: int | None
    failure: str | None


class Citation(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    document_id: uuid.UUID
    section: Section
    title: str
    edition: str
    source_hash: str
    page: int
    printed_page: str | None
    ordinal: int
    content_hash: str
    source_url: str


class ReferenceHit(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    citation: Citation
    excerpt: str


class ReferenceQuery(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    query: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=800)]
    section: Section | None = None
    limit: int = Field(default=4, ge=1, le=12)


def source_url(world: uuid.UUID, document: uuid.UUID, page: int) -> str:
    return f"/api/v2/worlds/{world}/library/documents/{document}/source#page={page}"


class PdfIndexError(ValueError):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def page_chunks(pdf: bytes) -> tuple[int, list[tuple[int, int, str | None, str, str]]]:
    reader = PdfReader(io.BytesIO(pdf))
    if reader.is_encrypted:
        raise PdfIndexError("encrypted_pdf")
    page_count = len(reader.pages)
    if not 1 <= page_count <= MAX_PAGES:
        raise PdfIndexError("page_limit")
    labels = reader.page_labels if "/PageLabels" in reader.root_object else None
    total = 0
    rows: list[tuple[int, int, str | None, str, str]] = []
    for page_index, page in enumerate(reader.pages):
        text = " ".join(page.extract_text().replace("\x00", "").split())
        total += len(text)
        if total > MAX_TEXT:
            raise PdfIndexError("text_limit")
        label = labels[page_index] if labels else None
        label = label[:32].replace("\x00", "") if label else None
        # Small overlapping excerpts preserve page boundaries and keep model requests bounded.
        for ordinal, start in enumerate(range(0, len(text), 1200)):
            content = text[start : start + 1400].strip()
            if content:
                rows.append(
                    (
                        page_index + 1,
                        ordinal,
                        label,
                        content,
                        hashlib.sha256(content.encode()).hexdigest(),
                    )
                )
    return page_count, rows


class ReferenceLibrary:
    def __init__(self, dsn: str) -> None:
        self.dsn = dsn

    def upload(
        self, world: uuid.UUID, actor: uuid.UUID, metadata: UploadMetadata, pdf: bytes
    ) -> ReferenceDocument:
        if not pdf.startswith(b"%PDF-") or len(pdf) > MAX_PDF_BYTES:
            raise ValueError("upload must be a PDF within the configured size limit")
        checksum = hashlib.sha256(pdf).hexdigest()
        identity = (metadata.section, checksum, metadata.title, metadata.edition)
        document = uuid.uuid5(world, json.dumps(identity))
        with transaction(actor_id=actor, dsn=self.dsn) as connection:
            with connection.cursor(cursor_factory=RealDictCursor) as cursor:
                cursor.execute(
                    """
                    INSERT INTO cognition.reference_documents
                      (world_id, id, section, source_hash, title, edition, source_pdf)
                    VALUES (%s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT (world_id, section, source_hash, title, edition) DO NOTHING
                    """,
                    (str(world), str(document), *identity, pdf),
                )
                cursor.execute(
                    f"SELECT {_SUMMARY} FROM cognition.reference_documents "
                    "WHERE world_id=%s AND id=%s",
                    (str(world), str(document)),
                )
                return ReferenceDocument.model_validate(cursor.fetchone())

    def list(self, world: uuid.UUID, actor: uuid.UUID) -> tuple[ReferenceDocument, ...]:
        with transaction(actor_id=actor, dsn=self.dsn) as connection:
            with connection.cursor(cursor_factory=RealDictCursor) as cursor:
                cursor.execute(
                    f"SELECT {_SUMMARY} FROM cognition.reference_documents WHERE world_id=%s "
                    "ORDER BY section, lower(title), id",
                    (str(world),),
                )
                return tuple(ReferenceDocument.model_validate(row) for row in cursor.fetchall())

    def source(self, world: uuid.UUID, actor: uuid.UUID, document: uuid.UUID) -> bytes:
        with transaction(actor_id=actor, dsn=self.dsn) as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT source_pdf FROM cognition.reference_documents "
                    "WHERE world_id=%s AND id=%s",
                    (str(world), str(document)),
                )
                row = cursor.fetchone()
                if row is None:
                    raise KeyError(document)
                return bytes(row[0])

    def index(self, world: uuid.UUID, actor: uuid.UUID, document: uuid.UUID) -> None:
        # The whole index is published atomically. Retries serialize on this document alone.
        with transaction(actor_id=actor, dsn=self.dsn) as connection:
            with connection.cursor() as cursor:
                scope = (str(world), str(document))
                cursor.execute(
                    "SELECT source_pdf FROM cognition.reference_documents "
                    "WHERE world_id=%s AND id=%s AND status='QUEUED' FOR UPDATE",
                    scope,
                )
                row = cursor.fetchone()
                if row is None:
                    return
                failure: str | None
                try:
                    count, chunks = page_chunks(bytes(row[0]))
                except PdfIndexError as error:
                    status, count, chunks, failure = "FAILED", None, [], error.code
                except (
                    PyPdfError,
                    ValueError,
                    KeyError,
                    IndexError,
                    OverflowError,
                    RecursionError,
                ):
                    status, count, chunks, failure = "FAILED", None, [], "invalid_pdf"
                else:
                    status, failure = ("READY", None) if chunks else ("NEEDS_OCR", "no_page_text")
                cursor.executemany(
                    "INSERT INTO cognition.reference_chunks "
                    "(world_id, document_id, page, ordinal, printed_page, content, content_hash) "
                    "VALUES (%s, %s, %s, %s, %s, %s, %s)",
                    [(*scope, *chunk) for chunk in chunks],
                )
                cursor.execute(
                    "UPDATE cognition.reference_documents SET status=%s, page_count=%s, failure=%s "
                    "WHERE world_id=%s AND id=%s",
                    (status, count, failure, *scope),
                )

    def search(
        self, world: uuid.UUID, actor: uuid.UUID, request: ReferenceQuery
    ) -> tuple[ReferenceHit, ...]:
        if request.section is not None:
            return self._search_section(world, actor, request.query, request.section, request.limit)
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = [
                pool.submit(
                    self._search_section, world, actor, request.query, section, request.limit
                )
                for section in SECTIONS
            ]
            return tuple(hit for result in results for hit in result.result())

    def fail_index(
        self, world: uuid.UUID, actor: uuid.UUID, document: uuid.UUID, reason: str
    ) -> None:
        with transaction(actor_id=actor, dsn=self.dsn) as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    "UPDATE cognition.reference_documents SET status='FAILED', failure=%s "
                    "WHERE world_id=%s AND id=%s AND status='QUEUED'",
                    (reason, str(world), str(document)),
                )

    def _search_section(
        self, world: uuid.UUID, actor: uuid.UUID, query: str, section: Section, limit: int
    ) -> tuple[ReferenceHit, ...]:
        with transaction(actor_id=actor, dsn=self.dsn) as connection:
            with connection.cursor(cursor_factory=RealDictCursor) as cursor:
                cursor.execute(
                    """
                    WITH query AS (
                      SELECT to_tsquery('simple', string_agg(quote_literal(token), ' | ')) AS value
                      FROM unnest(tsvector_to_array(to_tsvector('english', %s))) AS tokens(token)
                    )
                    SELECT d.id AS document_id, d.section, d.title, d.edition, d.source_hash,
                           c.page, c.printed_page, c.ordinal, c.content, c.content_hash
                    FROM cognition.reference_chunks c
                    JOIN cognition.reference_documents d
                      ON (d.world_id, d.id)=(c.world_id, c.document_id)
                    CROSS JOIN query
                    WHERE d.world_id=%s AND d.section=%s AND d.status='READY'
                      AND c.terms @@ query.value
                    ORDER BY ts_rank(c.terms, query.value) DESC, d.id, c.page, c.ordinal
                    LIMIT %s
                    """,
                    (query, str(world), section, limit),
                )
                hits = []
                for row in cursor.fetchall():
                    payload = dict(row)
                    excerpt = payload.pop("content")
                    payload["source_url"] = source_url(
                        world, uuid.UUID(str(payload["document_id"])), payload["page"]
                    )
                    hits.append(
                        ReferenceHit(citation=Citation.model_validate(payload), excerpt=excerpt)
                    )
                return tuple(hits)


def index_reference(world: str, actor: str, document: str) -> None:
    ReferenceLibrary(os.environ["DATABASE_URL"]).index(
        uuid.UUID(world), uuid.UUID(actor), uuid.UUID(document)
    )


def index_failed(
    job: Job, _connection: Redis, exception: type[BaseException], *_details: object
) -> None:
    world, actor, document = (uuid.UUID(value) for value in job.args)
    reason = "index_timeout" if issubclass(exception, JobTimeoutException) else "index_failed"
    ReferenceLibrary(os.environ["DATABASE_URL"]).fail_index(world, actor, document, reason)


def enqueue_index(world: uuid.UUID, actor: uuid.UUID, document: uuid.UUID) -> None:
    connection = Redis.from_url(os.environ.get("REDIS_URL", "redis://127.0.0.1:6379/0"))
    Queue(QUEUE, connection=connection).enqueue_call(
        index_reference,
        args=(str(world), str(actor), str(document)),
        timeout=120,
        result_ttl=0,
        on_failure=index_failed,
    )
