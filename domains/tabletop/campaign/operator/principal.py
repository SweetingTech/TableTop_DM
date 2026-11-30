"""Dedicated service actor identity and fixed, world-scoped operator grants."""

from __future__ import annotations

import uuid
from typing import TYPE_CHECKING, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from kernel.contracts import Actor, ActorKind
from kernel.errors import AuthorizationDenied

if TYPE_CHECKING:
    from kernel.application import SimulationApplication

OPERATOR_ROLE = "CAMPAIGN_OPERATOR"
OPERATOR_NAME = "Campaign DM"
OPERATE = "campaign.operator"
REVISE = "campaign.operator.revise"
GRANT_AUTHORITY = "canonical.promote"
MANAGEMENT = frozenset(
    {
        OPERATE,
        "world.read",
        "world.read.all",
        "action.propose",
        "action.commit",
        "entity.create",
        "entity.control",
        "entity.act",
        "faction.manage",
        "divine.invoke",
    }
)
REVISION = frozenset(
    {REVISE, "run.branch", "mind.read.all", "mind.write.all", "entity.read.secret"}
)


class OperatorGrant(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    enabled: bool = Field(strict=True)
    allow_revision: bool = Field(default=False, strict=True)

    @model_validator(mode="after")
    def revision_requires_enabled(self) -> Self:
        if self.allow_revision and not self.enabled:
            raise ValueError("revision authority requires an enabled campaign operator")
        return self

    def capabilities(self) -> frozenset[str]:
        if not self.enabled:
            return frozenset()
        return MANAGEMENT | REVISION if self.allow_revision else MANAGEMENT


class OperatorGrantStatus(OperatorGrant):
    world_id: uuid.UUID
    actor_id: uuid.UUID


def principal_id(world_id: uuid.UUID) -> uuid.UUID:
    return uuid.uuid5(world_id, "tabletop-dm:campaign-operator:v1")


def grant_status(world_id: uuid.UUID, authority: Actor | None) -> OperatorGrantStatus:
    capabilities = authority.capabilities if authority is not None else frozenset()
    enabled = authority is not None and OPERATOR_ROLE in authority.roles and OPERATE in capabilities
    return OperatorGrantStatus(
        world_id=world_id,
        actor_id=principal_id(world_id),
        enabled=enabled,
        allow_revision=enabled and REVISE in capabilities,
    )


def require_service_principal(world_id: uuid.UUID, actor: Actor) -> None:
    if (
        actor.kind is not ActorKind.AGENT
        or actor.actor_id != principal_id(world_id)
        or OPERATOR_ROLE not in actor.roles
        or OPERATE not in actor.capabilities
    ):
        raise AuthorizationDenied("this world has not granted campaign operator authority")


def configure_reference(
    source: SimulationApplication, world_id: uuid.UUID, grantor: uuid.UUID, grant: OperatorGrant
) -> OperatorGrantStatus:
    def configure() -> OperatorGrantStatus:
        if GRANT_AUTHORITY not in source.authority(world_id, grantor).capabilities:
            raise AuthorizationDenied(
                "operator grants require administrator authority in this world"
            )
        identity = principal_id(world_id)
        prior = source.world_authorities.get((world_id, identity))
        if identity not in source.actors:
            source.create_actor(OPERATOR_NAME, ActorKind.AGENT, set(), set(), actor_id=identity)
        actor = source.actors[identity]
        if actor.kind is not ActorKind.AGENT or actor.display_name != OPERATOR_NAME:
            raise AuthorizationDenied("campaign operator identity is unavailable")
        authority = source.grant_authority(
            world_id,
            identity,
            roles={OPERATOR_ROLE},
            capabilities=grant.capabilities(),
            controlled_entity_ids=prior.controlled_entity_ids if prior is not None else frozenset(),
        )
        return grant_status(world_id, authority)

    return source.read_reference(configure)
