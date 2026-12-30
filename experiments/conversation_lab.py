"""Opt-in six-seat conversation trial. Isolated kernel, real providers, no scripted decisions."""

from __future__ import annotations

import time
from collections import Counter
from collections.abc import Callable
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from threading import Event
from uuid import NAMESPACE_URL, UUID, uuid5

from domains.tabletop.dialogue import command_definitions
from domains.tabletop.spatial.acoustics import VOICES
from domains.tabletop.spatial.perception import GridSpatialPerceptionResolver
from experiments.executor import InMemoryBranchExecutor
from experiments.models import CohortReport, ScenarioDefinition, SnapshotReference, TrialExecution
from experiments.scenario_lab import ScenarioLab
from experiments.trial_engine import TrialEngine
from experiments.verifiers import VerifierRegistry
from kernel.command_bus import CommandBus
from kernel.contracts import Actor, ActorKind, BranchKind, CommandProposal
from kernel.event_factory import EventFactory
from kernel.lantern.company import Intent, decide, private_state, receive
from kernel.lantern.conversation_check import addresses_self
from kernel.lantern.conversation_memory import pending_question, settle_question
from kernel.lantern.director import Models
from kernel.lantern.discourse import LISTEN, Conversation
from kernel.lantern.game import CAST, concept
from kernel.lantern.hearing import reach
from kernel.lantern.intent import player_operation, remember
from kernel.lantern.speaking import FairSpeakingTurns
from kernel.lantern.transport import Data
from kernel.state import BranchState, InMemoryStateStore, stable_hash

PRESET = {
    "Nera": "deepseek/deepseek-v4-flash",
    "Torren": "z-ai/glm-5.3-flash",
    "Lark": "qwen/qwen3-30b-a3b-instruct-2507",
    "Serev": "tencent/hy4.1-flash",
    "Cinder": "google/gemini-2.5-flash-lite",
    "Vesper": "meta/muse-ember-1.1",
}
SETTING = (
    "Last Lantern Hearth, at supper. A purse of gold for the best true tale or song "
    "about a close call. A scratched note beside the purse warns that the best storyteller "
    "here tonight is a liar. Nobody knows who wrote it. The company is free to banter, "
    "challenge, listen, or perform together. You may speak over others or wait. "
    "Longer stories unfold a phrase at a time. No one has to enter."
)


def uid(label: str) -> UUID:
    return uuid5(NAMESPACE_URL, "ttdm:conversation-lab:" + label)


class Room:
    """One isolated trial branch. Only its owner thread can submit a typed command."""

    def __init__(self, seed: int):
        self.ids = {n: uid(f"{seed}:body:{n}") for n in CAST}
        self.actors = {
            n: Actor(
                actor_id=uid(f"{seed}:actor:{n}"),
                kind=ActorKind.AGENT,
                display_name=n,
                capabilities=frozenset({"action.propose", "entity.act"}),
                controlled_entity_ids=frozenset({body}),
            )
            for n, body in self.ids.items()
        }
        self.run_id = uid(f"{seed}:run")
        self.base = BranchState(
            uid("world"),
            uid("base"),
            BranchKind.CANONICAL,
            {
                "tabletop.spatial.zones": {"room": dict(name="Inn", live_voices=True)},
                "tabletop.entities": {
                    str(self.ids[n]): dict(name=n, zone_id="room", x=spec[-1][0], y=spec[-1][1])
                    for n, spec in CAST.items()
                },
                "tabletop.sensory_profiles": {
                    str(self.ids[n]): dict(controller_actor_id=str(actor.actor_id))
                    for n, actor in self.actors.items()
                },
            },
        )
        self.store = InMemoryStateStore()
        self.store.add(self.base)
        self.trial = self.store.create_trial(self.base.branch_id, uid(f"{seed}:trial"))
        self.bus = CommandBus(self.store, EventFactory(GridSpatialPerceptionResolver()))
        self.bus.register(
            next(d for d in command_definitions() if d.command_type == "tabletop.dialogue.speak")
        )
        self.history: dict[str, list[tuple[Data, Data]]] = {n: [] for n in CAST}
        self.log: list[Data] = []

    def view(self, name: str) -> Data:
        people = [
            dict(
                name=n,
                reference="self" if n == name else n,
                position=dict(area="Inn", x=spec[-1][0], y=spec[-1][1]),
            )
            for n, spec in CAST.items()
        ]
        rows = self.history[name][-16:]
        return dict(
            actions=[],
            turn=str(len(self.log)),
            speech_actions=["Say ask in a normal voice", "Say greet in a normal voice"],
            scene=dict(surroundings=people, heard_speech=[line for line, _ in rows]),
            speech_references={n: str(body) for n, body in self.ids.items() if n != name},
            hearing_window=[row for _, row in rows],
        )

    def say(self, name: str, text: str, volume: str = "normal") -> Data:
        actor = self.actors[name]
        key = str(len(self.log) + 1)
        receipt = self.bus.execute(
            CommandProposal(
                command_type="tabletop.dialogue.speak",
                world_id=self.trial.world_id,
                branch_id=self.trial.branch_id,
                run_id=self.run_id,
                actor_id=actor.actor_id,
                embodied_entity_id=self.ids[name],
                idempotency_key="voice-" + key,
                parameters=dict(text=text, volume=volume.upper()),
            ),
            actor,
        )
        if not receipt.result.accepted:
            raise ValueError("Trial speech was refused")
        by_id = {g.observer_entity_id: g for g in receipt.perceptions}
        heard = []
        for n, body in self.ids.items():
            grant = by_id.get(body)
            if n != name:
                if not (
                    grant
                    and grant.outcome == "DIRECT"
                    and {"text", "speaker_entity_id"}.issubset(grant.allowed_payload_fields or ())
                    and not {"text", "speaker_entity_id"}.intersection(grant.hidden_payload_fields)
                    and not grant.payload_overrides
                ):
                    continue
                heard.append(n)
            self.history[n].append(
                (
                    dict(speaker=name, text=text),
                    dict(speaker=str(self.ids[name]), own=n == name, occurrence=key),
                )
            )
        sound = next(d.values for d in receipt.result.deltas if d.projection == VOICES)
        overlap = [
            r["id"]
            for r in self.log
            if r["name"] != name and r["start"] <= sound["start"] < r["end"] and r["name"] in heard
        ]
        event = dict(
            id=key,
            name=name,
            text=text,
            start=sound["start"],
            end=sound["end"],
            heard=heard,
            overlap=overlap,
        )
        self.log.append(event)
        return event

    def check(self) -> bool:
        return self.store.get(self.base.branch_id).state_hash == self.trial.base_snapshot_hash


def play(
    room: Room,
    models: Models,
    *,
    seed: int,
    seconds: float,
    limit: int,
    emit: Callable[[Data], None],
    setting: str,
) -> Counter[str]:
    routes = {n: "openrouter:" + ref for n, ref in PRESET.items()}
    backup = {
        n: routes[{"Serev": "Cinder", "Lark": "Torren", "Nera": "Torren"}.get(n, "Lark")]
        for n in CAST
    }
    state: Data = dict(id=f"duplex-{seed}", turn=0, models=routes, secondary=backup, errors={})
    seats: dict[str, Data] = {n: {} for n in CAST}
    books = {n: Conversation(selectable=True) for n in CAST}
    turns = FairSpeakingTurns(seed=state["id"])
    counts: Counter[str] = Counter()
    # The trial tracks reasons by receipt number, never by the text of a private thought.
    anchors: dict[str, dict[object, str]] = {n: {} for n in CAST}
    pending: dict[Future[Intent], tuple[str, Data, float]] = {}
    start = time.monotonic()
    due = dict.fromkeys(CAST, start)
    with ThreadPoolExecutor(max_workers=len(CAST)) as pool:
        while True:
            now = turns.clock()
            active = {n for n, _, _ in pending.values()}
            accepting = now - start < seconds and state["turn"] < limit
            for name in CAST:
                if not accepting or state["turn"] >= limit or name in active or now < due[name]:
                    continue
                if turns.remaining({"actor:" + name}, now) and not room.history[name]:
                    continue
                view = room.view(name)
                seat = seats[name]
                position = next(
                    p["position"] for p in view["scene"]["surroundings"] if p["reference"] == "self"
                )
                levels = reach(view, at=position)
                ctx: Data = dict(
                    name=name,
                    card=concept(name),
                    your_last_lines=seat.get("recent_lines", []),
                    goal=setting,
                    heard=view["scene"]["heard_speech"],
                    job={},
                    likely_clear_at=levels,
                    conversation=dict(can_talk_with=list(levels)),
                    discussion="open",
                    voice_options=["normal", "loud", "shout"],
                )
                if q := pending_question(view, ctx, seat, list(levels)):
                    ctx.update(asked_by=q["speaker"], question_for_you=q["text"])
                listening = books[name].listening(view, ctx, turns, now)
                if not listening:
                    books[name].offer(view, seat, ctx, counts, turns=turns, observed=now)
                if ctx.get("interrupt_options"):
                    counts["live_options"] += 1
                if (
                    not listening
                    and turns.remaining({"actor:" + name}, now)
                    and not ctx.get("interrupt_options")
                ):
                    due[name] = now + turns.remaining({"actor:" + name}, now)
                    continue
                state["turn"] += 1
                future = pool.submit(
                    decide,
                    private_state(state),
                    name,
                    view,
                    ctx,
                    list(LISTEN) if listening else ["say", "PASS"],
                    ("PASS", ""),
                    models,
                )
                pending[future] = name, ctx, now
            if not pending and not accepting:
                break
            if not pending:
                time.sleep(0.05)
                continue
            done, _ = wait(pending, timeout=0.1, return_when=FIRST_COMPLETED)
            for future in sorted(done, key=lambda f: f.result().done):
                name, ctx, observed = pending.pop(future)
                result = future.result()
                receive(state, name, result)
                due[name] = turns.clock() + 1.4
                counts["decisions"] += 1
                if not result.choice:
                    counts["failed" if result.failures else "unavailable"] += 1
                    due[name] += 2 if result.failures else 5
                    continue
                audit = state["audit"][name]
                counts["fallback"] += int(audit["fallback"])
                counts["hosted"] += int(audit["hosted"] > 0 and audit["runtime"] == "HOSTED_LLM")
                counts["choices_" + name] += 1
                book, seat = books[name], seats[name]
                action, words = result.choice
                plan = ctx.get("intent_choice", "new")
                offered = book.offered
                anchor = anchors[name].get(offered)
                if ctx.get("listening_during_phrase") and anchor:
                    observed_ids = {r["occurrence"] for r in result.view["hearing_window"]}
                    # Only a phrase in the actual observation, with a measured
                    # overlap and a direct grant, counts as a live interruption.
                    live_input = [
                        r["id"]
                        for r in room.log
                        if r["id"] in observed_ids and anchor in r["overlap"] and name in r["heard"]
                    ]
                else:
                    live_input = []
                if not book.choose(result.view, seat, ctx, words, counts):
                    counts["invalid"] += 1
                    continue
                meta = dict(
                    name=name,
                    time=round(turns.clock() - start, 1),
                    model=audit["model"],
                    seed=audit["seed"],
                    prompt=audit["prompt"],
                    runtime=audit["runtime"],
                    fallback=audit["fallback"],
                    during=live_input,
                )
                if action != "say":
                    counts["silent"] += 1
                    if plan in ("defer", "withdraw", "hold", "continue"):
                        emit(
                            dict(
                                meta,
                                kind=plan,
                                anchor=anchor if plan != "hold" else None,
                                listening=bool(ctx.get("listening_during_phrase")),
                            )
                        )
                    continue
                goal = book.active
                if not goal or addresses_self(name, words):
                    book.settle_turn({"speech_invalid": 1}, False)
                    counts["invalid"] += 1
                    continue
                keys = {"actor:" + name}
                op = player_operation(result.view, seat, action, words, exploring=False)
                if not op:
                    book.settle_turn({"speech_repeat": 1}, False)
                    counts["repeat"] += 1
                    continue
                if goal.target:
                    keys.add("actor:" + goal.target)
                else:
                    voices = ("normal", "loud", "shout")
                    keys.update(
                        "actor:" + n
                        for n, level in ctx["likely_clear_at"].items()
                        if level in voices[: voices.index(result.voice) + 1]
                    )
                with turns.compete(
                    name,
                    keys,
                    observed,
                    Event(),
                    interrupt=book.cut_in,
                    performance=goal.independent_voice,
                ) as turn:
                    if not turn:
                        counts["yielded"] += 1
                        book.interrupt(counts)
                        continue
                    returning = bool(book.returning)
                    row = room.say(name, words, result.voice)
                    turn.spoken = words
                    turn.occurrence = row["id"]
                    remember(seat, op)
                    linked = book.receipt(counts, words)
                    if linked:
                        settle_question(seat, ctx)
                    unfinished = goal in book.fragments
                    if unfinished:
                        anchors[name][goal] = row["id"]
                    counts["spoken"] += 1
                    counts["overlapping_heard"] += int(bool(row["overlap"]))
                    counts["cut_in"] += int(turn.cut_in)
                    counts["linked_overlap"] += int(turn.cut_in and goal.response in row["overlap"])
                    counts["missed"] += len(CAST) - 1 - len(row["heard"])
                    emit(
                        dict(
                            meta,
                            **{k: v for k, v in row.items() if k != "name"},
                            kind="reply_after_opening"
                            if plan == "interrupt" and not turn.cut_in
                            else plan,
                            cut_in=turn.cut_in,
                            linked_overlap=turn.cut_in and goal.response in row["overlap"],
                            act=goal.kind,
                            unfinished=unfinished,
                            anchor=anchor if plan == "resume" or returning else None,
                            return_to_story=returning,
                            reply=goal.response,
                        )
                    )
                    for listener in row["heard"]:
                        if listener not in state["errors"]:
                            due[listener] = min(due[listener], turns.clock() + 0.12)
    for routes_health in state.get("model_health", {}).values():
        for stats in routes_health.values():
            for reason, count in stats["reasons"].items():
                counts["route_" + reason] += count
    return counts


def run_conversation_lab(
    models: Models,
    *,
    seed: int,
    seconds: float,
    limit: int,
    emit: Callable[[Data], None],
    setting: str = SETTING,
) -> CohortReport:
    state = dict(cards=[concept(n) for n in CAST], setting=setting, routes=PRESET)
    snapshot = SnapshotReference(
        snapshot_id=uid(stable_hash(state)),
        world_id=uid("world"),
        canonical_branch_id=uid("base"),
        state_hash=stable_hash(state),
    )
    definition = ScenarioDefinition(
        scenario_id="overlapping-voices",
        version="1.0.0",
        base_snapshot_id=snapshot.snapshot_id,
        cohort_size=len(CAST),
        cohort={"names": list(CAST)},
        seeds=(seed,),
        description="Six independent controllers at the Last Lantern Hearth.",
    )

    def probe(scenario, branch, copy, persona, seed, checkpoint, cancelled):
        trial = Room(seed)
        metrics = play(
            trial,
            models,
            seed=seed,
            seconds=seconds,
            limit=limit,
            emit=emit,
            setting=copy["setting"],
        )
        if not trial.check():
            raise RuntimeError("Conversation changed its base")
        return TrialExecution(
            status="COMPLETED",
            steps=metrics["decisions"],
            trial_state_hash=trial.store.get(trial.trial.branch_id).state_hash,
            metrics=dict(metrics),
        )

    def execute(d: ScenarioDefinition) -> CohortReport:
        runner = InMemoryBranchExecutor(probe)
        runner.register_snapshot(snapshot, state)
        output = TrialEngine(VerifierRegistry()).run(
            d, snapshot, runner, persona_id=None, persona_version=None, seed=seed
        )
        completed = int(output.status == "COMPLETED")
        return CohortReport(
            scenario_id=d.scenario_id,
            scenario_version=d.version,
            trial_count=1,
            completed=completed,
            completion_rate=completed,
            canonical_world_unchanged=output.canonical_hash_before
            == output.canonical_hash_after
            == snapshot.state_hash,
            metrics=output.metrics,
            sample_trials=(output,),
        )

    lab = ScenarioLab()
    lab.register(definition, execute)
    return lab.run(definition.scenario_id, definition.version)[1]
