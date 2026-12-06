from __future__ import annotations

import io
import uuid
from collections.abc import Callable

from flask import Flask, jsonify, request, send_file
from redis.exceptions import RedisError

from kernel.reference_library import (
    MAX_PDF_BYTES,
    ReferenceLibrary,
    ReferenceQuery,
    UploadMetadata,
    enqueue_index,
)


def register_reference_library(
    app: Flask, library: ReferenceLibrary | None, actor_for_world: Callable[[uuid.UUID], uuid.UUID]
) -> None:
    route = "/api/v2/worlds/<uuid:world_id>/library"

    @app.route(route + "/documents", methods=["GET", "POST"])
    def reference_documents(world_id: uuid.UUID):
        actor = actor_for_world(world_id)
        if library is None:
            return jsonify({"error": "reference_library_requires_postgres"}), 503
        if request.method == "GET":
            return jsonify(
                {"items": [row.model_dump(mode="json") for row in library.list(world_id, actor)]}
            )
        request.max_content_length = MAX_PDF_BYTES + 64 * 1024
        if "pdf" not in request.files:
            raise ValueError("select a PDF to upload")
        metadata = UploadMetadata.model_validate(request.form.to_dict())
        document = library.upload(
            world_id, actor, metadata, request.files["pdf"].stream.read(MAX_PDF_BYTES + 1)
        )
        if document.status == "QUEUED":
            try:
                enqueue_index(world_id, actor, document.id)
            except RedisError:
                return jsonify({"error": "reference_indexer_unavailable"}), 503
        return jsonify(document.model_dump(mode="json")), 202

    @app.get(route + "/documents/<uuid:document_id>/source")
    def reference_source(world_id: uuid.UUID, document_id: uuid.UUID):
        actor = actor_for_world(world_id)
        if library is None:
            return jsonify({"error": "reference_library_requires_postgres"}), 503
        response = send_file(
            io.BytesIO(library.source(world_id, actor, document_id)),
            mimetype="application/pdf",
            download_name="campaign-reference.pdf",
        )
        response.headers["Cache-Control"] = "private, no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    @app.post(route + "/search")
    def reference_search(world_id: uuid.UUID):
        actor = actor_for_world(world_id)
        if library is None:
            return jsonify({"error": "reference_library_requires_postgres"}), 503
        query = ReferenceQuery.model_validate(request.get_json(force=True))
        hits = library.search(world_id, actor, query)
        return jsonify({"items": [row.model_dump(mode="json") for row in hits]})
