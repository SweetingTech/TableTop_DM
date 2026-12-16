"""Free-play pacing from committed events. The director can offer work, never take it."""

from __future__ import annotations

from dataclasses import dataclass

from kernel.lantern.game import CAST, EAST, FOE, INN, SITES, identity
from kernel.lantern.records import Scene
from kernel.lantern.transport import Data


@dataclass(frozen=True)
class Lead:
    title: str
    clue: str
    first: str
    second: str
    after: str = ""

    def offer(self, s: Data) -> Data:
        def search(site: str) -> Data:
            x, y = SITES[site]
            return dict(kind="MOVE", description=f"Investigate {site}", zone_id=s["zone"], x=x, y=y)

        return dict(
            giver_id=identity(s, "Mira"),
            alternate_giver_ids=[identity(s, FOE)],
            title=self.title,
            description=f"{self.clue} Report to Mira at {INN} or Rusk at {EAST}.",
            objectives=[search(self.first)],
            alternate_approaches=[
                dict(title="Take a different trail", objectives=[search(self.second)])
            ],
            reward_gold=1,
        )


# The director chooses which rumor gets backing. A later offer requires an actual
# turn-in, not a conversation, a visit before acceptance, or a model's assertion.
LEADS = {
    "signal": Lead(
        "The drowned bell",
        "A bell rings under the breakwater at low tide.",
        "Breakwater",
        "Tide Stair",
    ),
    "ledger": Lead(
        "The missing shift",
        "The night watch roster is short a page.",
        "Wardens' Quay",
        "Market Arch",
    ),
    "iron": Lead(
        "The broken chain",
        "A chain on the sluice gate bears a smith's mark.",
        "Harbor Forge",
        "East Culvert",
    ),
    "boat": Lead(
        "No lights on the water",
        "A boatman is asking about a dark skiff.",
        "East Road",
        "Carters' Gate",
        "signal",
    ),
    "wages": Lead(
        "An unpaid debt",
        "The tannery owes the night crew a week's pay.",
        "Tannery Yard",
        "Kitchen Steps",
        "ledger",
    ),
    "gate": Lead(
        "The spare key",
        "The lock keeper borrowed a key before the flood.",
        "Sluice Works",
        "Harbor Forge",
        "iron",
    ),
}


def pacing(s: Data, scene: Scene) -> str:
    """Debounce even when nobody acts. Distinguish backtracking from task progress."""
    last = s.get("direction", {})
    elapsed = s["turn"] - last.get("turn", 0)
    if elapsed < len(CAST):
        return ""
    if last and last.get("tasks") != scene.quests:
        return "task changed"
    recent = [
        e
        for e in s.get("feed", [])
        if e["id"] > max(s.get("start", 0), last.get("through", 0)) and e["name"] in CAST
    ][-36:]
    if any(
        e["kind"] in {"tabletop.campaign.choose", "tabletop.quest.claim", "tabletop.quest.accept"}
        for e in recent
    ):
        return "decision"
    cells = [
        (e["name"], e["position"]["x"], e["position"]["y"]) for e in recent if e.get("position")
    ]
    if elapsed >= 12 and len(cells) - len(set(cells)) >= 3:
        return "circling"
    if elapsed >= 12 and not cells:
        return "stalled"
    if elapsed >= 24:
        return "no new resolution"
    return ""


def possibilities(scene: Scene) -> dict[str, Lead]:
    active = sum(scene.quests.get(lead.title) == "OFFERED" for lead in LEADS.values())
    if active >= 2 or scene.purse < 1 or not scene.players["Mira"].ready:
        return {}
    return {
        key: lead
        for key, lead in LEADS.items()
        if lead.title not in scene.quests
        and (not lead.after or scene.quests.get(LEADS[lead.after].title) == "CLAIMED")
    }


def speaker(scene: Scene, previous: str) -> str | None:
    # This is scheduling, not evidence for the speaker. Actual speech still uses
    # the kernel's event-time hearing and language tests.
    scores = {
        name: sum(scene.players[name].position.nearby(scene.players[n].position, 16) for n in CAST)
        for name in ("Mira", FOE)
        if scene.players[name].ready
    }
    return max(
        (n for n in scores if scores[n]), key=lambda n: (scores[n], n != previous), default=None
    )


def brief(scene: Scene, name: str, reason: str, offers: dict[str, Lead], last: Data) -> Data:
    known = {k: scene.quests[v.title] for k, v in LEADS.items() if v.title in scene.quests}
    return dict(
        name=name,
        pacing=reason,
        goal="As DM choose a fresh optional lead suited to the harbor mystery when play stalls. "
        "A lead posts work with Mira and Rusk. Otherwise say one in-character line as the speaker "
        "to answer a question or mention posted work. WAIT if they are making progress. "
        "Use only heard speech and posted rumors. Do not reveal pacing, invent results, "
        "move anybody, assign work or claim the crew has been found.",
        new_leads={k: [v.clue, v.first, v.second] for k, v in offers.items()},
        posted_work={
            LEADS[k].title: [LEADS[k].clue, LEADS[k].first, LEADS[k].second]
            for k, status in known.items()
            if status == "OFFERED"
        },
        heard=scene.heard[name][-5:],
        avoid_repeating=last.get("lines", {}).get(name, []),
    )


def assignment(view: Data) -> str:
    """Only the player's own accepted handouts, including the original two maps."""
    for task in view["your_tasks"]:
        if task["status"] != "READY":
            continue
        return "Report back for your earned reward. " + (
            f"Mira at {INN} or Rusk at {EAST} can receive you."
            if task["title"] in {v.title for v in LEADS.values()}
            else f"Find Mira at {INN}."
        )
    for task in view["your_tasks"]:
        old_maps = {
            "Find the Missing Sluice Crew": "East Culvert",
            "Find the Blue Lantern": "(1, -1) near the hearth",
        }
        if task["title"] in old_maps:
            return "Your map marks " + old_maps[task["title"]] + "."
        return "You accepted work. Follow one of its objectives before taking another."
    if view["nearby_offers"]:
        return "Consider accepting an offer that fits your motives before leaving."
    return ""
