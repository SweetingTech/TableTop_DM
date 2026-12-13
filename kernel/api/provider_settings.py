"""Administrator-only model routing. Independent A2A peers supply their own decisions."""

from __future__ import annotations

import os
import uuid
from collections.abc import Callable
from functools import partial
from pathlib import Path
from typing import TypeVar

from flask import Flask, jsonify, request

from cognition.agent_creation import configured_author
from cognition.openai_compatible import (
    OpenAICompatibleChat,
    OpenAICompatibleDeliberation,
    OpenAICompatibleDialogue,
    OpenAICompatibleOperator,
    _with_deadline,
)
from cognition.provider_settings import Profile, ProfileInput, ProviderStore
from identity.models import AuthenticatedUser
from identity.service import IdentityService

API = "/api/v2/admin/ai-providers"
_Chat = TypeVar("_Chat", bound=OpenAICompatibleChat)


def _client(profile: Profile, chat: type[_Chat], tokens: int, *, probe: bool = False) -> _Chat:
    # Spark counts reasoning against the completion limit. Even the short probe
    # can end with an empty message at 64 tokens. Keep other transports unchanged.
    spark = profile.kind == "OPENROUTER" and profile.model == "meta/muse-spark-1.1"
    if spark:
        tokens = 256 if probe else min(1024, tokens * 2)
    return chat(
        base_url=profile.base_url,
        model_version=profile.model,
        api_key=profile.api_key.get_secret_value(),
        runtime_kind="LOCAL_LLM" if profile.kind in {"OLLAMA", "LM_STUDIO"} else "HOSTED_LLM",
        token_parameter="max_tokens",
        max_tokens=tokens,
        timeout=20 if probe else 30,
        json_mode=not probe,
        reasoning_effort="low" if spark else None,
        supports_unique_items=not spark,
    )


class Providers:
    def __init__(self, artifacts: Path, static: Path):
        raw = os.environ.get("TTDM_PROVIDER_DIR", "").strip()
        directory = Path(raw) if raw else None
        if directory is not None and (
            not directory.is_absolute()
            or directory.is_symlink()
            or any(directory.resolve().is_relative_to(p.resolve()) for p in (artifacts, static))
        ):
            raise ValueError("Use a private absolute directory for provider settings")
        self.store = ProviderStore(directory)

    def author(self) -> OpenAICompatibleChat | None:
        row = self.store.selected("creation")
        return _client(row, OpenAICompatibleChat, 512) if row else configured_author()

    def characters(
        self,
    ) -> tuple[OpenAICompatibleDialogue | None, OpenAICompatibleDeliberation | None]:
        rows = self.store.assignments()
        return (
            _client(rows["dialogue"], OpenAICompatibleDialogue, 256)
            if "dialogue" in rows
            else None,
            _client(rows["deliberation"], OpenAICompatibleDeliberation, 512)
            if "deliberation" in rows
            else None,
        )

    def operator(self, default: OpenAICompatibleOperator | None) -> OpenAICompatibleOperator | None:
        try:
            row = self.store.selected("operator")
        except ValueError:
            # Keep the worker alive. A damaged snapshot must not reroute requests.
            return None
        return _client(row, OpenAICompatibleOperator, 1024) if row else default

    def register(
        self,
        app: Flask,
        current_user: Callable[[], AuthenticatedUser],
        automation: Callable[[], bool],
    ) -> None:
        store = self.store

        @app.after_request
        def private_profiles(response):
            if request.path.startswith(API):
                response.headers["Cache-Control"] = "no-store"
            return response

        @app.route(API, methods=["GET", "POST"])
        @app.route(API + "/<uuid:profile_id>", methods=["PUT", "DELETE"])
        @app.post(API + "/<uuid:profile_id>/test")
        def provider_profiles(profile_id: uuid.UUID | None = None):
            if automation():
                raise PermissionError("Sign in as an administrator")
            IdentityService.require_admin(current_user())
            try:
                if request.method in {"GET", "HEAD"}:
                    return jsonify(
                        enabled=store.enabled, presets=store.presets, items=store.list_profiles()
                    )
                if not store.enabled:
                    return jsonify(error="provider_settings_disabled"), 503
                if request.method == "DELETE" and profile_id is not None:
                    store.delete(profile_id)
                    return "", 204
                if request.method == "POST" and profile_id is not None:
                    client = _client(store.get(profile_id), OpenAICompatibleChat, 64, probe=True)
                    payload = client._payload(
                        "Reply with the single word OK.", "Connection test.", 0
                    )
                    try:
                        answer, _ = _with_deadline(
                            partial(client._chat, payload, client.timeout), client.timeout, "probe"
                        )
                        if not answer.strip():
                            raise ValueError
                    except ValueError:
                        return jsonify(error="provider_test_failed"), 502
                    return jsonify(ok=True)
                body = ProfileInput.model_validate(request.get_json(silent=True))
                return jsonify(
                    store.save(body, profile_id).public()
                ), 201 if profile_id is None else 200
            except KeyError:
                return jsonify(error="provider_not_found"), 404
            except (OSError, ValueError, RecursionError):
                # Discard Pydantic details and user-controlled field names at this boundary.
                return jsonify(error="invalid_provider_settings"), 400
