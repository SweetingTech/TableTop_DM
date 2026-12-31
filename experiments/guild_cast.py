"""Role-local inference and accounting for the opt-in Guild Master lab."""

from __future__ import annotations

import json
import os
import time
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

import httpx

from experiments.guild_thinking import Bucket

Data = dict[str, Any]


def utc() -> str:
    return datetime.now(UTC).isoformat(timespec="milliseconds")


class Fault(Exception):
    """Only sanitized failure classifications may leave the provider."""


def provider(model: str, system: str, payload: Data, limit: int, row: Data) -> str:
    try:
        result = httpx.post(
            "https://openrouter.ai/api/v1/chat/completions",
            headers={"Authorization": "Bearer " + os.environ["OPENROUTER_API_KEY"]},
            json={
                "model": model,
                "messages": [
                    {"role": "system", "content": system},
                    {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
                ],
                "max_tokens": limit,
                "reasoning": {"effort": "minimal"},
            },
            timeout=32,
        )
        data = result.json()
        usage = data.get("usage") or {}
        row.update(
            resolved=data.get("model"),
            provider=data.get("provider"),
            cost=usage.get("cost"),
            input=usage.get("prompt_tokens"),
            output=usage.get("completion_tokens"),
        )
        if "error" in data or not result.is_success:
            err = data.get("error") or {}
            code = str(err.get("code", result.status_code))
            if code == "429":
                raise Fault("rate limit")
            if code in ("408", "504"):
                raise Fault("timeout")
            if "context" in str(err.get("message", "")).lower():
                raise Fault("context")
            raise Fault("HTTP " + (code if code.isdecimal() else "error"))
        if not data.get("choices"):
            raise Fault("empty")
        choice = data["choices"][0]
        row["finish"] = choice.get("finish_reason")
        if row["finish"] == "length":
            raise Fault("length")
        return choice["message"].get("content") or ""
    except httpx.TimeoutException:
        raise Fault("timeout") from None
    except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError):
        raise Fault("transport") from None


def decode(value: str) -> Data:
    try:
        data = json.loads(value.strip().removeprefix("```json").strip("` \n\r"))
        if isinstance(data, dict):
            return data
    except (ValueError, AttributeError):
        pass
    raise Fault("invalid JSON")


@dataclass
class Role:
    """One instance per game and seat. A switch never replaces the private state."""

    name: str
    pair: tuple[str, str]
    available: set[str]
    log: Callable[[Data], None]
    send: Callable[[str, str, Data, int, Data], str] = provider
    index: int = 0
    limits: dict[str, Bucket] | None = None

    def decide(
        self,
        system: str,
        request: Callable[[bool], Data],
        valid: Callable[[Data], bool],
        last_event: str | None,
        fresh: Callable[[], bool],
        stop: Callable[[], bool],
        *,
        phase: str = "decision",
        limit: int = 1100,
    ) -> tuple[Data, str] | None:
        correction = ""
        compact = False
        while self.index < 2 and not stop():
            model = self.pair[self.index]
            counts: Counter[str] = Counter()
            reason = "unlisted"
            if model in self.available:
                for _ in range(5):
                    if stop():
                        return None
                    data = dict(request(compact))
                    delay = (
                        self.limits[model].reserve() if self.limits and model in self.limits else 0
                    )
                    if delay:
                        self.log(
                            dict(
                                kind="provider_wait",
                                role=self.name,
                                model=model,
                                at=utc(),
                                seconds=delay,
                            )
                        )
                        until = time.monotonic() + delay
                        while time.monotonic() < until:
                            if stop():
                                return None
                            time.sleep(max(0, min(0.1, until - time.monotonic())))
                        if stop():
                            return None
                    if correction:
                        data["correction"] = correction
                    call: Data = dict(
                        kind="call",
                        phase=phase,
                        role=self.name,
                        model=model,
                        tier=self.index,
                        at=utc(),
                        call=uuid4().hex,
                        last_event=last_event,
                        cost=None,
                    )
                    start = time.monotonic()
                    try:
                        response = decode(
                            self.send(
                                model, system, data, 2400 if counts["length"] else limit, call
                            )
                        )
                        if not valid(response):
                            raise Fault("invalid action")
                        call["status"] = "ok"
                        return response, call["call"]
                    except Fault as exc:
                        reason = str(exc)
                        counts[reason] += 1
                        call["status"] = reason
                        if reason == "budget stop":
                            return None
                        if (
                            reason == "rate limit"
                            and self.limits
                            and model in self.limits
                            and counts[reason] == 1
                        ):
                            continue
                        if reason == "timeout" and counts[reason] == 1:
                            if not fresh():
                                return None
                            continue
                        if reason == "context" and not compact:
                            compact = True
                            continue
                        if reason == "length" and counts[reason] == 1:
                            continue
                        if reason in ("invalid JSON", "invalid action") and counts[reason] <= 2:
                            if not fresh():
                                return None
                            correction = (
                                "Rejected. Return one JSON object using only available options."
                            )
                            continue
                        break
                    finally:
                        call.update(ended=utc(), elapsed=round(time.monotonic() - start, 3))
                        self.log(call)
            self.index += 1
            self.log(
                dict(
                    kind="switch",
                    role=self.name,
                    at=utc(),
                    prior=model,
                    reason=reason,
                    last_event=last_event,
                    pending="no submission",
                    replacement=self.pair[1] if self.index == 1 else None,
                )
            )
        return None
