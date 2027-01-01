"""Ephemeral, authenticated Guild Master tables. Inputs are JSON only."""

from __future__ import annotations

import json
import os
import secrets
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from domains.tabletop.action_time import wait_seconds
from domains.tabletop.world_time import read_clock
from experiments.guild_cast import Data, utc
from kernel.api.app import create_app
from kernel.event_factory import stable_event_id
from kernel.state import stable_hash


def request(client: Any, method: str, path: str, body: Data | None = None) -> Any:
    r = client.open(path, method=method, json=body)
    if not 200 <= r.status_code < 300:
        raise RuntimeError(f"table request rejected ({r.status_code})")
    return r.get_json()


def enroll(app: Any, admin: Any, game: str, world: str, card: Data) -> tuple[Any, str]:
    user = "lab" + secrets.token_hex(7)
    temp = secrets.token_urlsafe(26)
    owner = request(
        admin,
        "POST",
        "/api/v2/admin/users",
        dict(username=user, temporary_password=temp, profile={"display_name": card["name"]}),
    )["user"]["user_id"]
    request(
        admin, "PUT", f"/api/v2/admin/users/{owner}/worlds/{world}/roles", {"roles": ["PLAYER"]}
    )
    player = app.test_client()
    request(player, "POST", "/api/v2/auth/login", dict(username=user, password=temp))
    request(
        player,
        "POST",
        "/api/v2/auth/change-password",
        dict(current_password=temp, new_password=secrets.token_urlsafe(26)),
    )
    path = "/api/v2/player/characters"
    cid = request(player, "POST", path, {**card, "world_id": world})["character_id"]
    members = f"/api/v2/dm/games/{game}/members"
    request(admin, "PUT", members, dict(user_id=owner, status="INVITED"))
    request(
        player,
        "POST",
        f"/api/v2/games/{game}/invitation",
        dict(membership_role="PLAYER", accept=True),
    )
    request(admin, "PUT", members, dict(user_id=owner, membership_role="PLAYER", character_id=cid))
    body = next(r for r in request(player, "GET", path)["items"] if r["character_id"] == cid)
    return player, body["entity_id"]


class Rejected(Exception):
    """No matching accepted command. Observe again before deliberating."""


class Seat:
    def __init__(self, app: Any, grant: str):
        self.client = app.test_client()
        self.client.environ_base.update(
            HTTP_AUTHORIZATION="Bearer " + grant, HTTP_A2A_VERSION="1.0"
        )
        self.channel = uuid.uuid4().hex
        self.bound: tuple[str, str] | None = None
        self.pending: tuple[str, str] | None = None
        self.confirmed: set[str] = set()

    def call(self, operation: Data) -> Data:
        msg = dict(
            messageId=uuid.uuid4().hex,
            role="ROLE_USER",
            contextId=self.channel,
            parts=[dict(text=json.dumps(operation), mediaType="text/plain")],
        )
        response = request(
            self.client,
            "POST",
            "/a2a",
            dict(
                jsonrpc="2.0", id=uuid.uuid4().hex, method="SendMessage", params=dict(message=msg)
            ),
        )
        if "result" not in response:
            raise Rejected(str(response.get("error", {}).get("code", "denied")))
        m = response["result"]["message"]
        if m["contextId"] != self.channel or m["role"] != "ROLE_AGENT":
            raise RuntimeError("mismatched A2A channel")
        return json.loads(m["parts"][0]["text"])

    def view(self) -> Data:
        view = self.call({"op": "observe"})
        refs = (view["character_ref"], view["control_ref"])
        if self.bound and self.bound != refs:
            raise RuntimeError("control changed")
        self.bound = refs
        if self.pending:
            prior, event = self.pending
            if view["turn"] == prior:
                raise RuntimeError("unconfirmed actor state")
            self.confirmed.add(event)
            self.pending = None
        return view


def scenario(src: Path, kind: str) -> tuple[list[Data], Data, Data | None, str]:
    def load(code: str, file: str) -> Any:
        return json.loads((src / code / (file + ".json")).read_text("utf-8"))

    if kind in {"fixed", "adaptive"}:
        cards = load("1-01", "cast")
        world = load("1-01", "world")
        story = load("1-01", "story")
        brief = (
            "Your last adventure together is over. At the rented warehouse in Bellwake, "
            "Ashen Company shares a final supper. The lease is running out."
        )
    elif kind in {"house", "home", "caravan"}:
        world = load("1-17", "world")
        story = None
        names = [r["name"] for r in world["residents"]]
        if kind in {"home", "caravan"}:
            names += ["Honey", "Tobin"]
        cast = {c["name"]: c for c in load("linked", "cast")}
        cards = [cast[n] for n in names]
        world["title"] = "An ordinary evening"
        brief = (
            "You are at home in Bellwake with the other five members of Cornerstone. "
            "It is an ordinary evening after supper. There is no assignment tonight."
        )
        if kind == "home":
            brief = (
                "An ordinary evening at home with Cornerstone, after Honey and Tobin joined. "
                "The kitchen, study, common room, yard and street outside are available. "
                "You have no assignment or required plans tonight."
            )
            for i, card in enumerate(cards[6:]):
                world["residents"].append(
                    dict(
                        name=card["name"],
                        x=i,
                        y=2,
                        zone_id=world["locations"][0]["zone_id"],
                        entity_id=str(uuid.uuid5(uuid.NAMESPACE_URL, "guild-home:" + card["name"])),
                    )
                )
        if kind == "caravan":
            world["title"] = "West road escort"
            loc = world["locations"][0]
            loc["name"] = load("1-31", "world")["locations"][0]["name"]
            cards.append(
                dict(
                    name="Carter",
                    species="Human",
                    class_name="Teamster",
                    authored_identity=dict(backstory="I drive the freight wagon on this road."),
                )
            )
            positions = [
                (0, 1),
                (1, 1),
                (1, 0),
                (1, -1),
                (0, -1),
                (-1, 0),
                (-1, 1),
                (-1, -1),
                (0, 0),
            ]
            for i, (card, (x, y)) in enumerate(zip(cards, positions, strict=True)):
                pos = dict(x=x, y=y)
                if i < len(world["residents"]):
                    world["residents"][i].update(pos)
                else:
                    world["residents"].append(
                        dict(
                            **pos,
                            name=card["name"],
                            zone_id=loc["zone_id"],
                            entity_id=str(
                                uuid.uuid5(uuid.NAMESPACE_URL, "guild-lab:" + card["name"])
                            ),
                        )
                    )
            brief = (
                "Cornerstone has a caravan escort on the exposed west road beyond Barley End. "
                "Carter drives the freight wagon. The delivery post is six steps east of the "
                "start at (6,0). A crosswind is picking up. Everyone can choose how to proceed."
            )
    else:
        raise ValueError("unknown scene")
    world["locations"][0]["live_voices"] = True
    return cards, world, story, brief


class Table:
    """Single owner serializes kernel commits. Model calls never own this table."""

    def __init__(
        self, src: Path, kind: str, tmp: Path, *, max_steps: int = 128, story_scale: int = 1
    ):
        if any(os.getenv(k) for k in ("DATABASE_URL", "REDIS_URL", "QDRANT_URL")):
            raise ValueError("reference mode only")
        cards, world, story, self.brief = scenario(src, kind)
        self.kind = kind
        self.app = create_app(artifact_root=tmp)
        self.sim = self.app.extensions["simulation"]
        self.admin = self.app.test_client()
        self.admin.environ_base["HTTP_X_TTDM_OPERATOR_TOKEN"] = os.environ["TTDM_OPERATOR_TOKEN"]
        raw = self.app.extensions["demo_ids"]
        self.branch = raw["branch_id"]
        self.scope = {k: str(raw[k]) for k in ("world_id", "branch_id", "run_id")}
        wid, bid, rid = self.scope.values()
        self.game = request(
            self.admin,
            "POST",
            "/api/v2/dm/games",
            dict(name=world["title"], world_id=wid, max_players=len(cards)),
        )["game_id"]
        bodies = {c["name"]: enroll(self.app, self.admin, self.game, wid, c) for c in cards}
        self.ids = {n: e for n, (_, e) in bodies.items()}
        self.names = {v: k for k, v in self.ids.items()}
        original = {r["entity_id"]: r["name"] for r in world["residents"]}
        self.bonds = {
            n: [
                (r["kind"], original[r["target_id"]])
                for r in world.get("relationships", [])
                if original[r["subject_id"]] == n
            ]
            for n in self.ids
        }

        def bind(v: Any) -> Any:
            if isinstance(v, list):
                return [bind(x) for x in v]
            if isinstance(v, dict):
                return {k: bind(x) for k, x in v.items()}
            return self.ids[original[v]] if isinstance(v, str) and v in original else v

        definition = bind(world)
        definition["placements"] = [
            {k: r[k] for k in ("entity_id", "zone_id", "x", "y")}
            for r in definition.pop("residents")
        ]
        self.command("campaign.setup", {"definition": definition})
        if story:
            if story_scale < 1:
                raise ValueError("positive story scale required")
            # Imported scenarios may use beat numbers. Expand deltas from the first opening.
            anchor = min(s["opens_seconds"] for s in story["set_pieces"])
            for piece in story["set_pieces"]:
                for field in ("opens_seconds", "deadline_seconds"):
                    piece[field] = anchor + (piece[field] - anchor) * story_scale
            self.command("campaign.configure_story", {"definition": bind(story)})
        self.executor = request(
            self.admin,
            "POST",
            "/api/v2/actors",
            dict(
                world_id=wid,
                display_name="Lab clock",
                kind="AGENT",
                roles=[],
                capabilities=["world.read", "action.propose", "action.commit"],
            ),
        )["actor_id"]
        self.seats = {}
        for n, (player, entity) in bodies.items():
            path = f"/api/v2/worlds/{wid}/branches/{bid}/entities/{entity}/control/a2a"
            grant = request(
                player,
                "POST",
                path,
                dict(game_id=self.game, run_id=rid, expected_epoch=0, max_steps=max_steps),
            )["token"]
            peer = Seat(self.app, grant)
            self.seats[n] = peer
        self.runner = self.app.extensions["world_runner"]

    def command(self, kind: str, params: Data) -> Data:
        return request(
            self.admin,
            "POST",
            "/api/v2/commands",
            {
                **self.scope,
                "command_type": "tabletop." + kind,
                "parameters": params,
                "idempotency_key": uuid.uuid4().hex,
            },
        )

    def state(self) -> Any:
        return self.sim.states.get(self.branch)

    def clock(self) -> Any:
        return read_clock(self.state())

    def configure(self, paused: bool, *, continuous: bool = False) -> None:
        clock = self.clock()
        self.command(
            "clock.configure",
            dict(
                executor_actor_id=self.executor,
                expected_epoch=clock.epoch if clock else 0,
                wall_time=utc(),
                paused=paused,
                adaptive=not continuous and self.kind != "fixed",
                continuous=continuous,
            ),
        )

    def recovering(self, name: str) -> bool:
        return wait_seconds(self.state(), uuid.UUID(self.ids[name])) > 0

    def controller(self, name: str) -> Any:
        return next(
            c
            for c in self.sim.controller_states.values()
            if str(c.entity_id) == self.ids[name] and c.branch_id == self.branch
        )

    def ready(self, name: str) -> bool:
        return self.controller(name).next_due <= datetime.now(UTC)

    def sources(self, name: str) -> dict[str, str]:
        """Host-only join from listener-specific A2A handles to authorized observations."""
        control = self.controller(name)
        resolved = self.app.extensions["character_decisions"].resolve_turn(
            self.sim, control.scope, control.executor_actor_id, autonomous=True, delegated=True
        )
        scope = [*self.scope.values(), self.ids[name], str(resolved.binding.binding_id)]
        return {
            stable_hash([*scope, str(item.observation_id)]): str(item.source_event_id)
            for item in resolved.context.observations
        }

    def reconcile_suspended(self, name: str) -> None:
        """Confirm the last receipt without requesting another turn or borrowing control."""
        seat = self.seats[name]
        if seat.pending is None:
            return
        _, event = seat.pending
        eid = uuid.UUID(event)
        for record in reversed(self.sim.command_history[self.branch]):
            p = record.proposal
            if (
                record.result.accepted
                and p.branch_id == self.branch
                and str(p.world_id) == self.scope["world_id"]
                and str(p.run_id) == self.scope["run_id"]
                and str(p.embodied_entity_id) == self.ids[name]
                and stable_event_id(p) == eid
                and eid in self.sim.events
            ):
                seat.confirmed.add(event)
                seat.pending = None
                return
        raise RuntimeError("unconfirmed suspended receipt")

    def commit(
        self,
        name: str,
        view: Data,
        action: str,
        text: str = "",
        *,
        lose_ack: bool = False,
        activity: Data | None = None,
    ) -> Data:
        seat = self.seats[name]
        op = dict(op="act", turn=view["turn"], action=action, **({"text": text} if text else {}))
        if activity is not None:
            op["activity"] = activity
        history = self.sim.command_history[self.branch]
        start = len(history)
        try:
            ack = seat.call(op)
        except (Rejected, RuntimeError):
            if len(history) == start:
                raise
            lose_ack = True
        if lose_ack:
            if len(history) != start + 1:
                raise RuntimeError("unknown operation outcome")
            ack = seat.call(op)
        if (
            ack != dict(accepted=True, turn=view["turn"], action=action)
            or len(history) != start + 1
        ):
            raise RuntimeError("unreconciled receipt")
        record = history[start]
        p = record.proposal
        eid = stable_event_id(p)
        if not (
            record.result.accepted
            and str(p.embodied_entity_id) == self.ids[name]
            and str(p.run_id) == self.scope["run_id"]
            and eid in self.sim.events
        ):
            raise RuntimeError("wrong receipt")
        seat.pending = (view["turn"], str(eid))
        fields = {
            k: v
            for k, v in p.parameters.items()
            if k
            in (
                "scene_id",
                "choice_id",
                "dx",
                "dy",
                "text",
                "volume",
                "op",
                "kind",
                "seconds",
                "hand",
                "recurring",
                "interruptible",
            )
        }
        witnesses = {
            self.names[str(g.observer_entity_id)]: [str(m) for m in g.modalities]
            for g in self.sim.perceptions.values()
            if g.event_id == eid and str(g.observer_entity_id) in self.names
        }
        return dict(
            kind="action",
            at=utc(),
            game=self.game,
            actor=name,
            action=action,
            event=str(eid),
            command=p.command_type,
            revision=record.committed_revision,
            operation=p.idempotency_key,
            world=self.clock().seconds,
            fields=fields,
            perceived=witnesses,
        )
