"""The Missing Shipment. Model calls may overlap. One host commits and records outcomes."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from copy import deepcopy
from dataclasses import dataclass

from cognition.expedition import after_rejection, continuing, travel_context
from kernel.lantern.director import Models, Reader, check_host, choose, refresh, renew, validate
from kernel.lantern.game import CAST, FOE, identity
from kernel.lantern.intent import player_operation, remember
from kernel.lantern.records import Scene
from kernel.lantern.replay import Ledger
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
        {k: s[k] for k in ("id", "models", "turn", "errors", "audit", "recovery") if k in s}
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
    measure(s, "dispatch", time.monotonic() - result.done)
    for k in ("audit", "recovery", "errors"):
        if name in result.state.get(k, {}):
            s.setdefault(k, {})[name] = result.state[k][name]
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
    available: bool,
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


def play(
    s: Data,
    api: Table,
    read: Reader,
    models: Models,
    save: Callable[[], None],
    stop: threading.Event,
    ledger: Ledger,
) -> None:
    """One writer. Independent seats deliberate while confirmed trips keep walking."""
    oil = s["oil"]
    start = time.monotonic() - oil.get("elapsed", 0)
    pending: dict[str, Future[Intent]] = {}
    heads: dict[str, int] = {}
    due = dict.fromkeys(CAST, 0.0)
    resting: set[str] = set()
    with ThreadPoolExecutor(max_workers=2, thread_name_prefix="lantern-choice") as pool:
        while not stop.is_set():
            name = ""
            try:
                check_host(api, s)
                t = time.monotonic()
                scene = read()
                measure(s, "scene_read", time.monotonic() - t)
                validate(scene)
                refresh(s, scene, ledger)
                elapsed = time.monotonic() - start
                oil["elapsed"] = elapsed
                if direction(s, scene, elapsed, models, api, stop, read, save, len(pending) < 2):
                    save()
                    stop.wait(0.5)
                    continue
                if stop.is_set():
                    break
                job = scene.shipment
                assert job
                s["status"] = f"The Missing Shipment · {job.delivered} of 3 intact crates delivered"
                if job.paid:
                    s["status"] += " · Supper and closing conversation"
                for audience in scene.witnesses.values():
                    for listener in resting & audience:
                        resting.remove(listener)
                        due[listener] = 0
                ready = next((n for n, f in pending.items() if f.done()), None)
                if ready:
                    name = ready
                    intent = pending.pop(name).result()
                    receive(s, name, intent)
                    due[name] = time.monotonic() + 5
                    if intent.choice and not stop.is_set():
                        action, words = intent.choice
                        if action == "say":
                            oil["speech_chosen"] = oil.get("speech_chosen", 0) + 1
                        reflected = False
                        if action == "PASS":
                            # Declining a conversation spends no engine turn.
                            due[name] = time.monotonic()
                        elif action == "WAIT":
                            resting.add(name)
                            due[name] = time.monotonic() + 20
                            reflected = True
                        elif job.paid and intent.view["scene"].get("shipment", {}).get("notice"):
                            oil["stale"] = oil.get("stale", 0) + 1
                            if action == "say":
                                oil["speech_stale"] = oil.get("speech_stale", 0) + 1
                        else:
                            if dispatch(
                                s,
                                api,
                                name,
                                intent.view,
                                action,
                                words,
                                heads[name] == scene.high,
                                stop,
                            ):
                                due[name] = time.monotonic() + 5
                                reflected = action == "say"
                            else:
                                due[name] = time.monotonic() + 0.25
                        if (
                            job.paid
                            and reflected
                            and not intent.view["scene"].get("shipment", {}).get("notice")
                        ):
                            oil["reflected"] = sorted({*oil.get("reflected", []), name})
                else:
                    for name in sorted((n for n in CAST if n not in pending), key=due.__getitem__):
                        now = time.monotonic()
                        if stop.is_set() or due[name] > now:
                            break
                        seat = s["seats"][name]
                        if len(pending) >= 2 and not seat.get("travelling"):
                            continue
                        if due[name]:
                            measure(s, "scheduler_wait", now - due[name])
                        due[name] = now + 5
                        resting.discard(name)
                        if s["models"][name] == "peer":
                            renew(api, s, seat)
                            due[name] = now + 30
                            continue
                        view = observe(s, api, name)
                        blocked = seat.pop("blocked", None)
                        if blocked and travel_context(view)["position"] == blocked["origin"]:
                            view = after_rejection(view, {blocked["step"]})
                        welcome = s.get("oil_beats", {}).get("welcome")
                        if welcome and not job.paid:
                            view["overheard_lead"] = ledger.heard_lead(name, welcome[0], CULVERT)
                        ctx, opts, default = plan(view, seat, name, job.paid)
                        trip = continuing(view)
                        if (
                            trip
                            and trip in opts
                            and seat.get("travelling")
                            and not blocked
                            and not ctx.get("question_for_you")
                        ):
                            if execute(s, api, name, view, (trip, ""), stop):
                                oil["continued"] = oil.get("continued", 0) + 1
                                due[name] = time.monotonic() + 5
                            break
                        if len(pending) >= 2 or opts == ["WAIT"]:
                            continue
                        seat.pop("travelling", None)
                        s["turn"] += 1
                        if s["models"][name] != "rules":
                            if ctx.get("overheard_lead") and not ctx["job"].get("witness"):
                                oil["lead_users"] = sorted({*oil.get("lead_users", []), name})
                            if topic := ctx.get("discussion"):
                                seat.setdefault("exchanges", []).append(topic)
                                if "question_for_you" in ctx:
                                    seat["last_question"] = ctx["question_for_you"]
                                oil["speech_offered"] = oil.get("speech_offered", 0) + 1
                                opts = ["say", "PASS"]
                            ctx["older_memories"] = ledger.memories(
                                name, "oil shipment " + str(ctx["here"])
                            )
                        heads[name] = getattr(scene, "high", 0)
                        pending[name] = pool.submit(
                            decide, private_state(s), name, view, ctx, opts, default, models
                        )
                        oil["parallel"] = max(len(pending), oil.get("parallel", 0))
                        break
            except ObservationPending:
                # No controller step was spent. Yield to another due seat.
                if name:
                    due[name] = time.monotonic() + 0.5
                oil["projection_waits"] = oil.get("projection_waits", 0) + 1
            except (OSError, Pending, ValueError):
                if name:
                    due[name] = time.monotonic() + 5
                oil["retries"] = oil.get("retries", 0) + 1
                stop.wait(1)
            oil["speech_unconfirmed"] = oil.get("speech_chosen", 0) - oil.get("speech_committed", 0)
            save()
            # Don't sleep through a completed decision or a due traveller.
            delay = min((due[n] for n in CAST if n not in pending), default=0) - time.monotonic()
            stop.wait(0.05 if pending else max(0.01, min(delay, 0.35)))
