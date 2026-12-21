"""Creature controller decisions and links survive rebuilding the durable application."""

import os
import subprocess
import sys
from pathlib import Path
from uuid import UUID

import pytest

from tests.integration.test_action_rules import player_after_restart
from tests.integration.test_relationship_snapshot_repairs import fresh_client, snapshot, trial
from tests.integration.test_world_time import prepare
from tests.unit.kernel.test_creature_agency import (
    ask,
    assert_lifecycle,
    follow_handler,
    lifecycle,
    link,
    projections,
    seen,
    setup_creature,
)
from tests.unit.kernel.test_npc_agency import another, tick
from tests.unit.kernel.test_party_api import party_result
from tests.unit.kernel.test_tactical_choices import command
from tests.unit.kernel.test_world_time import NOW, api_command

pytestmark = pytest.mark.integration


def test_creature_follows_across_restart_and_replays(
    isolated_integration_stack, monkeypatch, tmp_path
):
    monkeypatch.setenv("TTDM_LLM_MODE", "mock")
    app, game = prepare(isolated_integration_stack, monkeypatch, tmp_path)
    _, player, _, path, _, target, base = follow_handler(app, game)
    _, restored = player_after_restart(tmp_path, player)
    row = seen(restored, path, target)
    assert row["position"]["x"] == 0 and row["creature"]["links"] == ["HANDLER"]
    assert row["creature"]["last_answer"] == "ACCEPTED"
    _, admin = fresh_client(tmp_path)
    replay = admin.get(f"/api/v2/branches/{base['branch_id']}/replay")
    assert replay.status_code == 200 and replay.get_json()["verified"]


def test_relationships_and_belongings_survive_restart(
    isolated_integration_stack, monkeypatch, tmp_path
):
    app, game = prepare(isolated_integration_stack, monkeypatch, tmp_path)
    base = game[-1]
    original = app.extensions["character_runner"].snapshot().states.get(UUID(base["branch_id"]))
    before = set(original.projections["tabletop.entities"])
    ids = lifecycle(app, game)
    restarted, admin = fresh_client(tmp_path)
    assert_lifecycle(restarted, base, ids)
    restored = (
        restarted.extensions["character_runner"].snapshot().states.get(UUID(base["branch_id"]))
    )
    assert set(restored.projections["tabletop.entities"]) == before | set(ids)
    replay = admin.get(f"/api/v2/branches/{base['branch_id']}/replay")
    assert replay.status_code == 200 and replay.get_json()["verified"]


def test_fresh_worker_process_between_acceptance_and_movement(
    isolated_integration_stack, monkeypatch, tmp_path
):
    monkeypatch.setenv("TTDM_LLM_MODE", "mock")
    app, game = prepare(isolated_integration_stack, monkeypatch, tmp_path)
    game, _ = setup_creature(app, game, training=["FOLLOW"])
    admin, player, card, path, _, target, base = game
    link(game, card["entity_id"], "HANDLER")
    party_result(ask(game))
    env = {**os.environ, "TTDM_ARTIFACT_ROOT": str(tmp_path)}
    env.pop("QDRANT_URL", None)

    # Each invocation builds the production service in a new interpreter and exits.
    def run_worker():
        subprocess.run(
            [
                sys.executable,
                "-c",
                "from kernel.api.app import create_app\n"
                "app = create_app()\n"
                "count = app.extensions['character_runner'].run_once()\n"
                "if count != 1: raise SystemExit(f'Expected one action, got {count}')",
            ],
            cwd=Path(__file__).resolve().parents[2],
            env=env,
            check=True,
            timeout=45,
        )

    run_worker()
    assert seen(player, path, target)["creature"]["last_answer"] == "ACCEPTED"
    tick(app, 2)
    party_result(
        command(player, base, card, "tabletop.spatial.move", {"dx": -1, "dy": 0}, "walk-away")
    )
    run_worker()
    assert seen(player, path, target)["position"]["x"] == 0
    replay = admin.get(f"/api/v2/branches/{base['branch_id']}/replay")
    assert replay.status_code == 200 and replay.get_json()["verified"]


def test_trial_feeding_and_rights_do_not_cross_branches(
    isolated_integration_stack, monkeypatch, tmp_path
):
    app, game = prepare(isolated_integration_stack, monkeypatch, tmp_path)
    admin, *_, base = game
    person = another(app, game, x=0, inventory={"food": 1})
    target = another(app, game, hunger=600, inventory={"bell": 1})
    api_command(admin, base, "tabletop.creature.configure", {"target_id": target}, "register")
    fork = trial(admin, snapshot(admin, base["world_id"]), 7331)
    scope = {**base, "branch_id": fork["branch_id"], "run_id": fork["run"]["run_id"]}
    link((*game[:-2], target, scope), person, "HANDLER")
    denied = command(
        admin,
        scope,
        {"entity_id": person},
        "tabletop.creature.care",
        {"target_id": target},
        "stale-clock",
    )
    assert denied.status_code == 400 and "current run's clock" in denied.get_json()["details"]
    clock = projections(app, base)["tabletop.clock"]["singleton"]
    api_command(
        admin,
        scope,
        "tabletop.clock.configure",
        {
            "expected_epoch": clock["epoch"],
            "executor_actor_id": clock["executor_actor_id"],
            "wall_time": NOW.isoformat(),
        },
        "trial-clock",
    )
    party_result(
        command(
            admin,
            scope,
            {"entity_id": person},
            "tabletop.creature.care",
            {"target_id": target},
            "meal",
        )
    )
    rebuilt, client = fresh_client(tmp_path)
    for branch, spent in ((base, 0), (scope, 1)):
        state = projections(rebuilt, branch)
        row = state["tabletop.creatures"][target]
        assert row["links"] == ({person: ["HANDLER"]} if spent else {})
        assert len(row["bonds"]) == spent
        assert state["tabletop.entities"][target]["inventory"] == {"bell": 1}
        assert state["tabletop.entities"][person]["inventory"] == {"food": 1 - spent}
        replay = client.get(f"/api/v2/branches/{branch['branch_id']}/replay")
        assert replay.status_code == 200 and replay.get_json()["verified"]
