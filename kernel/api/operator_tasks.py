"""Authenticated task submission and status for campaign world managers."""

from __future__ import annotations

import uuid
from collections.abc import Callable

from flask import Flask, jsonify, request

from domains.tabletop.campaign.operator.principal import principal_id
from domains.tabletop.campaign.operator.tasks import ClarificationRequest, OperatorTask, TaskRequest
from domains.tabletop.campaign.operator.tools import (
    INSPECT_AUTHORITY,
    CampaignOperatorTools,
    ToolScope,
)
from kernel.contracts import ActorKind, RunKind
from kernel.errors import AuthorizationDenied
from kernel.operator_task_repository import OperatorTaskConflict, PostgresOperatorTasks


def register_operator_tasks(
    app: Flask,
    tools: CampaignOperatorTools,
    tasks: PostgresOperatorTasks,
    current_actor: Callable[[], uuid.UUID],
) -> None:
    root = "/api/v2/worlds/<uuid:world_id>/operator/tasks"

    def manager(world: uuid.UUID) -> uuid.UUID:
        actor_id = current_actor()
        actor = tools.snapshot().authority(world, actor_id)
        if actor.kind is not ActorKind.HUMAN or not actor.has_capabilities(INSPECT_AUTHORITY):
            raise AuthorizationDenied("operator tasks require a human world manager")
        return actor_id

    def response(task: OperatorTask, status: int = 200):
        result = jsonify(task.model_dump(mode="json"))
        result.headers["Cache-Control"] = "no-store"
        return result, status

    @app.errorhandler(OperatorTaskConflict)
    def operator_task_conflict(error: OperatorTaskConflict):
        return jsonify({"error": "operator_task_conflict", "details": str(error)}), 409

    @app.post(root)
    def create_operator_task(world_id: uuid.UUID):
        actor = manager(world_id)
        body = TaskRequest.model_validate(request.get_json(silent=True) or {})
        prior = tasks.existing(world_id, actor, body)
        if prior is not None:
            return response(prior)
        scope = ToolScope(world_id, body.branch_id, principal_id(world_id))
        source, _ = tools.scoped_source(scope)
        run = source.runs.get(body.run_id)
        if (
            source.worlds[world_id].canonical_branch_id != body.branch_id
            or run is None
            or (run.world_id, run.branch_id, run.kind) != (world_id, body.branch_id, RunKind.LIVE)
        ):
            raise ValueError("task requires the world's active canonical run")
        inventory = {row["name"]: row for row in tools.inventory(scope) if row["available"]}
        for step in body.steps or ():
            tool = inventory.get(step.tool)
            if tool is None or tool["requires_body"] != (step.body_id is not None):
                raise ValueError("task step is unavailable under this operator grant")
        return response(tasks.create(world_id, actor, body), 201)

    @app.get(root)
    def list_operator_tasks(world_id: uuid.UUID):
        actor = manager(world_id)
        result = jsonify(
            {"tasks": [task.model_dump(mode="json") for task in tasks.list(world_id, actor)]}
        )
        result.headers["Cache-Control"] = "no-store"
        return result

    @app.get(root + "/<uuid:task_id>")
    def read_operator_task(world_id: uuid.UUID, task_id: uuid.UUID):
        return response(tasks.read(world_id, manager(world_id), task_id))

    @app.post(root + "/<uuid:task_id>/cancel")
    def cancel_operator_task(world_id: uuid.UUID, task_id: uuid.UUID):
        return response(tasks.cancel(world_id, manager(world_id), task_id))

    @app.post(root + "/<uuid:task_id>/retry")
    def retry_operator_task(world_id: uuid.UUID, task_id: uuid.UUID):
        return response(tasks.retry(world_id, manager(world_id), task_id))

    @app.post(root + "/<uuid:task_id>/clarification")
    def clarify_operator_task(world_id: uuid.UUID, task_id: uuid.UUID):
        actor = manager(world_id)
        body = ClarificationRequest.model_validate(request.get_json(silent=True) or {})
        return response(tasks.clarify(world_id, actor, task_id, body))
