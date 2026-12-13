"""Private, opt-in provider profiles. The app writes; workers read fresh snapshots."""

from __future__ import annotations

import json
import os
import re
import stat
import tempfile
import threading
import uuid
from pathlib import Path
from typing import Annotated, Any, Literal, Self

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    SecretStr,
    StringConstraints,
    field_validator,
    model_validator,
)

Kind = Literal["OLLAMA", "LM_STUDIO", "OPENROUTER", "CUSTOM"]
Role = Literal["operator", "creation", "dialogue", "deliberation"]
_OPENROUTER = "https://openrouter.ai/api/v1"
_LOCAL = {"localhost", "127.0.0.1", "[::1]", "host.docker.internal"}
_PRIVATE_SUFFIXES = (
    ".local",
    ".localhost",
    ".localdomain",
    ".internal",
    ".lan",
    ".home",
    ".corp",
    ".intranet",
    ".private",
    ".arpa",
    ".onion",
    ".invalid",
)
_WRITE_LOCK = threading.Lock()
_MAX_BYTES = 1024 * 1024
_URL = re.compile(
    r"(https?)://(\[::1\]|[a-zA-Z0-9.-]+)(?::([1-9][0-9]{0,4}))?((?:/[a-zA-Z0-9._~-]+)*)/?"
)
_DNS_LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")


def _endpoint(kind: Kind, url: str) -> str:
    # Check syntax without resolving DNS or contacting the provider.
    match = _URL.fullmatch(url)
    if match is None:
        raise ValueError("Use a provider base URL without credentials, query or fragment")
    scheme, host, port, path = match.groups()
    host = host.lower()
    if (port and int(port) > 65535) or any(part in {".", ".."} for part in path.split("/")):
        raise ValueError("Invalid provider port or path")
    endpoint = f"{scheme}://{host}" + (f":{port}" if port else "") + path
    if kind in {"OLLAMA", "LM_STUDIO"}:
        if host not in _LOCAL or path != "/v1":
            raise ValueError("Local providers require a loopback or Docker host and /v1")
    elif kind == "OPENROUTER":
        if endpoint != _OPENROUTER:
            raise ValueError("Use the fixed OpenRouter endpoint")
    else:
        labels = host.split(".")
        if (
            scheme != "https"
            or len(host) > 253
            or len(labels) < 2
            or host.endswith(_PRIVATE_SUFFIXES)
            or not re.fullmatch("[a-z]{2,63}", labels[-1])
            or not all(_DNS_LABEL.fullmatch(label) for label in labels)
        ):
            raise ValueError("Custom providers require a public HTTPS hostname")
    return endpoint


class _Settings(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
    kind: Kind
    model: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
    base_url: str = Field(max_length=512, repr=False)
    api_key: SecretStr = Field(repr=False, exclude=True)

    @field_validator("name", "model")
    @classmethod
    def plain(cls, value: str) -> str:
        if not value.isprintable():
            raise ValueError("Use plain text for provider names and models")
        return value

    @field_validator("api_key")
    @classmethod
    def valid_key(cls, secret: SecretStr) -> SecretStr:
        if not re.fullmatch(r"[!-~]{0,4096}", secret.get_secret_value()):
            raise ValueError("Invalid provider credential")
        return secret


class ProfileInput(_Settings):
    base_url: str = Field(default="", max_length=512, repr=False)
    api_key: SecretStr = Field(default=SecretStr(""), repr=False, exclude=True)
    roles: list[Role] = Field(default_factory=list, max_length=4)

    @field_validator("api_key", mode="before")
    @classmethod
    def empty_key(cls, value: Any) -> Any:
        return "" if value is None else value

    @field_validator("roles")
    @classmethod
    def unique_roles(cls, roles: list[Role]) -> list[Role]:
        if len(set(roles)) != len(roles):
            raise ValueError("Choose each provider role once")
        return roles


class Profile(_Settings):
    model_config = ConfigDict(frozen=True)
    id: uuid.UUID
    roles: tuple[Role, ...]

    @model_validator(mode="after")
    def valid(self) -> Self:
        if _endpoint(self.kind, self.base_url) != self.base_url:
            raise ValueError("Invalid stored provider URL")
        if len(set(self.roles)) != len(self.roles):
            raise ValueError("Duplicate provider role")
        if self.kind in {"OPENROUTER", "CUSTOM"} and not self.api_key.get_secret_value():
            raise ValueError("Enter an API key for this provider and endpoint")
        return self

    def public(self) -> dict[str, Any]:
        return {
            "id": str(self.id),
            "name": self.name,
            "kind": self.kind,
            "base_url": self.base_url,
            "model": self.model,
            "roles": list(self.roles),
            "has_key": bool(self.api_key.get_secret_value()),
        }


def _unique_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    values = dict(pairs)
    if len(values) != len(pairs):
        raise ValueError("Duplicate field")
    return values


class ProviderStore:
    def __init__(self, directory: Path | None):
        self._file = directory / "profiles.json" if directory is not None else None
        docker = os.getenv("TTDM_PROVIDER_DOCKER") == "1" or Path("/.dockerenv").is_file()
        host = "host.docker.internal" if docker else "127.0.0.1"
        self.presets = {
            "OLLAMA": f"http://{host}:11434/v1",
            "LM_STUDIO": f"http://{host}:1234/v1",
            "OPENROUTER": _OPENROUTER,
        }

    @property
    def enabled(self) -> bool:
        return self._file is not None

    def _read(self) -> dict[uuid.UUID, Profile]:
        path = self._file
        if path is None:
            return {}
        try:
            if path.parent.is_symlink() or path.is_symlink():
                raise ValueError
            if not stat.S_ISREG(path.stat().st_mode):
                raise ValueError
            with path.open("rb") as stream:
                info = os.fstat(stream.fileno())
                # A concurrent atomic replacement can unlink our open snapshot.
                # A second hard link, however, would expose this private file.
                if info.st_nlink > 1 or (
                    os.name == "posix" and stat.S_IMODE(info.st_mode) != 0o600
                ):
                    raise ValueError
                content = stream.read(_MAX_BYTES + 1)
            if len(content) > _MAX_BYTES:
                raise ValueError
            data = json.loads(content, object_pairs_hook=_unique_keys)
            if (
                not isinstance(data, dict)
                or set(data) != {"version", "profiles"}
                or type(data["version"]) is not int
                or data["version"] != 1
                or not isinstance(data["profiles"], list)
            ):
                raise ValueError
            profiles: dict[uuid.UUID, Profile] = {}
            assigned: set[str] = set()
            for row in data["profiles"]:
                profile = Profile.model_validate(row)
                if profile.id in profiles or assigned.intersection(profile.roles):
                    raise ValueError
                profiles[profile.id] = profile
                assigned.update(profile.roles)
            return profiles
        except FileNotFoundError:
            return {}
        except (OSError, ValueError, RecursionError):
            raise ValueError("Cannot read private provider settings") from None

    def _write(self, profiles: dict[uuid.UUID, Profile]) -> None:
        path = self._file
        if path is None:
            raise ValueError("Provider settings are disabled")
        rows = [
            {**profile.model_dump(mode="json"), "api_key": profile.api_key.get_secret_value()}
            for profile in profiles.values()
        ]
        data = json.dumps({"version": 1, "profiles": rows}, separators=(",", ":")).encode()
        if len(data) > _MAX_BYTES:
            raise ValueError("Provider settings exceed the storage limit")
        try:
            path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            temporary = None
            try:
                with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
                    temporary = Path(stream.name)
                    temporary.chmod(0o600)
                    stream.write(data)
                    stream.flush()
                    os.fsync(stream.fileno())
                os.replace(temporary, path)
            finally:
                if temporary is not None:
                    temporary.unlink(missing_ok=True)
        except OSError:
            raise ValueError("Cannot save private provider settings") from None

    def list_profiles(self) -> list[dict[str, Any]]:
        return [profile.public() for profile in self._read().values()]

    def get(self, profile_id: uuid.UUID) -> Profile:
        return self._read()[profile_id]

    def selected(self, role: str) -> Profile | None:
        return next((profile for profile in self._read().values() if role in profile.roles), None)

    def assignments(self) -> dict[Role, Profile]:
        """Resolve roles together so an in-flight decision uses one saved version."""
        return {role: row for row in self._read().values() for role in row.roles}

    def save(self, body: ProfileInput, profile_id: uuid.UUID | None = None) -> Profile:
        if not self.enabled:
            raise ValueError("Provider settings are disabled")
        with _WRITE_LOCK:
            profiles = self._read()
            prior = profiles[profile_id] if profile_id is not None else None
            endpoint = _endpoint(body.kind, body.base_url or self.presets.get(body.kind, ""))
            key = body.api_key
            if (
                prior
                and prior.kind == body.kind
                and prior.base_url == endpoint
                and not key.get_secret_value()
            ):
                key = prior.api_key
            profile = Profile(
                id=profile_id or uuid.uuid4(),
                name=body.name,
                model=body.model,
                kind=body.kind,
                base_url=endpoint,
                api_key=key,
                roles=tuple(body.roles),
            )
            for identity, other in profiles.items():
                if set(other.roles).intersection(profile.roles):
                    roles = tuple(role for role in other.roles if role not in profile.roles)
                    profiles[identity] = other.model_copy(update={"roles": roles})
            profiles[profile.id] = profile
            self._write(profiles)
            return profile

    def delete(self, profile_id: uuid.UUID) -> None:
        if not self.enabled:
            raise ValueError("Provider settings are disabled")
        with _WRITE_LOCK:
            profiles = self._read()
            del profiles[profile_id]
            self._write(profiles)
