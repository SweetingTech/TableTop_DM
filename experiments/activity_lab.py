"""Six-seat Scenario Lab controls. Measure available actions without choosing for a player."""

from __future__ import annotations

import json
from collections import Counter
from copy import deepcopy
from datetime import UTC, datetime
from uuid import NAMESPACE_URL, UUID, uuid5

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
from kernel.lantern.game import CAST, concept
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
    result: Counter[str] = Counter()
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
        version="1.0.0",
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
