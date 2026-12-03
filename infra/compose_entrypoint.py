"""Build connection URLs for the configured Compose service before executing it."""

from __future__ import annotations

import os
import sys
from collections.abc import Mapping
from typing import Literal, cast
from urllib.parse import quote

ComposeRole = Literal["migrate", "runtime"]


def _postgres_url(user: str, password: str, database: str) -> str:
    return (
        f"postgresql://{quote(user, safe='')}:{quote(password, safe='')}"
        f"@postgres:5432/{quote(database, safe='')}"
    )


def compose_environment(role: ComposeRole, source: Mapping[str, str]) -> dict[str, str]:
    environment = dict(source)
    if role == "migrate":
        if "DATABASE_ADMIN_URL" not in environment:
            environment["DATABASE_ADMIN_URL"] = _postgres_url(
                environment["POSTGRES_USER"],
                environment["POSTGRES_PASSWORD"],
                environment["POSTGRES_DB"],
            )
        return environment

    if "DATABASE_URL" not in environment:
        environment["DATABASE_URL"] = _postgres_url(
            environment["APP_DATABASE_USER"],
            environment["APP_DATABASE_PASSWORD"],
            environment["POSTGRES_DB"],
        )
    if "REDIS_URL" not in environment:
        password = quote(environment["REDIS_PASSWORD"], safe="")
        environment["REDIS_URL"] = f"redis://:{password}@redis:6379/0"
    return environment


def main() -> None:
    if len(sys.argv) < 3:
        raise SystemExit("Expected a Compose service role and command")
    role, *command = sys.argv[1:]
    if role != "migrate" and role != "runtime":
        raise SystemExit("Unsupported Compose service role")
    os.execvpe(command[0], command, compose_environment(cast(ComposeRole, role), os.environ))


if __name__ == "__main__":
    main()
