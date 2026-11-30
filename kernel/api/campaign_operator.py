"""Human entry point to the same typed tool service used by campaign automation."""

from __future__ import annotations

import uuid
from collections.abc import Callable

from flask import Flask, jsonify, request

from domains.tabletop.campaign.operator.principal import (
    OperatorGrant,
    OperatorGrantStatus,
    grant_status,
    principal_id,
)
from domains.tabletop.campaign.operator.tools import (
    INSPECT_AUTHORITY,
    CampaignOperatorTools,
    ToolInvocation,
    ToolScope,
)
from kernel.errors import AuthorizationDenied


def register_campaign_operator(
    app: Flask,
    tools: CampaignOperatorTools,
    current_actor: Callable[[], uuid.UUID],
    configure_grant: Callable[[uuid.UUID, uuid.UUID, OperatorGrant], OperatorGrantStatus],
) -> None:
    root = "/api/v2/worlds/<uuid:world_id>/branches/<uuid:branch_id>/operator/tools"

    @app.get(root)
    def operator_inventory(world_id: uuid.UUID, branch_id: uuid.UUID):
        scope = ToolScope(world_id, branch_id, current_actor())
        response = jsonify({"tools": tools.inventory(scope)})
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.post(root + "/<tool_name>")
    def run_operator_tool(world_id: uuid.UUID, branch_id: uuid.UUID, tool_name: str):
        scope = ToolScope(world_id, branch_id, current_actor())
        body = ToolInvocation.model_validate(request.get_json(silent=True) or {})
        result = tools.execute(scope, tool_name, body)
        response = jsonify(result.model_dump(mode="json"))
        response.headers["Cache-Control"] = "no-store"
        return response, 202 if result.status == "PENDING" else 200

    @app.route("/api/v2/worlds/<uuid:world_id>/operator/principal", methods=["GET", "PUT"])
    def campaign_operator_principal(world_id: uuid.UUID):
        actor_id = current_actor()
        if request.method == "PUT":
            grant = OperatorGrant.model_validate(request.get_json(silent=True) or {})
            status = configure_grant(world_id, actor_id, grant)
        else:
            source = tools.snapshot()
            if not source.authority(world_id, actor_id).has_capabilities(INSPECT_AUTHORITY):
                raise AuthorizationDenied("operator grant inspection requires world management")
            status = grant_status(
                world_id, source.world_authorities.get((world_id, principal_id(world_id)))
            )
        response = jsonify(status.model_dump(mode="json"))
        response.headers["Cache-Control"] = "no-store"
        return response
