"""Opt-in, single-host Last Lantern control panel for the local Compose app."""

from __future__ import annotations

import json
import os
import tempfile
import threading
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID

from flask import Flask, jsonify, request
from pydantic import BaseModel, ConfigDict

from cognition.openai_compatible import OpenAICompatibleChat
from identity.models import AuthenticatedUser
from identity.service import IdentityService
from kernel.api.provider_settings import LOCAL_REF, Providers
from kernel.lantern.company import play
from kernel.lantern.director import check_host, refresh, run
from kernel.lantern.game import CAST, SITES, begin, fresh, path, provision
from kernel.lantern.records import read_scene
from kernel.lantern.replay import Ledger
from kernel.lantern.shipment import DEADLINE
from kernel.lantern.transport import Data, HostError, Table

API = "/api/v2/admin/lantern"
HOUR = 3600


class Control(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: str
    models: dict[str, str] = {}
    seat: str = ""
    table: str = ""
    session: str = ""
    target: str = ""
    free: bool = False


class Search(BaseModel):
    model_config = ConfigDict(extra="forbid")
    table: str
    query: str
    before: int = 0


def write_private(file: Path, data: Data) -> None:
    with tempfile.NamedTemporaryFile("w", dir=file.parent, delete=False, encoding="utf8") as f:
        tmp = Path(f.name)
        try:
            json.dump(data, f)
            f.flush()
            os.fsync(f.fileno())
        except BaseException:
            tmp.unlink(missing_ok=True)
            raise
    try:
        os.replace(tmp, file)
    finally:
        tmp.unlink(missing_ok=True)


def public(s: Data) -> Data:
    return {
        key: s[key]
        for key in (
            "id",
            "session",
            "chapter",
            "previous_sheet",
            "game",
            "scope",
            "phase",
            "status",
            "pause_at",
            "shipment_started",
            "models",
            "free",
            "roster",
            "feed",
            "seconds",
            "errors",
            "sheet",
            "audit",
            "memory",
            "entries",
            "archives",
            "created",
            "sites",
        )
        if key in s
    }


def valid_models(models: dict[str, str], profiles: set[str], *, router: bool = False) -> bool:
    return set(models) == {"DM", *CAST} and all(
        model in profiles
        or model == "rules"
        or (model == "peer" and name != "DM")
        or (router and Providers.router_ref(model))
        for name, model in models.items()
    )


class Host:
    def __init__(self, file: Path, dsn: str, providers: Providers):
        self.file = file
        self.dsn = dsn
        self.providers = providers
        self.lock = threading.Lock()
        self.cancel = threading.Event()
        self.worker: threading.Thread | None = None

    def model(self, ref: str) -> OpenAICompatibleChat:
        chat = self.providers.lantern(ref)
        if not chat:
            raise HostError("Choose an available provider profile.")
        return chat

    def work(self, s: Data, cookie: str, action: str) -> None:
        api = Table(cookie)
        ledger = Ledger(self.file, s["id"])
        s.setdefault("sites", SITES)

        def read():
            return read_scene(s, self.dsn, incremental=ledger.file.is_file())

        def save() -> None:
            write_private(self.file, s)

        try:
            if action == "prepare":
                provision(api, s, save)
                refresh(s, read(), ledger)
                save()
                return
            if s["phase"] == "Shipment" and s.get("opening_session"):
                self.open_shipment(s, api, read(), save)
            if s["phase"] == "Ready":
                begin(api, s, save)
            else:
                scene = read()
                if scene.session_status == "COMPLETED":
                    refresh(s, scene, ledger)
                    s.update(phase="Completed", status="Session completed.")
                    save()
                    return
                if scene.session_status != "LIVE" or scene.game_status not in ("LIVE", "PAUSED"):
                    raise HostError("The original session is no longer live.")
                if scene.game_status == "PAUSED":
                    api.call("PATCH", path(s), {"status": "LIVE"})
            expired = threading.Event()
            timer = None
            s.pop("pause_at", None)
            shipment = s["phase"] == "Shipment"
            if action == "hour" or shipment:
                duration = max(0, DEADLINE - s["oil"].get("elapsed", 0)) if shipment else HOUR

                def expire() -> None:
                    expired.set()
                    self.cancel.set()

                s["pause_at"] = (datetime.now(UTC) + timedelta(seconds=duration)).isoformat()
                timer = threading.Timer(duration, expire)
                timer.daemon = True
                timer.start()
            try:
                if shipment:
                    play(s, api, read, self.model, save, self.cancel, ledger)
                else:
                    run(s, api, read, self.model, save, self.cancel, ledger)
            finally:
                if timer:
                    timer.cancel()
                    timer.join()
                    s.pop("pause_at", None)
                    # Quiesce even if play stopped early. The timer can never
                    # cancel a later worker or a different session.
                    if s["phase"] != "Completed" and read().game_status == "LIVE":
                        api.call("PATCH", path(s), {"status": "PAUSED"})
            if self.cancel.is_set() and s["phase"] != "Completed":
                final = read()
                refresh(s, final, ledger)
                s["status"] = (
                    "One hour played. Game paused. Resume to continue."
                    if expired.is_set()
                    else "Director paused. Resume to continue."
                )
                if shipment:
                    job = final.shipment
                    total = job.delivered if job else 0
                    if job and job.paid:
                        s.update(
                            phase="Explore",
                            status=f"The Missing Shipment ended · {total} of 3 delivered · "
                            "Mira paid and offered supper. Game paused.",
                        )
                    elif expired.is_set():
                        s.update(
                            phase="Explore",
                            status=f"Three hours played · {total} of 3 delivered · "
                            "The Missing Shipment is unresolved. Game paused.",
                        )
                    else:
                        s["status"] = f"The Missing Shipment paused · {total} of 3 delivered."
                save()
        except HostError as e:
            s["status"] = str(e)
            save()
        except Exception as e:
            # Never persist an exception message, session cookie or provider response.
            s["status"] = (
                "Director stopped safely (" + type(e).__name__ + "). Check the stack and resume."
            )
            save()

    def open_shipment(self, s: Data, api: Table, scene, save: Callable[[], None]) -> None:
        """Finish the previous sitting and open its idempotent successor without a free turn."""
        check_host(api, s)
        prior = s["opening_session"]
        if prior != s["session"] or scene.paused:
            raise HostError("Check the original session and clock.")
        endpoint = path(s) + "/sessions/" + prior
        if scene.session_status == "LIVE":
            if scene.game_status == "PAUSED":
                api.call("PATCH", path(s), {"status": "LIVE"})
            closed = api.call(
                "POST",
                endpoint + "/finish",
                dict(public_notes="Session ended before The Missing Shipment.", dm_notes=""),
            )
            if closed["status"] != "COMPLETED":
                raise HostError("Closing the old session was not confirmed.")
        elif scene.session_status != "COMPLETED":
            raise HostError("The previous session changed.")
        successor = api.call("POST", endpoint + "/continue", {})
        if (
            successor["game_id"] != s["game"]
            or successor["status"] != "LIVE"
            or successor["session_id"] == prior
        ):
            raise HostError("Opening the new session was not confirmed.")
        s.update(
            session=successor["session_id"],
            chapter=s.get("chapter", 1) + 1,
            start=scene.high,
            marker=scene.high,
            feed=[],
            markers={},
            history=[],
            had_attack=False,
            known_beats={},
            oil_beats={},
            recent_heard={},
            errors={},
            failure_counts={},
        )
        for seat in s["seats"].values():
            for key in ("travelling", "blocked", "act_next", "footprints"):
                seat.pop(key, None)
        del s["opening_session"]
        save()

    def transcript(self, table: str, *, search: str | None = None, cursor: int = 0) -> Data:
        if not self.file.is_file():
            raise HostError("Unknown table.")
        s = json.loads(self.file.read_text(encoding="utf8"))
        if table != s.get("id") and not any(a["id"] == table for a in s.get("archives", [])):
            raise HostError("Unknown table.")
        ledger = Ledger(self.file, table)
        return ledger.page(cursor) if search is None else ledger.search(search, cursor)

    def park(self, s: Data) -> list[Data]:
        """Keep control grants out of public metadata and out of the replay database."""
        archives = list(s.get("archives", []))
        if s.get("indexed"):
            info = {k: s[k] for k in ("id", "created", "entries", "phase")}
            if s.get("session") and s["phase"] != "Retired":
                file = Ledger(self.file, s["id"]).file.with_suffix(".save")
                write_private(file, {k: v for k, v in s.items() if k != "archives"})
                info["saved"] = True
            archives.insert(0, info)
        return archives

    def restore(self, s: Data, target: str, cookie: str) -> Data:
        if not target or not any(
            a["id"] == target and a.get("saved") for a in s.get("archives", [])
        ):
            raise HostError("This recording has no playable save.")
        if s["phase"] not in ("Completed", "Retired"):
            if (
                not s.get("indexed")
                or not s.get("session")
                or (read_scene(s, self.dsn, incremental=True).game_status != "PAUSED")
            ):
                raise HostError("Pause this game before switching tables.")
        file = Ledger(self.file, target).file.with_suffix(".save")
        if not file.is_file() or file.is_symlink():
            raise HostError("The private save is unavailable.")
        saved = json.loads(file.read_text(encoding="utf8"))
        if saved.get("id") != target or any(saved.get(k) != s[k] for k in ("owner", "actor")):
            raise HostError("The save does not belong to this host.")
        check_host(Table(cookie), saved)
        scene = read_scene(saved, self.dsn, incremental=True)
        expected = ("LOBBY", "COMPLETED") if saved["phase"] == "Completed" else ("PAUSED", "LIVE")
        if (scene.game_status, scene.session_status) != expected:
            raise HostError("The saved game's state has changed.")
        saved["archives"] = [a for a in self.park(s) if a["id"] != target]
        write_private(self.file, saved)
        file.unlink(missing_ok=True)
        return saved

    def continue_game(self, s: Data, cookie: str) -> None:
        api = Table(cookie)
        check_host(api, s)
        scene = read_scene(s, self.dsn, incremental=True)
        if scene.session_status != "COMPLETED" or scene.paused:
            raise HostError("Check the completed session and world clock.")
        if set(s["seats"]) != set(CAST) or any(
            not seat.get("key") and s["models"][name] != "peer" for name, seat in s["seats"].items()
        ):
            raise HostError("Missing controller grants for this table.")
        row = api.call("POST", path(s) + "/sessions/" + s["session"] + "/continue", {})
        if row["status"] != "LIVE" or row["game_id"] != s["game"]:
            raise HostError("Could not confirm the next session.")
        # Keep turn counters, party, ledger cursor, memories and the same player bindings.
        s.update(
            session=row["session_id"],
            chapter=s.get("chapter", 1) + 1,
            previous_sheet=s.pop("sheet", ""),
            start=scene.high,
            marker=scene.high,
            phase="Explore",
            free=True,
            status="Continuing from the inn.",
            markers={},
            history=[],
            known_beats={},
            had_attack=False,
            errors={},
            failure_counts={},
        )
        for k in ("resolved", "outcome"):
            s.pop(k, None)
        write_private(self.file, s)

    def handle(self, user: AuthenticatedUser, op: Control | None, cookie: str) -> Data:
        with self.lock:
            running = bool(self.worker and self.worker.is_alive())
            s = json.loads(self.file.read_text(encoding="utf8")) if self.file.exists() else {}
            action = op.action if op else ""
            if op and (
                op.table != s.get("id", "") or (op.session and op.session != s.get("session"))
            ):
                raise HostError("Refresh the table before changing it.")
            if (
                op
                and action == "pause"
                and s.get("session")
                and s["phase"] not in ("Completed", "Retired")
            ):
                self.cancel.set()
                # Freeze remote seats as well. The finish endpoint fences a completed session.
                if read_scene(s, self.dsn, incremental=True).game_status == "LIVE":
                    Table(cookie).call("PATCH", path(s), {"status": "PAUSED"})
            elif op:
                if running:
                    raise HostError("Wait for the current operation to finish.")
                if action == "new":
                    if s and s["phase"] not in ("Completed", "Retired"):
                        raise HostError("This table is still active.")
                    profiles = {str(p["id"]) for p in self.providers.store.list_profiles()}
                    choices = self.providers.lantern_options()
                    if choices["local"]:
                        profiles.add(LOCAL_REF)
                    if not valid_models(op.models, profiles, router=bool(choices["router"])):
                        raise HostError("Choose an available controller for every role.")
                    archives = self.park(s)
                    s = fresh(str(user.user_id), str(user.actor_id), op.models)
                    s["archives"] = archives
                    s["free"] = op.free
                    write_private(self.file, s)
                    action = "prepare"
                elif action == "restore" and s:
                    saved = self.restore(s, op.target, cookie)
                    return dict(
                        enabled=True, running=False, pending=outstanding(saved), **public(saved)
                    )
                elif action == "continue" and s.get("phase") == "Completed" and op.session:
                    self.continue_game(s, cookie)
                elif action == "retire" and s and s["phase"] not in ("Completed", "Retired"):
                    if s.get("game"):
                        Table(cookie).call("PATCH", path(s), {"status": "PAUSED"})
                    s.update(
                        phase="Retired",
                        status="Director retired. World history preserved.",
                        seats={},
                    )
                    write_private(self.file, s)
                    return dict(enabled=True, running=False, pending=[], **public(s))
                elif action == "claim" and s.get("phase") == "Ready":
                    if s["models"].get(op.seat) != "peer" or not s["seats"][op.seat].get("key"):
                        raise HostError("This seat has no unclaimed external key.")
                    key = s["seats"][op.seat].pop("key")
                    write_private(self.file, s)
                    return {"token": key}
                elif action == "prepare" and s.get("phase") == "Preparing":
                    pass
                elif action == "rally" and s.get("phase") == "Explore":
                    s.update(phase="Outward", status="Meet on the East Causeway.")
                    write_private(self.file, s)
                elif (
                    action == "shipment"
                    and s.get("phase") == "Explore"
                    and op.session
                    and not s.get("shipment_started")
                ):
                    if outstanding(s):
                        raise HostError("Collect the independent agents’ keys first.")
                    check_host(Table(cookie), s)
                    if read_scene(s, self.dsn, incremental=True).purse < 1:
                        raise HostError("Mira needs one gold piece to offer this job.")
                    s.update(
                        phase="Shipment",
                        shipment_started=True,
                        opening_session=s["session"],
                        status="The Missing Shipment · Opening",
                        oil={"elapsed": 0},
                        timing={},
                    )
                    write_private(self.file, s)
                elif action == "hour" and s.get("phase") == "Explore" and op.session:
                    if outstanding(s):
                        raise HostError("Collect the independent agents’ keys first.")
                elif action == "start" and s.get("phase") not in (
                    None,
                    "Preparing",
                    "Completed",
                    "Retired",
                ):
                    if outstanding(s):
                        raise HostError("Collect the independent agents’ keys first.")
                else:
                    raise HostError("This control is unavailable for the current table.")
                self.cancel.clear()
                self.worker = threading.Thread(
                    target=self.work, args=(s, cookie, action), daemon=True
                )
                # Return a detached view before the worker starts mutating its copy.
                response = {
                    "enabled": True,
                    "running": True,
                    "pending": outstanding(s),
                    **public(s),
                }
                self.worker.start()
                return response
            return dict(enabled=True, running=running, pending=outstanding(s), **public(s))


def outstanding(s: Data) -> list[str]:
    return [n for n, v in s.get("seats", {}).items() if s["models"][n] == "peer" and v.get("key")]


def register_lantern(
    app: Flask,
    dsn: str | None,
    origin: str,
    providers: Providers,
    current_user: Callable[[], AuthenticatedUser],
    automation: Callable[[], bool],
) -> None:
    enabled = bool(
        dsn and origin and providers.store.enabled and os.getenv("TTDM_LANTERN_ENABLED") == "1"
    )
    hosts: dict[UUID, Host] = {}
    lock = threading.Lock()

    @app.post(API + "/search")
    @app.route(API, methods=["GET", "POST"])
    def lantern():
        if automation():
            raise PermissionError("Sign in as the hosting administrator.")
        user = current_user()
        IdentityService.require_admin(user)
        if not enabled or not dsn:
            return jsonify(enabled=False), 405 if request.method == "POST" else 200
        try:
            directory = Path(os.environ["TTDM_PROVIDER_DIR"]) / "lantern"
            if directory.is_symlink():
                raise OSError
            directory.mkdir(mode=0o700, exist_ok=True)
            with lock:
                host = hosts.setdefault(
                    user.user_id, Host(directory / (user.user_id.hex + ".json"), dsn, providers)
                )
            if request.path.endswith("/search"):
                query = Search.model_validate(request.get_json(silent=True))
                result = host.transcript(query.table, search=query.query, cursor=query.before)
            elif request.method == "GET" and "replay" in request.args:
                result = host.transcript(
                    request.args["replay"], cursor=int(request.args.get("cursor", "0"))
                )
            else:
                op = (
                    Control.model_validate(request.get_json(silent=True))
                    if request.method == "POST"
                    else None
                )
                result = host.handle(user, op, request.cookies["ttdm_session"])
                if "token" not in result:
                    result["environment"] = providers.lantern_options()
            response = jsonify(result)
            response.headers["Cache-Control"] = "no-store"
            return response
        except HostError as e:
            return jsonify(error=str(e)), 409
        except (KeyError, OSError, ValueError):
            return jsonify(error="lantern_control_unavailable"), 400
