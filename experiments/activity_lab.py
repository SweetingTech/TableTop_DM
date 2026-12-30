"""Six-seat Scenario Lab controls. Measure available actions without choosing for a player."""

from __future__ import annotations

import json
from collections import Counter
from copy import deepcopy
from datetime import UTC, datetime
from uuid import NAMESPACE_URL, UUID, uuid5

from cognition.activities import ActivityWindow
from cognition.models import Observation
from domains.tabletop.character_actions import character_action_candidates, peer_actions
from domains.tabletop.spatial.scene import PerceivedEntity, PerceivedScene, SceneCoordinate
from experiments.executor import InMemoryBranchExecutor
from experiments.models import CohortReport, ScenarioDefinition, SnapshotReference, TrialExecution
from experiments.scenario_lab import ScenarioLab
from experiments.trial_engine import TrialEngine
from experiments.verifiers import VerifierRegistry
from kernel.contracts import Actor, ActorKind, BranchKind
from kernel.lantern.company import review_choice
from kernel.lantern.discourse import Conversation, read_plan
from kernel.lantern.game import CAST, concept
from kernel.lantern.wakeups import ActivityScheduler
from kernel.state import stable_hash


def _id(key: str) -> UUID:
    return uuid5(NAMESPACE_URL, "ttdm:activity-lab:" + key)


def _menu(who: str, other: str, wait: int) -> set[str]:
    body = PerceivedEntity(
        entity_id=_id(who),
        name=who,
        position=SceneCoordinate(x=5, y=0),
        position_confidence=1,
        knowledge_state="VISIBLE",
        detail_level="INSPECTED",
        health=10,
        status="ACTIVE",
        action_wait_seconds=wait,
    )
    friend = body.model_copy(
        update=dict(
            entity_id=_id(other),
            name=other,
            position=SceneCoordinate(x=6, y=0),
            action_wait_seconds=0,
        )
    )
    scene = PerceivedScene(
        observer_entity_id=body.entity_id,
        world_id=_id("world"),
        branch_id=_id("trial"),
        projection_version=1,
        visible_zones=("road",),
        available_viewpoints=(body.entity_id,),
        perceived_entities=(body, friend),
        recent_observations=(),
    )
    heard = Observation(
        observer_entity_id=body.entity_id,
        observation_id=_id(who + ":heard"),
        observed_at=datetime(2026, 1, 1, tzinfo=UTC),
        source_event_id=_id(other + ":spoke"),
        confidence=1,
        perceived_payload=dict(speaker_entity_id=str(friend.entity_id), text="Ready?"),
    )
    actor = Actor(
        actor_id=_id(who + ":actor"),
        display_name=who,
        kind=ActorKind.HUMAN,
        capabilities=frozenset({"action.propose", "entity.act", "action.commit"}),
        controlled_entity_ids=frozenset({body.entity_id}),
    )
    menu = character_action_candidates(
        scene, actor=actor, branch_kind=BranchKind.TRIAL, observations=(heard,)
    )
    return {a.command_type for a in peer_actions(scene, menu)}


def _delivery_windows(names: list[str]) -> Counter[str]:
    """Inject one grant 1.2 seconds after a receipt, never an action for a character.

    A resting result arrives after eligibility plus deliberation latency. Model
    the legacy wake predicate (already resting at grant time) separately from
    the new scheduler. This is a clock control, not a throughput prediction.
    """
    who, speaker, other = names[:3]
    result: Counter[str] = Counter()
    for interval in (250, 1000):
        for latency in (500, 1500, 3000):
            for shared in (True, False):
                finish = (interval + latency) / 1000
                at = 1.2
                tag = f"wake_{interval}_{latency}_" + ("shared" if shared else "disjoint")
                q = ActivityScheduler(names, {})
                q.finish(who, 0, interval / 1000, False)
                q.dispatched(who, interval / 1000)
                if finish < at:
                    q.finish(who, finish, 5, True)
                q.observe(
                    at,
                    {1: {speaker, who if shared else other}},
                    {1: speaker},
                    {who} if finish > at else set(),
                )
                if finish > at:
                    q.finish(who, finish, 5, True)
                d = q.plan(
                    max(at, finish),
                    {who: ActivityWindow(controlled=True, recovering=False)},
                    capacity=1,
                    voice=set(),
                    projecting=set(),
                    measure=lambda *_: None,
                )
                result[tag + "_step76_predicate"] = int(shared and finish < at)
                result[tag + "_activities"] = int(who in d.ready)
    return result


def _dialogue_sources(old: dict, who: str, partner: str) -> Counter[str]:
    """Exercise the retention protocol on a hypothetical response, without sending one."""
    v = deepcopy(old)
    v["speech_references"] = {partner: "partner"}
    ask = v["scene"]["heard_speech"][0]
    ctx = dict(
        name=who,
        asked_by=partner,
        question_for_you=ask["text"],
        likely_clear_at={partner: "normal"},
    )
    seat = dict(
        focused_occurrence="first",
        pending_replies=[dict(ask, source="partner", occurrence="first")],
    )
    proposal = dict(speech_act="reply", subject="wellbeing", intended=partner)
    c = Conversation()
    counts: dict = {}
    c.offer(v, seat, ctx, counts)
    assert read_plan(ctx, who, proposal, True)
    assert c.choose(v, seat, ctx, "I am well.", counts)
    result: Counter[str] = Counter()
    result["source_retained"] = int(c.current(v, seat, ctx))
    result["source_replaced"] = int(c.current(v, dict(seat, focused_occurrence="second"), ctx))
    result["source_impostor"] = int(
        c.current(dict(v, speech_references={partner: "different"}), seat, ctx)
    )
    c.interrupt(counts)
    away = dict(ctx, likely_clear_at={})
    c.offer(v, seat, away, counts)
    result["source_away"] = int("pending_intent" in away)
    c.offer(v, seat, ctx, counts)
    result["source_returned"] = int("pending_intent" in ctx)
    c.close(counts, "shutdown")
    result["source_unaccounted"] = counts["intent_admitted"] - counts.get("intent_shutdown", 0)
    return result


def _probe(names: list[str]) -> Counter[str]:
    who, partner, bystander, recipient = names[:4]
    south = "Try to take one step south"
    old: dict = dict(
        turn="a",
        speech_revision="one",
        actions=[south],
        speech_actions=["Say ask in a normal voice"],
        scene=dict(
            identity=dict(name=who),
            experiences=[],
            heard_speech=[dict(speaker=partner, text=f"{who}, how are you?")],
            surroundings=[
                dict(
                    reference="self" if i == 0 else name,
                    name=name,
                    position=dict(area="road", x=x, y=y),
                )
                for i, (name, (x, y)) in enumerate(
                    zip(names, [(5, 0), (6, 0), (4, 0), (6, 1)], strict=False)
                )
            ],
            escort=dict(
                traveller="Elara",
                route=["Inn", "Crossing", "Quay"],
                own=["join"],
                stage="crossing",
                traveller_here=dict(x=5, y=4),
            ),
            destinations=[
                dict(key="quay", name="Quay", x=5, y=4, here=False, continuing=True, steps=[south])
            ],
        ),
    )
    old["hearing_window"] = [dict(occurrence="first", speaker="partner", own=False)]
    result = _delivery_windows(names)
    result.update(_dialogue_sources(old, who, partner))
    for tag, line in [
        ("aside", f"{recipient}, a lovely tune."),
        ("ambient", "A lovely tune."),
        ("unclassified", "A lovely tune."),
        ("warning", "Stop! A trap!"),
        ("unknown", ""),
    ]:
        now = deepcopy(old)
        now.update(turn="b", speech_revision="two")
        if line:
            now["scene"]["heard_speech"].append(dict(speaker=bystander, text=line))
            now["hearing_window"].append(
                dict(
                    occurrence="second",
                    speaker="bystander",
                    own=False,
                    aside=tag in {"ambient", "warning"},
                )
            )
        result[tag + "_step"] = int(review_choice(old, now, "GO quay")[0] is not None)
        result[tag + "_reply"] = int(
            review_choice(old, now, "say", "Doing well.", reply_to=partner)[0] is not None
        )
    # Hold the words and the original listener fixed. Only one component
    # of the masked observation changes on each pass.
    old["speech_references"] = {n: "known-" + n for n in names[1:4]}
    old["scene"]["escort"]["traveller_here"] = dict(x=5, y=1)
    for tag in (
        "guard",
        "no_permission",
        "handoff",
        "new_voice",
        "lost_listener",
        "changed_body",
        "changed_control",
        "called_away",
        "incoming",
        "bystander",
        "stranger",
        "warning_during_speech",
        "group",
        "report",
    ):
        first = deepcopy(old)
        if tag in ("incoming", "stranger"):
            first["scene"]["surroundings"][2]["position"]["x"] = 14
        now = deepcopy(first)
        now["turn"] = "later"
        rows = now["scene"]["surroundings"]
        words = f"{partner}, a lovely tune."
        if tag in ("guard", "no_permission", "handoff", "group", "report"):
            rows[2]["position"]["x"] = 3
            if tag == "handoff":
                words = f"{partner}, take over my post."
            if tag == "group":
                words = "That song reminds me of home."
            if tag == "report":
                words = "We have enough guards here."
        elif tag == "bystander":
            rows[2]["position"]["x"] = 14
        elif tag in ("incoming", "stranger"):
            rows[2]["position"]["x"] = 4
            if tag == "stranger":
                now["speech_references"][bystander] = "stranger"
        elif tag == "changed_body":
            now["speech_references"][partner] = "replacement"
        elif tag == "lost_listener":
            rows[1]["position"]["x"] = 10
        elif tag == "changed_control":
            now["control_ref"] = "someone-else"
        elif tag == "called_away":
            rows[0]["position"]["x"] += 1
        else:
            now["speech_revision"] = "new"
            now["scene"]["heard_speech"].append(
                dict(
                    speaker=bystander,
                    text="Stop!" if tag == "warning_during_speech" else "Who is there?",
                )
            )
            now["hearing_window"].append(dict(occurrence="new", speaker="other", own=False))
        result["ordinary_" + tag] = int(
            review_choice(first, now, "say", words, company_ok=tag != "no_permission")[0]
            is not None
        )
    # The old shape and the new face are independent observations.
    for tag, y, consent in (("open_air", 6, True), ("company_only", 6, False), ("close", 2, True)):
        first, now = deepcopy(old), deepcopy(old)
        first["scene"]["surroundings"].append(
            dict(reference="shape", position=dict(area="road", x=5, y=6))
        )
        now["turn"] = "approaching"
        now["scene"]["surroundings"].append(
            dict(reference="face", name="Passerby", position=dict(area="road", x=5, y=y))
        )
        now["speech_references"]["face"] = "passerby"
        result["ordinary_" + tag] = int(
            review_choice(
                first, now, "say", f"{partner}, a lovely tune.", company_ok=True, open_air=consent
            )[0]
            is not None
        )
    # Same walk in all rotations. Keep the chosen step when it still closes
    # the gap. These scenes are trials and supply no choices to live players.
    for tag in (
        "inspection",
        "parallel",
        "occupied",
        "progress",
        "handoff",
        "warning",
        "stage",
        "new_guard",
        "control",
    ):
        first = deepcopy(old)
        first["scene"]["escort"].update(traveller_here=dict(x=5, y=5), near=False)
        first["scene"]["surroundings"].append(
            dict(reference="guest", name="Elara", position=dict(area="road", x=5, y=5))
        )
        first["speech_references"]["guest"] = "recognised"
        other = first["scene"]["surroundings"][2]
        if tag == "inspection":
            other.update(health=9, max_health=9, guarded=False, status="ACTIVE")
            other["position"]["x"] = 3
        if tag == "new_guard":
            other["position"].update(x=5, y=3)
        now = deepcopy(first)
        now.update(turn="changed")
        other = now["scene"]["surroundings"][2]
        if tag == "inspection":
            other["position"]["x"] = 2
            for field in ("health", "max_health", "guarded", "status"):
                del other[field]
        elif tag in ("parallel", "occupied"):
            other["position"].update(y=1, x=4 if tag == "parallel" else 5)
        else:
            now["scene"]["escort"]["traveller_here"]["y"] = 6
            now["scene"]["surroundings"][-1]["position"]["y"] = 6
            if tag == "stage":
                now["scene"]["escort"]["stage"] = "safe"
            if tag == "warning":
                now["speech_revision"] = "changed"
            if tag == "handoff":
                now["speech_references"]["guest"] = "different"
            if tag == "control":
                now["control_ref"] = "different"
        result["move_" + tag] = int(review_choice(first, now, "MOVE south")[0] is not None)
    speech = "tabletop.dialogue.speak"
    result["ready_speech"] = int(speech in _menu(who, partner, 0))
    busy = _menu(who, partner, 2)
    result["busy_speech"] = int(speech in busy)
    result["busy_physical"] = int(bool(busy - {speech}))
    return result


def run_activity_lab() -> CohortReport:
    roster = list(CAST)
    state = {"cards": [concept(name) for name in roster]}
    snapshot = SnapshotReference(
        snapshot_id=_id(stable_hash(state)),
        world_id=_id("world"),
        canonical_branch_id=_id("base"),
        state_hash=stable_hash(state),
    )
    definition = ScenarioDefinition(
        scenario_id="walking-conversations",
        version="1.2.0",
        base_snapshot_id=snapshot.snapshot_id,
        cohort_size=len(roster),
        cohort={"names": roster},
        seeds=(1, 2, 3),
        description="Rotate speaking partners. No live choices or deliveries.",
    )

    def probe(scenario, branch, copy, persona, seed, checkpoint, cancelled):
        names = [card["name"] for card in copy["cards"]]
        counts: Counter[str] = Counter()
        for index in range(len(names)):
            ring = names[index:] + names[:index]
            ring[1], ring[seed] = ring[seed], ring[1]
            counts.update(_probe(ring))
        return TrialExecution(
            status="COMPLETED",
            steps=len(names),
            trial_state_hash=stable_hash(dict(counts)),
            metrics=dict(counts),
        )

    def execute(d: ScenarioDefinition) -> CohortReport:
        runner = InMemoryBranchExecutor(probe)
        runner.register_snapshot(snapshot, state)
        engine = TrialEngine(VerifierRegistry())
        rows = tuple(
            engine.run(d, snapshot, runner, persona_id=None, persona_version=None, seed=s)
            for s in d.seeds
        )
        completed = sum(row.status == "COMPLETED" for row in rows)
        return CohortReport(
            scenario_id=d.scenario_id,
            scenario_version=d.version,
            trial_count=len(rows),
            completed=completed,
            completion_rate=completed / len(rows),
            canonical_world_unchanged=stable_hash(state) == snapshot.state_hash
            and all(
                r.canonical_hash_before == r.canonical_hash_after == snapshot.state_hash
                for r in rows
            ),
            metrics={k: sum(r.metrics[k] for r in rows) for k in rows[0].metrics},
            sample_trials=rows,
        )

    lab = ScenarioLab()
    lab.register(definition, execute)
    report_id, _ = lab.run(definition.scenario_id, definition.version)
    return lab.report(report_id)


if __name__ == "__main__":
    print(
        json.dumps(run_activity_lab().model_dump(mode="json", exclude={"sample_trials"}), indent=2)
    )
