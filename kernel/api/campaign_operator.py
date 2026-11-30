"""Human entry point to the same typed tool service used by campaign automation."""

from __future__ import annotations

import uuid
from collections.abc import Callable

from flask import Flask, jsonify, request

from domains.tabletop.campaign.operator.tools import (
    CampaignOperatorTools,
    ToolInvocation,
    ToolScope,
)


def register_campaign_operator(
    app: Flask,
    tools: CampaignOperatorTools,
    current_actor: Callable[[], uuid.UUID],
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
