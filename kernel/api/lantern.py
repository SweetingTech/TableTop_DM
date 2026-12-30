"""Opt-in, single-host Last Lantern control panel for the local Compose app."""

from __future__ import annotations

import json
import os
import tempfile
import threading
import time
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
from kernel.database import IdleConnections, scoped_connections
from kernel.lantern.company import play
from kernel.lantern.director import alternate, check_host, refresh, run
from kernel.lantern.game import CAST, SITES, begin, fresh, path, provision
from kernel.lantern.memory import retire
from kernel.lantern.records import await_projection, read_scene
from kernel.lantern.replay import Ledger
from kernel.lantern.routing import STUDIO
from kernel.lantern.shipment import DEADLINE
from kernel.lantern.transport import Data, HostError, Table
from kernel.lantern.travel import prepare as prepare_escort

API = "/api/v2/admin/lantern"
HOUR = 3600


class Control(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: str
    models: dict[str, str] = {}
    secondary: dict[str, str] | None = None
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


# The HTTP dashboard and the director run on different threads. A Windows
# reader can deny DELETE sharing for the entire lifetime of its file handle.
# Keep the critical section to the read/rename, never a game or network call.
_checkpoint_io = threading.Lock()


def read_private(file: Path) -> Data:
    with _checkpoint_io:
        raw = file.read_bytes()
    return json.loads(raw)


def write_private(file: Path, data: Data) -> None:
    tmp: Path | None = None
    try:
        with tempfile.NamedTemporaryFile("w", dir=file.parent, delete=False, encoding="utf8") as f:
            tmp = Path(f.name)
            json.dump(data, f)
            f.flush()
            os.fsync(f.fileno())
        # External readers (indexers, scanners) do not share the process lock.
        # Retry the same flushed snapshot, never the command that produced it.
        for delay in (0, 0.01, 0.025, 0.05, 0.1, 0.2, 0.4):
            if delay:
                time.sleep(delay)
            try:
                with _checkpoint_io:
                    assert tmp is not None
                    os.replace(tmp, file)
                tmp = None
                return
            except OSError as exc:
                if getattr(exc, "winerror", None) not in (5, 32, 33) or delay == 0.4:
                    raise
    finally:
        if tmp is not None:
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
            "speech_turns",
            "fair_speech",
            "models",
            "secondary",
            "model_health",
            "local_only",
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

    def model(self, ref: str) -> OpenAICompatibleChat | None:
        return self.providers.lantern(ref)

    def routes(self, op: Control) -> Data:
        profiles = {str(p["id"]): p for p in self.providers.store.list_profiles()}
        options = self.providers.lantern_options()
        allowed = set(profiles)
        if options["local"]:
            allowed.add(LOCAL_REF)
        if options.get("studio"):
            allowed.add(STUDIO)
        router = bool(options["router"])
        if not valid_models(op.models, allowed, router=router):
            raise HostError("Choose an available controller for every role.")

        def hosted(ref: str) -> bool:
            return (router and Providers.router_ref(ref)) or profiles.get(ref, {}).get("kind") in {
                "OPENROUTER",
                "CUSTOM",
            }

        def identity(ref: str) -> tuple[str, str]:
            if ref in profiles:
                return profiles[ref]["kind"], profiles[ref]["model"]
            return "OPENROUTER", ref.removeprefix("openrouter:")

        secondary = op.secondary
        if secondary is None:
            legacy = {"models": op.models}
            secondary = {n: v for n in op.models if (v := alternate(legacy, n))}
        for name, ref in secondary.items():
            primary = op.models.get(name, "")
            if not hosted(primary) or not hosted(ref) or identity(primary) == identity(ref):
                raise HostError("Select two different hosted models or leave the secondary empty.")
        local_only = [
            n for n, v in op.models.items() if v not in {"peer", "rules"} and not hosted(v)
        ]
        return dict(models=op.models, secondary=secondary, local_only=local_only)

    def work(self, s: Data, cookie: str, action: str) -> None:
        api = Table(cookie)
        reads = IdleConnections(limit=4)
        ledger = Ledger(self.file, s["id"])
        s.setdefault("sites", SITES)
        if "secondary" not in s:
            s["secondary"] = {n: v for n in s["models"] if (v := alternate(s, n))}

        @scoped_connections(reads)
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
            escort = s["phase"] == "Escort"
            if escort and not s.get("escort_ready"):
                prepare_escort(s, api)
                save()
            shipment = s["phase"] == "Shipment" or escort
            if shipment:
                api.witness_ready = lambda entity: await_projection(
                    s, self.dsn, entity, self.cancel, reads
                )
            if action == "hour" or shipment:
                duration = (
                    max(0, (1800 if escort else DEADLINE) - s["oil"].get("elapsed", 0))
                    if shipment
                    else HOUR
                )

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
                if escort:
                    stage = final.convoy.stage if final.convoy else "unavailable"
                    ended = expired.is_set() or s["oil"].get("finished")
                    if ended:
                        s["phase"] = "Explore"
                    why = "Time limit" if expired.is_set() else "Ended" if ended else "Paused"
                    s["status"] = f"Princess escort · {stage} · {why}. Game paused."
                elif shipment:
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
        finally:
            reads.close()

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
            retire(seat)
        del s["opening_session"]
        save()

    def transcript(self, table: str, *, search: str | None = None, cursor: int = 0) -> Data:
        if not self.file.is_file():
            raise HostError("Unknown table.")
        s = read_private(self.file)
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
        saved = read_private(file)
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
        for seat in s["seats"].values():
            retire(seat)
            seat["new_chapter"] = True
        write_private(self.file, s)

    def handle(self, user: AuthenticatedUser, op: Control | None, cookie: str) -> Data:
        with self.lock:
            running = bool(self.worker and self.worker.is_alive())
            s = read_private(self.file) if self.file.exists() else {}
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
                    settings = self.routes(op)
                    archives = self.park(s)
                    s = fresh(str(user.user_id), str(user.actor_id), op.models)
                    s.update(settings)
                    s["archives"] = archives
                    s["free"] = op.free
                    write_private(self.file, s)
                    action = "prepare"
                elif (
                    action == "routes"
                    and (op.session or (s.get("phase") == "Ready" and not s.get("session")))
                    and s.get("phase") not in (None, "Completed", "Retired", "Preparing")
                ):
                    settings = self.routes(op)
                    for name, primary in s["models"].items():
                        new = op.models[name]
                        if primary != new and {primary, new} & {"rules", "peer"}:
                            raise HostError("Keep independent and rules controllers unchanged.")
                    s.update(settings)
                    s.pop("recovery", None)
                    # Older checkpoints can still advertise a retired backup plan.
                    # Preserve control warnings and the historical health counters.
                    for name, warning in list(s.get("errors", {}).items()):
                        if warning in {
                            "Changing model on the next fresh observation.",
                            "OpenRouter returned no usable decision. Switching to local Ollama.",
                        }:
                            s["errors"].pop(name)
                    write_private(self.file, s)
                    return dict(enabled=True, running=False, pending=outstanding(s), **public(s))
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
                elif action == "escort" and s.get("phase") == "Ready" and not s.get("session"):
                    if outstanding(s):
                        raise HostError("Collect the independent agents’ keys first.")
                    if any(model == "rules" for model in s["models"].values()):
                        raise HostError(
                            "Choose a model for the DM and a model or agent for each player."
                        )
                    # Pin only at the start boundary. A resume must never reinterpret
                    # a checkpoint after an environment change.
                    s.update(
                        escort_started=True,
                        oil={"elapsed": 0},
                        timing={},
                        activity_runtime="activities"
                        if os.getenv("TTDM_LANTERN_RUNTIME") == "activities"
                        else "step76",
                        speech_turns=os.getenv("TTDM_LANTERN_RUNTIME") == "activities",
                        fair_speech=os.getenv("TTDM_LANTERN_RUNTIME") == "activities",
                    )
                    write_private(self.file, s)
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
