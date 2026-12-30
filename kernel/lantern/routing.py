"""Health of the table's selected models, scoped to a private table checkpoint."""

from __future__ import annotations

import os
import time
from collections.abc import Callable

from cognition.openai_compatible import OpenAICompatibleChat, ProviderRequestError
from kernel.lantern.transport import Data, Pending

LOCAL = "env:ollama"
STUDIO = "env:lmstudio"


def studio_model() -> str:
    model = os.getenv("TTDM_LM_STUDIO_FALLBACK_MODEL", "").strip()
    return model if len(model) <= 120 and model.isprintable() else ""


# Only explicit route-level failures apply to other seats. Invalid output is
# contextual. Never penalize another character for a difficult prompt.
SHARED = {
    401: "Authentication failed",
    402: "Payment required",
    403: "Access restricted",
    404: "Model or route not found",
    410: "Model removed",
    429: "Rate limited",
}


def failure(exc: Exception) -> tuple[str, int, bool]:
    if isinstance(exc, ProviderRequestError):
        status = exc.http_status
        if status in SHARED:
            return SHARED[status], 120 if status == 429 else 300, True
        if exc.finish == "length":
            return "Output limit reached", 30, False
        if exc.finish == "content_filter":
            return "Response filtered", 60, False
        if exc.code == "provider_missing":
            return "Not configured", 60, True
        if exc.code == "provider_deadline" or status in (408, 504):
            return "Timed out", 30, False
        if (status and status >= 500) or exc.code == "provider_unavailable":
            return "Provider unavailable", 30, False
        if exc.code == "provider_rejected":
            return "Request rejected", 60, False
        return "Invalid response", 30, False
    if isinstance(exc, TimeoutError):
        return "Timed out", 30, False
    return "Invalid decision", 30, False


def record(s: Data, who: str, ref: str, model: str, exc: Exception | None = None) -> None:
    history = s.setdefault("model_health", {}).setdefault(who, {})
    stats = history.setdefault(ref, dict(attempts=0, failures=0, recent=[], reasons={}))
    stats["model"] = model
    stats["attempts"] += 1
    stats["recent"] = [*stats["recent"][-7:], int(exc is not None)]
    if exc is None:
        stats.update(retry_at=0, shared=False, streak=0)
        return
    reason, delay, shared = failure(exc)
    stats["failures"] += 1
    stats["reasons"][reason] = stats["reasons"].get(reason, 0) + 1
    streak = stats.get("streak", 0) + 1
    if streak >= 2 or (
        len(stats["recent"]) >= 4 and 2 * sum(stats["recent"]) >= len(stats["recent"])
    ):
        delay = max(delay, 120)
    if ref in {LOCAL, STUDIO} or who in s.get("local_only", []):
        delay = min(delay, 5 * min(streak, 6))
    now = time.time()
    stats.update(reason=reason, retry_at=now + delay, shared=shared, streak=streak)
    primary = history.get(s["models"][who])
    if ref == s.get("secondary", {}).get(who) and primary and primary.get("streak"):
        # A secondary timeout can outlast the first route's entire cooldown.
        # Leave a fresh observation window for local before probing primary again.
        primary["retry_at"] = max(primary["retry_at"], now + 30)
    s["errors"][who] = f"{model or 'Model'} · {reason}. Rechecking available routes."


def select(
    s: Data, who: str, backup: str | None, resolve: Callable[[str], OpenAICompatibleChat | None]
) -> tuple[str, OpenAICompatibleChat]:
    """Choose before the first request. Skip a disabled route without sending a prompt."""
    primary = s["models"][who]
    if primary in {"peer", "rules"}:
        raise Pending()
    local = primary in {LOCAL, STUDIO} or who in s.get("local_only", [])
    fallback = STUDIO if studio_model() else LOCAL
    refs = [primary] if local else [primary, backup, fallback]
    now = time.time()
    health = s.get("model_health", {})
    until: list[float] = []
    for ref in dict.fromkeys(refs):
        if not ref:
            continue
        retry_at = max(
            (
                rows[ref]["retry_at"]
                for name, rows in health.items()
                if ref in rows and (name == who or rows[ref].get("shared"))
            ),
            default=0,
        )
        if retry_at > now:
            until.append(retry_at)
            continue
        client = resolve(ref)
        if client is not None and (
            (ref == fallback and client.runtime_kind == "LOCAL_LLM")
            or (ref == primary and (not local or client.runtime_kind == "LOCAL_LLM"))
            or (ref == backup and client.runtime_kind == "HOSTED_LLM")
        ):
            return ref, client
        label = (
            "Local fallback"
            if ref in {LOCAL, STUDIO}
            else ref.removeprefix("openrouter:")
            if ref.startswith("openrouter:")
            else "Saved profile"
        )
        record(s, who, ref, label, ProviderRequestError("provider_missing", "missing profile"))
        until.append(s["model_health"][who][ref]["retry_at"])
    if until:
        seconds = max(1, int(min(until) - now + 0.99))
        s["errors"][who] = f"Waiting for available models. Next check in {seconds}s."
    raise Pending()
