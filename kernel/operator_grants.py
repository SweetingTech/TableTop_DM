"""Persist one dedicated operator grant using the existing world authority tables."""

from __future__ import annotations

import uuid

from domains.tabletop.campaign.operator.principal import (
    GRANT_AUTHORITY,
    OPERATOR_NAME,
    OPERATOR_ROLE,
    OperatorGrant,
    OperatorGrantStatus,
    principal_id,
)
from kernel.database import transaction
from kernel.errors import AuthorizationDenied


class PostgresOperatorGrants:
    def __init__(self, dsn: str) -> None:
        self.dsn = dsn

    def configure(
        self, world_id: uuid.UUID, grantor: uuid.UUID, grant: OperatorGrant
    ) -> OperatorGrantStatus:
        identity = principal_id(world_id)
        world, actor = str(world_id), str(identity)
        with transaction(actor_id=grantor, dsn=self.dsn) as connection:
            with connection.cursor() as cursor:
                cursor.execute("SELECT sim.has_world_capability(%s, %s)", (world, GRANT_AUTHORITY))
                authorized = cursor.fetchone()
                if authorized is None or not authorized[0]:
                    raise AuthorizationDenied(
                        "operator grants require administrator authority in this world"
                    )
                cursor.execute(
                    """
                    INSERT INTO sim.actors(id,actor_kind,display_name) VALUES (%s,'AGENT',%s)
                    ON CONFLICT (id) DO NOTHING
                    """,
                    (actor, OPERATOR_NAME),
                )
                cursor.execute(
                    "SELECT actor_kind,display_name,is_active FROM sim.actors "
                    "WHERE id=%s FOR UPDATE",
                    (actor,),
                )
                if cursor.fetchone() != ("AGENT", OPERATOR_NAME, True):
                    raise AuthorizationDenied("campaign operator identity is unavailable")
                cursor.execute(
                    """
                    INSERT INTO sim.actor_roles(world_id,actor_id,role) VALUES (%s,%s,%s)
                    ON CONFLICT DO NOTHING
                    """,
                    (world, actor, OPERATOR_ROLE),
                )
                capabilities = sorted(grant.capabilities())
                cursor.execute(
                    "DELETE FROM sim.actor_capabilities WHERE (world_id,actor_id)=(%s,%s) "
                    "AND capability <> ALL(%s::text[])",
                    (world, actor, capabilities),
                )
                cursor.executemany(
                    """
                    INSERT INTO sim.actor_capabilities(world_id,actor_id,capability)
                    VALUES (%s,%s,%s) ON CONFLICT DO NOTHING
                    """,
                    [(world, actor, item) for item in capabilities],
                )
        return OperatorGrantStatus(world_id=world_id, actor_id=identity, **grant.model_dump())
