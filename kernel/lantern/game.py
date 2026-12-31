"""The Last Lantern recipe. Fresh identities and rolls for every new table."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
from uuid import NAMESPACE_URL, UUID, uuid4, uuid5

from domains.tabletop.portal import ABILITIES
from kernel.lantern.transport import Data, HostError, Table

INN = "Last Lantern Hearth"
EAST = "East Causeway"
FOE = "Rusk the Toll Collector"
TITLE = "The Last Lantern"
ROYAL = "Princess Elara"
CAPTAIN = "Road captain"
QUAY = "Wardens' Quay"
SITES = {
    INN: (0, 0),
    EAST: (5, -1),
    "Kitchen Steps": (0, -4),
    "Market Arch": (-4, 0),
    "Tide Stair": (1, 3),
    "Harbor Forge": (-7, 1),
    "East Culvert": (8, -2),
    "Breakwater": (10, 1),
    "Wardens' Quay": (5, 4),
    "Tannery Yard": (-4, -5),
    "Sluice Works": (0, -8),
    "East Road": (12, -4),
    "Carters' Gate": (-8, -4),
}

# The original playtest's actual sheet classes differ from some of the personal stories.
CAST = {
    "Nera": (
        "Human",
        "Cleric",
        "Scribe",
        "I left a life of assassination. My pursuers are in the city.",
        "Find the sluice crew before my pursuers do.",
        "I protect those trying to start over.",
        "412350",
        (-1, -1),
    ),
    "Torren": (
        "Gnome",
        "Cleric",
        "Acolyte",
        "I learned the forge among orcs and elves. My double-headed axe needs a smith.",
        "Find an honest smith.",
        "I remember the apprentices who took me in.",
        "420153",
        (-1, 0),
    ),
    "Lark": (
        "Dwarf",
        "Fighter",
        "Acolyte",
        "I make my living with songs, a quick smile and a quicker wit.",
        "Recruit a travelling healer.",
        "I look after strangers with nowhere to sleep.",
        "025143",
        (-2, 0),
    ),
    "Serev": (
        "Human",
        "Wizard",
        "Farmer",
        "Raised in the fields, I took a paladin's vow despite my infernal past.",
        "Keep our company safe.",
        "I owe my life to a hedge healer.",
        "324150",
        (-2, -1),
    ),
    "Cinder": (
        "Tiefling",
        "Rogue",
        "Sailor",
        "A bridge burned behind me and I survived. A failed summons brought me to the harbor.",
        "Follow the wet prints to their source.",
        "I never leave someone stranded.",
        "125430",
        (1, -1),
    ),
    "Vesper": (
        "Elf",
        "Ranger",
        "Guide",
        "I chart the edges of places. A failed summoning left me with a stranger on a tide stair.",
        "Map a safe path through the harbor.",
        "I watch the path behind Cinder.",
        "142305",
        (1, -2),
    ),
}


def concept(name: str) -> Data:
    species, role, background, story, motive, bond, order, _ = CAST[name]
    return dict(
        name=name,
        species=species,
        class_name=role,
        background=background,
        backstory=story,
        motive=motive,
        bond=bond,
        priorities=[ABILITIES[int(n)] for n in order],
    )


def fresh(user: str, actor: str, models: dict[str, str]) -> Data:
    return dict(
        id=uuid4().hex,
        owner=user,
        actor=actor,
        models=models,
        phase="Preparing",
        created=datetime.now(UTC).isoformat(),
        seats={},
        turn=0,
        history=[],
        errors={},
        markers={},
        status="Preparing the harbor",
    )


def identity(s: Data, key: str) -> str:
    return str(uuid5(UUID(s["id"]), key))


def path(s: Data) -> str:
    return "/dm/games/" + s["game"]


def beat_key(s: Data, beat: str) -> str:
    # Retain legacy keys on the original outing, even after an application upgrade.
    return f"{s['session']}:{beat}" if s.get("chapter", 1) > 1 else beat


def provision(api: Table, s: Data, save: Callable[[], None]) -> None:
    # Journal each reservation before creating its sheet. Retries use the same seat and dice.
    if "scope" not in s:
        w = api.call("POST", "/worlds", {"name": TITLE + " " + s["id"][:8]})
        s["scope"] = dict(
            world_id=w["world_id"], branch_id=w["canonical_branch_id"], run_id=w["current_run_id"]
        )
        save()
    world = s["scope"]["world_id"]
    if "game" not in s:
        s["game"] = api.call(
            "POST", "/dm/games", dict(world_id=world, name=TITLE, status="LOBBY", max_players=6)
        )["game_id"]
        save()
    for name in CAST:
        if name not in s["seats"]:
            reservation = dict(request_id=identity(s, name), display_name=name, provider="A2A")
            if s.get("models", {}).get(name, "rules") not in ("peer", "rules"):
                reservation["cadence"] = "responsive"
            res = api.call(
                "POST",
                path(s) + "/ai-players",
                reservation,
            )
            if not res.get("token"):
                raise HostError("One-time grant unavailable. Start a fresh table.")
            user = res["seat"]["user_id"]
            card = uuid5(UUID(user), "ttdm:agent-character")
            entity = str(uuid5(NAMESPACE_URL, f"tabletop-dm:character-entity:{world}:{card}"))
            s["seats"][name] = dict(key=res["token"], user=user, entity=entity)
            save()
        seat = s["seats"][name]
        if not seat.get("ready"):
            result = api.peer(seat["key"], {"op": "create", "character": concept(name)})
            if result["status"] != "READY":
                raise HostError("Character creation has not finished.")
            seat["ready"] = True
            save()
    if "executor" not in s:
        s["executor"] = api.call("PUT", f"/worlds/{world}/operator/principal", {"enabled": True})[
            "actor_id"
        ]
        save()
    seed(api, s)
    s.update(phase="Ready", status="Six travellers ready. Connect any visiting agents, then start.")
    save()


def seed(api: Table, s: Data) -> None:
    zone = identity(s, "district")
    s["zone"] = zone
    mira = identity(s, "Mira")
    foe = identity(s, FOE)

    def at(entity: str, x: int, y: int) -> Data:
        return dict(entity_id=entity, zone_id=zone, x=x, y=y)

    definition = dict(
        campaign_id=identity(s, "campaign"),
        title=TITLE,
        locations=[dict(zone_id=zone, name="Last Lantern District", live_voices=True)],
        residents=[
            dict(**at(mira, 0, -1), name="Mira", gold=20),
            dict(**at(foe, 6, -1), name=FOE, max_hp=6),
            dict(**at(identity(s, "Warden"), 0, 1), name="Lantern Warden"),
        ],
        placements=[at(s["seats"][name]["entity"], *spec[-1]) for name, spec in CAST.items()],
    )
    api.command(s, "campaign.setup", "campaign", {"definition": definition})
    api.command(
        s,
        "entity.set_controllers",
        "voices",
        {"changes": [{"entity_id": i, "controller_actor_id": s["actor"]} for i in (mira, foe)]},
    )
    for name, (x, y) in SITES.items():
        api.command(
            s,
            "entity.spawn",
            "site-" + identity(s, name),
            dict(
                entity_id=identity(s, name),
                name=name,
                entity_type="LANDMARK",
                public_state=dict(zone_id=zone, x=x, y=y),
            ),
        )
    clue = dict(
        kind="CLUE",
        text="Mira saw the crew carrying a blue lantern. She offers a map.",
        choices=[
            dict(
                choice_id="hear_mira",
                text="Ask Mira for the city map",
                ending="A promise to the harbor",
            ),
            dict(
                choice_id="leave_pub",
                text="Continue outside on your own",
                ending="A different course",
            ),
        ],
    )
    api.command(
        s,
        "campaign.configure_story",
        "story",
        {
            "definition": {
                "set_pieces": [
                    dict(
                        scene_id="blue_lantern",
                        title="Mira's Blue Lantern",
                        strength="OPPORTUNITY",
                        location_id=zone,
                        opens_seconds=1,
                        deadline_seconds=604800,
                        participants=[dict(entity_id=mira, role="INFORMANT")],
                        effect=clue,
                    )
                ]
            }
        },
    )
    for title, x, y in [("Find the Missing Sluice Crew", 8, -2), ("Find the Blue Lantern", 1, -1)]:
        api.command(
            s,
            "quest.configure",
            "offer-" + identity(s, title),
            dict(
                giver_id=mira,
                title=title,
                description="Look for traces of the missing crew around the harbor.",
                objectives=[
                    dict(kind="MOVE", description="Search the marked spot", zone_id=zone, x=x, y=y)
                ],
                reward_gold=7,
            ),
        )
    api.command(
        s,
        "clock.configure",
        "clock",
        dict(
            expected_epoch=0,
            executor_actor_id=s["executor"],
            paused=False,
            wall_time=s["created"],
            adaptive=True,
        ),
    )


def begin(api: Table, s: Data, save: Callable[[], None]) -> None:
    api.call("PATCH", path(s), {"status": "LIVE"})
    sessions = api.call("GET", f"/games/{s['game']}/sessions")["items"]
    escort = s.get("escort_started")
    title = "The princess escort" if escort else "The last crossing"
    if sessions:
        if len(sessions) != 1 or sessions[0]["status"] != "LIVE" or sessions[0]["title"] != title:
            raise HostError("The active session changed.")
        row = sessions[0]
    else:
        row = api.call("POST", path(s) + "/sessions", dict(title=title, status="LIVE"))
    s.update(
        session=row["session_id"],
        phase="Escort" if escort else "Hearth",
        status="A request at the hearth."
        if escort
        else "A failed summons brings Cinder and Vesper to Mira’s kitchen door.",
    )
    save()
