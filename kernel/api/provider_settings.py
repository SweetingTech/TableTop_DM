"""Administrator-only model routing. Independent A2A peers supply their own decisions."""

from __future__ import annotations

import os
import re
import threading
import time
import uuid
from collections.abc import Callable
from dataclasses import replace
from functools import partial
from pathlib import Path
from typing import TypeVar

from flask import Flask, jsonify, request
from pydantic import SecretStr

from cognition.agent_creation import configured_author
from cognition.openai_compatible import (
    OpenAICompatibleChat,
    OpenAICompatibleDeliberation,
    OpenAICompatibleDialogue,
    OpenAICompatibleOperator,
    _with_deadline,
)
from cognition.provider_settings import Profile, ProfileInput, ProviderStore, Role
from identity.models import AuthenticatedUser
from identity.service import IdentityService
from kernel.lantern.routing import STUDIO, studio_model

API = "/api/v2/admin/ai-providers"
ROUTER_REF = "openrouter:"
LOCAL_REF = "env:ollama"
MODEL_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*/[A-Za-z0-9][A-Za-z0-9._-]*(?::[A-Za-z0-9_-]+)?")
_Chat = TypeVar("_Chat", bound=OpenAICompatibleChat)


def _client(
    profile: Profile,
    chat: type[_Chat],
    tokens: int,
    *,
    probe: bool = False,
    on_unavailable: Callable[[], None] | None = None,
) -> _Chat:
    # Spark counts reasoning against the completion limit. Even the short probe
    # can end with an empty message at 64 tokens. Keep other transports unchanged.
    spark = profile.kind == "OPENROUTER" and profile.model in {
        "meta/muse-spark-1.1",
        "meta/muse-spark-1.3",
        "meta/muse-ember-1.1:free",
        "meta/muse-ember-1.1",
    }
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
        on_unavailable=on_unavailable,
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
        self._lock = threading.Lock()
        self._offline: dict[tuple[uuid.UUID, str], float] = {}

    def _default(self, role: Role) -> Profile | None:
        setting = "DM" if role in {"operator", "creation"} else "BASE"
        model = os.getenv(f"TTDM_OPENROUTER_{setting}_MODEL", "").strip()
        return self._router_profile(model, (role,))

    def _router_profile(self, model: str, roles: tuple[Role, ...]) -> Profile | None:
        key = os.getenv("OPENROUTER_API_KEY", "").strip()
        if not model or not key:
            return None
        return Profile(
            id=uuid.uuid5(uuid.NAMESPACE_URL, f"ttdm:openrouter:{model}"),
            name="OpenRouter default",
            kind="OPENROUTER",
            model=model,
            base_url=self.store.presets["OPENROUTER"],
            api_key=SecretStr(key),
            roles=roles,
        )

    def lantern_options(self) -> dict[str, str | bool]:
        """Only public routing information. No stored credentials or editable endpoints."""
        router = bool(os.getenv("OPENROUTER_API_KEY", "").strip())
        local = os.getenv("TTDM_OLLAMA_FALLBACK_MODEL", "").strip()
        studio = studio_model()

        def default(setting: str) -> str:
            model = os.getenv(f"TTDM_OPENROUTER_{setting}_MODEL", "").strip()
            if router and self.router_ref(ROUTER_REF + model):
                return ROUTER_REF + model
            return STUDIO if studio else LOCAL_REF if local else "rules"

        options: dict[str, str | bool] = dict(
            router=router, local=local, dm=default("DM"), player=default("BASE")
        )
        if studio:
            options["studio"] = studio
        return options

    @staticmethod
    def router_ref(ref: str) -> bool:
        model = ref.removeprefix(ROUTER_REF)
        return (
            ref.startswith(ROUTER_REF)
            and len(model) <= 120
            and MODEL_ID.fullmatch(model) is not None
            and not model.lower().startswith("sk-")
        )

    def lantern(self, ref: str) -> OpenAICompatibleChat | None:
        """Resolve only the requested route. The table controls the next observation."""
        if ref == LOCAL_REF:
            return self._local(OpenAICompatibleChat, 480)
        if ref == STUDIO:
            model = studio_model()
            if not model:
                return None
            return OpenAICompatibleChat(
                base_url=self.store.presets["LM_STUDIO"],
                model_version=model,
                runtime_kind="LOCAL_LLM",
                token_parameter="max_tokens",
                max_tokens=480,
                timeout=30,
                glimmer_direct="muse-glimmer" in model.lower(),
            )
        if self.router_ref(ref):
            row = self._router_profile(ref.removeprefix(ROUTER_REF), ())
        else:
            try:
                row = self.store.get(uuid.UUID(ref))
            except (KeyError, ValueError):
                return None
        if not row:
            return None
        client = _client(row, OpenAICompatibleChat, 480)
        if row.kind == "LM_STUDIO" and "muse-glimmer" in row.model.lower():
            return replace(client, glimmer_direct=True)
        if row.kind == "OPENROUTER":
            # Keep the turn budget for a structured action and optional speech.
            if row.model in {
                "nvidia/nemotron-3.5-lightning",
                "deepseek/deepseek-v4-flash",
                "tencent/hy4.1-flash",
            }:
                return replace(client, reasoning_effort="none", max_tokens=960)
            # Leave room for the response after the reasoning tokens.
            if row.model in {
                "nvidia/nemotron-3-nano-30b-a3b",
                "openai/gpt-oss-20b",
                "qwen/qwen3.7-flash",
                "z-ai/glm-5.3-flash",
            }:
                return replace(client, reasoning_effort="low", max_tokens=960)
        return client

    def _local(self, chat: type[_Chat], tokens: int) -> _Chat | None:
        model = os.getenv("TTDM_OLLAMA_FALLBACK_MODEL", "").strip()
        if not model:
            return None
        return chat(
            base_url=self.store.presets["OLLAMA"],
            model_version=model,
            runtime_kind="LOCAL_LLM",
            token_parameter="max_tokens",
            max_tokens=tokens,
            timeout=30,
        )

    def _route(self, row: Profile | None, chat: type[_Chat], tokens: int) -> _Chat | None:
        if row is None:
            return None
        fallback = os.getenv("TTDM_OLLAMA_FALLBACK_MODEL", "").strip()
        if row.kind != "OPENROUTER" or not fallback:
            return _client(row, chat, tokens)
        # Select before starting a decision so the original budget, model and
        # runtime attribution remain accurate. Never replay an uncertain call.
        identity = (row.id, row.model)
        with self._lock:
            offline = self._offline.get(identity, 0) > time.monotonic()
        if offline:
            return self._local(chat, tokens)

        def unavailable() -> None:
            now = time.monotonic()
            with self._lock:
                self._offline = {k: v for k, v in self._offline.items() if v > now}
                self._offline[identity] = now + 120

        return _client(row, chat, tokens, on_unavailable=unavailable)

    def author(self) -> OpenAICompatibleChat | None:
        # Character reservations pin a single author across retries.
        row = self.store.selected("creation") or self._default("creation")
        return _client(row, OpenAICompatibleChat, 512) if row else configured_author()

    def characters(
        self,
    ) -> tuple[OpenAICompatibleDialogue | None, OpenAICompatibleDeliberation | None]:
        rows = self.store.assignments()
        return (
            self._route(
                rows.get("dialogue") or self._default("dialogue"), OpenAICompatibleDialogue, 256
            ),
            self._route(
                rows.get("deliberation") or self._default("deliberation"),
                OpenAICompatibleDeliberation,
                512,
            ),
        )

    def operator(self, default: OpenAICompatibleOperator | None) -> OpenAICompatibleOperator | None:
        try:
            row = self.store.selected("operator") or self._default("operator")
        except ValueError:
            # Keep the worker alive. A damaged snapshot must not reroute requests.
            return None
        return self._route(row, OpenAICompatibleOperator, 1024) or default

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
