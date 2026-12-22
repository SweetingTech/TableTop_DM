"""Fixed internal Compose transport. Never send manager credentials to a peer or model."""

from __future__ import annotations

import json
from collections.abc import Callable
from http.client import HTTPConnection
from typing import Any
from uuid import uuid4

Data = dict[str, Any]


class HostError(Exception):
    """Only safe, fixed messages reach the dashboard."""


class Pending(Exception):
    """An observation or turn is not ready yet."""


class ObservationPending(Pending):
    """The peer explicitly rejected the request before a complete observation."""


class ChangedView(Pending):
    """A fresh observation received before the peer prepared a proposal."""

    def __init__(self, view: Data):
        self.view = view


class Table:
    refresh_on_change = False
    witness_ready: Callable[[str], bool] | None = None

    def __init__(self, session: str):
        self.session = session

    def call(self, method: str, path: str, body: Data | None = None, *, bearer: str = "") -> Data:
        headers = {"Content-Type": "application/json"}
        if bearer:
            headers.update({"Authorization": "Bearer " + bearer, "A2A-Version": "1.0"})
            endpoint = "/a2a"
        else:
            headers["Cookie"] = "ttdm_session=" + self.session
            endpoint = "/api/v2" + path
        # No proxy, redirects, request-derived host, or operator override.
        conn = HTTPConnection("127.0.0.1", 8000, timeout=30)
        try:
            conn.request(
                method, endpoint, json.dumps(body).encode() if body is not None else None, headers
            )
            response = conn.getresponse()
            if response.status in (401, 403):
                raise HostError(
                    "Seat access was revoked."
                    if bearer
                    else "Sign in again as the original administrator."
                )
            if response.status not in (200, 201):
                raise HostError(
                    f"Table request declined ({response.status}). Check the game and permissions."
                )
            return json.loads(response.read())
        finally:
            conn.close()

    def peer(self, bearer: str, operation: Data) -> Data:
        if not bearer:
            raise HostError("This seat belongs to an independent agent.")
        if operation["op"] == "act" and self.refresh_on_change:
            operation = {**operation, "refresh_on_change": True}
        msg = {
            "messageId": uuid4().hex,
            "role": "ROLE_USER",
            "contextId": "game",
            "parts": [{"text": json.dumps(operation), "mediaType": "text/plain"}],
        }
        response = self.call(
            "POST",
            "/a2a",
            {
                "jsonrpc": "2.0",
                "id": uuid4().hex,
                "method": "SendMessage",
                "params": {"message": msg},
            },
            bearer=bearer,
        )
        if "error" in response:
            if operation["op"] in ("observe", "act"):
                if response["error"]["code"] == -32002:
                    raise ObservationPending()
                if response["error"]["code"] == -32003:
                    raise Pending()
            raise HostError("The peer request was declined.")
        return json.loads(response["result"]["message"]["parts"][0]["text"])

    def command(
        self, state: Data, kind: str, key: str, parameters: Data, actor: str | None = None
    ) -> None:
        request = {
            **state["scope"],
            "command_type": "tabletop." + kind,
            "idempotency_key": "lantern:" + state["id"] + ":" + key,
            "parameters": parameters,
        }
        if actor:
            request["embodied_entity_id"] = actor
        try:
            result = self.call("POST", "/commands", request)
        except HostError as err:
            raise HostError(f"{kind} • {err}") from None
        if not result["result"]["accepted"]:
            raise HostError(f"{kind} was not accepted.")
