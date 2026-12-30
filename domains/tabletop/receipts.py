"""Public receipt presentation; internal projection deltas remain replay evidence."""

from __future__ import annotations

from typing import Any

from domains.tabletop.campaign.divine_interventions import DEITIES, PETITIONS
from domains.tabletop.campaign.faction_plans import FACTIONS, PLANS, STOCKS
from domains.tabletop.campaign.protection import INTERVENTIONS, PROTECTIONS
from domains.tabletop.campaign.setup import DEFINITION
from domains.tabletop.campaign.story import DIRECTOR, STORY
from domains.tabletop.world_time import CLOCK
from kernel.contracts import CommandResult

PRIVATE_PROJECTIONS = frozenset(
    {
        "tabletop.quest_contracts",
        "tabletop.spatial.voices",
        "tabletop.checks",
        "tabletop.harbor_shipment",
        "tabletop.convoys",
        "tabletop.trade_offers",
        "tabletop.parties",
        "tabletop.creatures",
        "tabletop.party_invitations",
        FACTIONS,
        PLANS,
        STOCKS,
        DEITIES,
        PETITIONS,
        STORY,
        DIRECTOR,
        INTERVENTIONS,
        PROTECTIONS,
    }
)


def present_command_result(result: CommandResult, *, include_private: bool) -> dict[str, Any]:
    if include_private:
        return result.model_dump(mode="json")
    campaign_setup = any(
        delta.projection in (DEFINITION, "tabletop.harbor_shipment", "tabletop.convoys")
        for delta in result.deltas
    )
    private = {
        index
        for index, delta in enumerate(result.deltas)
        if campaign_setup
        or delta.projection in PRIVATE_PROJECTIONS
        or ("creature" in result.domain_tags and delta.projection == "tabletop.entities")
        or (not result.accepted and delta.projection == CLOCK)
    }
    return result.model_dump(
        mode="json",
        exclude={
            "deltas": private,
            "result": {"faction_outcomes", "divine_outcomes", "story_outcomes"},
        },
    )
