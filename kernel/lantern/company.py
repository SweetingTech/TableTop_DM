"""Independent seat scheduling. Only the host publishes the ledger and checkpoint."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from copy import deepcopy
from dataclasses import dataclass

from cognition.expedition import after_rejection, continuing, travel_context
from domains.tabletop.shipment import Job
from kernel.lantern.director import (
    Models,
    Reader,
    check_host,
    choose,
    direct,
    refresh,
    renew,
    seat_access,
    turn,
    validate,
)
from kernel.lantern.game import CAST, FOE, identity
from kernel.lantern.intent import (
    offer_follow_up,
    player_operation,
    reconsider,
    remember,
    retain_follow_up,
)
from kernel.lantern.records import Scene
from kernel.lantern.replay import Ledger
from kernel.lantern.scenes import Interactions, resources
from kernel.lantern.shipment import CULVERT, OPENING, cues, plan
from kernel.lantern.transport import Data, HostError, ObservationPending, Pending, Table


def measure(s: Data, kind: str, seconds: float) -> None:
    ms = round(max(seconds, 0) * 1000)
    row = s.setdefault("timing", {}).setdefault(
        kind, dict(count=0, total_ms=0, max_ms=0, recent_ms=[])
    )
    row.update(
        count=row["count"] + 1,
        total_ms=row["total_ms"] + ms,
        max_ms=max(row["max_ms"], ms),
        recent_ms=[*row["recent_ms"], ms][-128:],
    )


@dataclass
class Intent:
    state: Data
    view: Data
    choice: tuple[str, str] | None
    duration: float
    done: float


def private_state(s: Data) -> Data:
    return deepcopy(
        {
            k: s[k]
            for k in (
                "id",
                "models",
                "turn",
                "errors",
                "audit",
                "secondary",
                "model_health",
                "local_only",
            )
            if k in s
        }
    )


def decide(
    local: Data,
    name: str,
    view: Data,
    ctx: Data,
    options: list[str],
    default: tuple[str, str],
    models: Models,
) -> Intent:
    start = time.monotonic()
    try:
        choice = choose(local, name, ctx, options, default, models)
    except (Pending, ValueError, TimeoutError):
        local["errors"].setdefault(name, "Decision unavailable. Waiting for a fresh observation.")
        choice = None
    end = time.monotonic()
    return Intent(local, view, choice, end - start, end)


def receive(s: Data, name: str, result: Intent) -> None:
    measure(s, "model", result.duration)
    merge_role(s, result.state, name)


def merge_role(s: Data, local: Data, name: str) -> None:
    for k in ("audit", "model_health", "errors"):
        if name in local.get(k, {}):
            s.setdefault(k, {})[name] = local[k][name]
        else:
            s.get(k, {}).pop(name, None)


def listeners(view: Data) -> list[tuple]:
    """Include unidentified presences and status changes, without resolving identities."""
    return [
        (row["reference"], row.get("name"), row.get("position"), row.get("status"))
        for row in view["scene"]["surroundings"]
        if row["reference"] != "self"
    ]


def reaffirm(old: Data, now: Data, choice: str) -> str | None:
    """Never reuse old turn tokens. Rebind only unchanged, still legal intentions."""
    if old["turn"] == now["turn"]:
        return choice
    a, b = travel_context(old), travel_context(now)
    if (
        a["position"] != b["position"]
        or b["danger"]
        or a["heard"] != b["heard"]
        or old["scene"]["identity"] != now["scene"]["identity"]
        or old["scene"].get("shipment") != now["scene"].get("shipment")
    ):
        return None
    if choice == "say":
        # Re-use words only when the speaker, possible listeners and everything
        # said in the meantime still match. Rerun the actual speech checks below.
        if (
            old.get("speech_actions")
            and old["speech_actions"] == now.get("speech_actions")
            and old["scene"].get("heard_speech") == now["scene"].get("heard_speech")
            and not a["danger"]
            and listeners(old) == listeners(now)
            and [k for k in old["actions"] if k.startswith("Shipment · ")]
            == [k for k in now["actions"] if k.startswith("Shipment · ")]
            and a["health"] == b["health"]
            and a["parties"] == b["parties"]
            and a["invitations"] == b["invitations"]
            and a["places"] == b["places"]
        ):
            return choice
        return None
    if choice.startswith("GO "):
        route = next((p for p in a["places"] if p["action"] == choice), None)
        if route:
            matches = [
                p["action"]
                for p in b["places"]
                if all(p[k] == route[k] for k in ("name", "x", "y"))
            ]
            if len(matches) == 1:
                return matches[0]
    if choice.startswith("Shipment · ") and choice in now["actions"] and choice in old["actions"]:
        return choice
    return None


def observe(s: Data, api: Table, name: str) -> Data:
    seat = s["seats"][name]
    start = time.monotonic()
    try:
        view = api.peer(seat["key"], {"op": "observe"})
    except ObservationPending:
        raise
    except Pending:
        renew(api, s, seat)
        raise
    finally:
        measure(s, "observe", time.monotonic() - start)
    if view["scene"]["identity"]["name"] != name:
        raise HostError("The bound character changed.")
    return view


def execute(
    s: Data, api: Table, name: str, view: Data, choice: tuple[str, str], stop: threading.Event
) -> bool:
    seat = s["seats"][name]
    op = player_operation(view, seat, *choice, exploring=True)
    if not op or stop.is_set():
        return False
    check_host(api, s)
    if stop.is_set():
        return False
    start = time.monotonic()
    try:
        result = api.peer(seat["key"], op)
    except ObservationPending:
        raise
    except Pending:
        if op["action"].startswith("Try to take one step "):
            seat["blocked"] = dict(origin=travel_context(view)["position"], step=op["action"])
        raise
    finally:
        measure(s, "commit_request", time.monotonic() - start)
    if (
        not result.get("accepted")
        or result.get("turn") != view["turn"]
        or result.get("action") != op["action"]
    ):
        raise Pending()
    remember(seat, op)
    if op["action"].startswith("Shipment · "):
        seat["recent_work"] = [*seat.get("recent_work", []), op["action"]][-4:]
    if op.get("text"):
        s["oil"]["speech_committed"] = s["oil"].get("speech_committed", 0) + 1
    seat["travelling"] = bool(op.get("destination"))
    if op["action"].startswith("Try to take one step "):
        pos = travel_context(view)["position"]
        seat["footprints"] = [*seat.get("footprints", []), [pos["x"], pos["y"]]][-6:]
    return True


def dispatch(
    s: Data,
    api: Table,
    name: str,
    prior: Data,
    action: str,
    words: str,
    unchanged: bool,
    stop: threading.Event,
) -> bool:
    """Recheck once on explicit projection lag. Never retry an uncertain delivery."""
    oil = s["oil"]
    for attempt in range(2):
        if stop.is_set():
            return False
        try:
            if unchanged and attempt == 0:
                # The server reconstructs the private scene and verifies the turn.
                fresh = prior
                oil["saved_observations"] = oil.get("saved_observations", 0) + 1
            else:
                fresh = observe(s, api, name)
            confirmed = reaffirm(prior, fresh, action)
            if not confirmed:
                oil["stale"] = oil.get("stale", 0) + 1
                if action == "say":
                    oil["speech_stale"] = oil.get("speech_stale", 0) + 1
                return False
            accepted = execute(s, api, name, fresh, (confirmed, words), stop)
            if accepted and action == "say" and fresh["turn"] != prior["turn"]:
                oil["speech_rebound"] = oil.get("speech_rebound", 0) + 1
            return accepted
        except ObservationPending:
            if attempt:
                raise
            oil["projection_rechecks"] = oil.get("projection_rechecks", 0) + 1
            stop.wait(0.15)
    return False


def announce(s: Data, api: Table, stop: threading.Event, name: str, beat: str, words: str) -> None:
    check_host(api, s)
    if not stop.is_set():
        api.command(
            s,
            "dialogue.speak",
            "oil-" + beat,
            dict(text=words, volume="LOUD", language="common", claims=[]),
            identity(s, name),
        )


def direction(
    s: Data,
    scene: Scene,
    elapsed: float,
    models: Models,
    api: Table,
    stop: threading.Event,
    read: Reader,
    save: Callable[[], None],
    available: bool | CueWorker,
) -> bool:
    """Return whether a new scene must be read before another player can act."""
    oil = s["oil"]
    job = scene.shipment
    if not job:
        if not stop.is_set():
            api.command(
                s,
                "shipment.open",
                "oil-contract",
                dict(
                    mira=identity(s, "Mira"),
                    rusk=identity(s, FOE),
                    culvert=identity(s, CULVERT),
                    opening_campaign=identity(s, "campaign"),
                    company=[s["seats"][n]["entity"] for n in CAST],
                ),
            )
        return True
    oil.update(delivered=job.delivered, paid=job.paid)
    beats = scene.shipment_steps
    if "welcome" not in beats:
        announce(s, api, stop, "Mira", "welcome", OPENING)
        return True
    if job.paid:
        if "thanks" not in beats:
            announce(
                s,
                api,
                stop,
                "Mira",
                "thanks",
                "Thank you. There's light at the hearth again. Supper's on me. Sit by the fire.",
            )
            return True
        oil.setdefault("closing", elapsed)
        if elapsed - oil["closing"] >= 600 or len(oil.get("reflected", [])) == len(CAST):
            oil["finished"] = True
            stop.set()
        return False
    if pending := oil.get("cue"):
        if pending["beat"] not in beats:
            announce(s, api, stop, pending["name"], pending["beat"], pending["text"])
        oil.pop("cue")
        return True
    if isinstance(available, CueWorker) and available.pending:
        return available.collect(s, scene, stop, save)
    if not available:
        return False
    for name in (FOE, "Mira"):
        if not scene.players[name].ready:
            continue
        if not any(scene.players[name].position.nearby(scene.players[n].position, 8) for n in CAST):
            continue
        heard = scene.heard[name]
        last = heard[-1] if heard else ""
        question = "?" in last and name.split()[0].lower() in last.lower()
        fresh = question and oil.get("answered", {}).get(name) != last
        # An actual interview is a new opportunity for the witness to speak.
        # Only a committed audible answer can inform bystanders.
        interview = name == FOE and bool(job.interviewed) and not oil.get("interview_offered")
        fresh = fresh or interview
        if elapsed < oil.get("cue_due", 90) and not fresh:
            continue
        if (
            name == FOE
            and not fresh
            and not any(
                scene.players[name].position.nearby(scene.players[n].position, 2) for n in CAST
            )
        ):
            continue
        known = {"delivered": job.delivered} if name == "Mira" else {}
        lines = {k: v for k, v in cues(name, heard, known, elapsed).items() if k not in beats}
        if not lines:
            continue
        oil.setdefault("answered", {})[name] = last
        if interview:
            oil["interview_offered"] = True
        oil["cue_due"] = elapsed + 180
        ctx = dict(
            name=name,
            heard=heard[-5:],
            lines=lines,
            asked_about_the_cart=interview,
            minutes_into_adventure=int(elapsed // 60),
            goal="Answer as this witness or help a stalled search. Choose an appropriate "
            "line by its key, or WAIT. Never decide for a traveller. Keep the job small. "
            "Aim for investigation by 20 minutes, discovery by 45, recovery by 85, "
            "return by 110 and a meal by 120. Let early progress stand. Give a clue if stuck. "
            "Only use this witness's lines. No new jobs or villains.",
        )
        if isinstance(available, CueWorker):
            available.submit(s, ctx, lines, scene, models)
            return False
        started = time.monotonic()
        try:
            choice, _ = choose(s, "DM", ctx, [*lines, "WAIT"], (next(iter(lines)), ""), models)
        except (ValueError, Pending, TimeoutError):
            s["errors"].setdefault("DM", "Waiting for another opportunity.")
            return False
        finally:
            measure(s, "dm_model", time.monotonic() - started)
        if choice != "WAIT" and not stop.is_set():
            now = read()
            validate(now)
            if now.high == scene.high and now.shipment == job:
                oil["cue"] = dict(name=name, beat=choice, text=lines[choice])
                save()
                return True
        break
    return False


class CueWorker:
    """Keep a slow witness reply off the player scheduler. Re-check its audience and facts."""

    def __init__(self, pool: ThreadPoolExecutor):
        self.pool = pool
        self.pending: Future[Intent] | None = None
        self.context: Data = {}
        self.job: Job | None = None

    def submit(self, s: Data, ctx: Data, lines: Data, scene: Scene, models: Models) -> None:
        self.job = scene.shipment
        self.context = ctx
        self.pending = self.pool.submit(
            decide,
            private_state(s),
            "DM",
            {},
            ctx,
            [*lines, "WAIT"],
            (next(iter(lines)), ""),
            models,
        )

    def collect(
        self, s: Data, scene: Scene, stop: threading.Event, save: Callable[[], None]
    ) -> bool:
        if self.pending is None or not self.pending.done():
            return False
        result = self.pending.result()
        self.pending = None
        measure(s, "dm_model", result.duration)
        merge_role(s, result.state, "DM")
        name = self.context["name"]
        if (
            not result.choice
            or stop.is_set()
            or not scene.players[name].ready
            or self.job != scene.shipment
            or scene.heard[name][-5:] != self.context["heard"]
            or not any(
                scene.players[name].position.nearby(scene.players[n].position, 8) for n in CAST
            )
        ):
            return False
        choice, _ = result.choice
        if choice == "WAIT" or choice in scene.shipment_steps:
            return False
        s["oil"]["cue"] = dict(name=name, beat=choice, text=self.context["lines"][choice])
        save()
        return True


@dataclass
class Result:
    state: Data
    delay: float
    resting: bool = False
    reflected: bool = False


def finish_exchange(seat: Data, ctx: Data) -> None:
    if topic := ctx.get("discussion"):
        if topic not in seat.setdefault("exchanges", []):
            seat["exchanges"].append(topic)
        if "question_for_you" in ctx:
            seat["last_question"] = ctx["question_for_you"]


def company_turn(
    s: Data,
    name: str,
    api: Table,
    models: Models,
    stop: threading.Event,
    ledger: Ledger,
    interactions: Interactions,
) -> Result:
    """Read and think independently. Reserve only the affected resources during submission."""
    oil = s["oil"]
    seat = s["seats"][name]
    since = interactions.snapshot()
    view = observe(s, api, name)
    if stop.is_set():
        return Result(s, 0)
    blocked = seat.pop("blocked", None)
    if blocked and travel_context(view)["position"] == blocked["origin"]:
        view = after_rejection(view, {blocked["step"]})
    welcome = s.get("oil_beats", {}).get("welcome")
    if welcome and not oil["paid"]:
        view["overheard_lead"] = ledger.heard_lead(name, welcome[0], CULVERT)
    ctx, opts, default = plan(view, seat, name, oil["paid"])
    decided_at = None
    closing = oil["paid"] and not view["scene"].get("shipment", {}).get("notice")
    follow = reconsider(seat, view, ctx, opts)
    trip = continuing(view)
    walking = (
        trip
        and trip in opts
        and seat.get("travelling")
        and not blocked
        and not ctx.get("question_for_you")
        and "prior_promise" not in ctx
    )
    if follow:
        action, words = follow, ""
    elif walking and trip:
        action, words = trip, ""
    elif opts == ["WAIT"]:
        return Result(s, 4, resting=True)
    else:
        seat.pop("travelling", None)
        if s["models"][name] != "rules":
            if ctx.get("overheard_lead") and not ctx["job"].get("witness"):
                oil["heard_lead"] = True
            offer_follow_up(ctx, opts)
            if topic := ctx.get("discussion"):
                # A stale draft was never heard. Allow one new conversation
                # decision on fresh evidence, without replaying the original line.
                attempts = seat.setdefault("discussion_attempts", {})
                attempts[topic] = attempts.get(topic, 0) + 1
                if attempts[topic] >= 2:
                    finish_exchange(seat, ctx)
                oil["speech_offered"] = 1
                opts = ["say", "PASS"]
            ctx["older_memories"] = ledger.memories(name, "oil shipment " + str(ctx["here"]))
        intent = decide(private_state(s), name, view, ctx, opts, default, models)
        receive(s, name, intent)
        if not intent.choice or stop.is_set():
            return Result(s, 1.0)
        action, words = intent.choice
        decided_at = intent.done
    if action == "PASS":
        finish_exchange(seat, ctx)
        return Result(s, 0.05)
    if action == "WAIT":
        return Result(s, 5, resting=True, reflected=closing)
    if action == "say":
        oil["speech_chosen"] = 1
    if stop.is_set():
        return Result(s, 0)
    started = time.monotonic()
    with interactions.reserve(resources(name, view, action), since) as changed:
        measure(s, "interaction_wait", time.monotonic() - started)
        if decided_at is not None:
            measure(s, "dispatch", time.monotonic() - decided_at)
        if stop.is_set():
            return Result(s, 0)
        accepted = dispatch(s, api, name, view, action, words, not changed, stop)
    if not accepted:
        return Result(s, 0.25)
    if action == "say":
        finish_exchange(seat, ctx)
        retain_follow_up(seat, view, ctx, words)
        if "follow_up" in seat:
            oil["promised"] = 1
    if follow:
        oil["fulfilled"] = 1
    elif walking:
        oil["continued"] = 1
    return Result(s, 1.0, reflected=closing and action == "say")


def work(
    local: Data,
    name: str,
    api: Table,
    models: Models,
    stop: threading.Event,
    ledger: Ledger,
    interactions: Interactions,
) -> Result:
    """Only this seat's private copy is mutable on the worker."""
    if stop.is_set():
        return Result(local, 0)
    try:
        with seat_access(api, local, name):
            if local["models"][name] == "peer":
                renew(api, local, local["seats"][name])
                local["errors"].pop(name, None)
                return Result(local, 30)
            if local["phase"] == "Shipment":
                return company_turn(local, name, api, models, stop, ledger, interactions)
            acted = turn(local, api, name, models, stop, ledger.memories, interactions)
            local["errors"].pop(name, None)
            return Result(local, 1 if acted else 4, resting=not acted)
    except ObservationPending:
        local["oil"]["projection_waits"] = 1
        return Result(local, 0.4)
    except Pending:
        # The server declined this turn. Observe from scratch, never replay an act.
        local["oil"]["retries"] = 1
        return Result(local, 0.65)
    except (OSError, ValueError, TimeoutError):
        local["oil"]["retries"] = 1
        local["errors"].setdefault(name, "Seat waiting for a fresh observation.")
        return Result(local, 2)
    return Result(local, 5)


def seat_copy(s: Data, name: str, paid: bool) -> Data:
    local = private_state(s)
    local.update({k: s[k] for k in ("actor", "owner", "game", "scope", "oil_beats") if k in s})
    local.setdefault("errors", {})
    local.update(
        phase=s.get("phase", "Shipment"),
        seats={name: deepcopy(s["seats"][name])},
        oil={"paid": paid},
    )
    return local


def collect(s: Data, name: str, result: Result) -> None:
    local = result.state
    merge_role(s, local, name)
    s["seats"][name] = local["seats"][name]
    oil = s.setdefault("oil" if s.get("phase", "Shipment") == "Shipment" else "exploration", {})
    for k, value in local["oil"].items():
        if k == "heard_lead":
            oil["lead_users"] = sorted({*oil.get("lead_users", []), name})
        elif k != "paid":
            oil[k] = oil.get(k, 0) + value
    if result.reflected:
        oil["reflected"] = sorted({*oil.get("reflected", []), name})
    for kind, data in local.get("timing", {}).items():
        for ms in data["recent_ms"]:
            measure(s, kind, ms / 1000)


def schedule(
    s: Data,
    api: Table,
    read: Reader,
    models: Models,
    save: Callable[[], None],
    stop: threading.Event,
    ledger: Ledger,
    *,
    shipment: bool,
) -> None:
    """One outstanding job per actor, across observation, reasoning and authorized submission."""
    stats = s.setdefault("oil" if shipment else "exploration", {})
    start = time.monotonic() - stats.get("elapsed", 0)
    pending: dict[str, Future[Result]] = {}
    due = dict.fromkeys(CAST, 0.0)
    resting: set[str] = set()
    interactions = Interactions()
    refs = [s["models"][n] for n in CAST]
    # Preserve deterministic order for the provider-free regression fixture.
    width = (
        1
        if all(r == "rules" for r in refs)
        else (len(CAST) if any(r.startswith("openrouter:") for r in refs) else 2)
    )
    with ThreadPoolExecutor(max_workers=width + 1, thread_name_prefix="lantern-seat") as pool:
        cues_worker = CueWorker(pool)
        try:
            while not stop.is_set():
                check_host(api, s)
                t = time.monotonic()
                scene = read()
                measure(s, "scene_read", time.monotonic() - t)
                validate(scene)
                refresh(s, scene, ledger)
                elapsed = time.monotonic() - start
                stats["elapsed"] = elapsed
                for name in list(pending):
                    if not pending[name].done():
                        continue
                    result = pending.pop(name).result()
                    collect(s, name, result)
                    due[name] = time.monotonic() + result.delay
                    if result.resting:
                        resting.add(name)
                for audience in scene.witnesses.values():
                    for listener in resting & audience:
                        resting.remove(listener)
                        due[listener] = 0
                if shipment:
                    if direction(s, scene, elapsed, models, api, stop, read, save, cues_worker):
                        save()
                        stop.wait(0.15)
                        continue
                    job = scene.shipment
                    assert job
                    paid = job.paid
                    s["status"] = (
                        f"The Missing Shipment · {job.delivered} of 3 intact crates delivered"
                    )
                    if paid:
                        s["status"] += " · Supper and closing conversation"
                else:
                    paid = False
                    direct(s, scene, api, read, models, save, stop)
                    s["status"] = "Exploring the harbor together."
                for name in sorted((n for n in CAST if n not in pending), key=due.__getitem__):
                    now = time.monotonic()
                    if stop.is_set() or due[name] > now or len(pending) >= width:
                        break
                    if due[name]:
                        measure(s, "scheduler_wait", now - due[name])
                    resting.discard(name)
                    s["turn"] += 1
                    pending[name] = pool.submit(
                        work,
                        seat_copy(s, name, paid),
                        name,
                        api,
                        models,
                        stop,
                        ledger,
                        interactions,
                    )
                    stats["parallel"] = max(stats.get("parallel", 0), len(pending))
                stats["speech_unconfirmed"] = stats.get("speech_chosen", 0) - stats.get(
                    "speech_committed", 0
                )
                save()
                if pending:
                    wait(pending.values(), timeout=0.25, return_when=FIRST_COMPLETED)
                else:
                    stop.wait(0.25)
        finally:
            # Fence any further submissions before waiting for already-started calls.
            stop.set()
            for name, future in pending.items():
                if not future.cancel():
                    collect(s, name, future.result())
            save()


def play(
    s: Data,
    api: Table,
    read: Reader,
    models: Models,
    save: Callable[[], None],
    stop: threading.Event,
    ledger: Ledger,
) -> None:
    schedule(s, api, read, models, save, stop, ledger, shipment=True)


def explore(
    s: Data,
    api: Table,
    read: Reader,
    models: Models,
    save: Callable[[], None],
    stop: threading.Event,
    ledger: Ledger,
) -> None:
    schedule(s, api, read, models, save, stop, ledger, shipment=False)
