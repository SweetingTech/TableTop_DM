"""Adjudication stays distinct from effects, control and character knowledge."""

import random
from uuid import UUID, uuid4

import pytest
from pydantic import ValidationError

from domains.tabletop.campaign.operator.principal import principal_id
from domains.tabletop.campaign.operator.tools import ToolInvocation, ToolScope
from domains.tabletop.checks import ATTEMPT, HELP, RESOLVE, WITHDRAW, Ruling, latest, resolve
from kernel.contracts import CommandProposal
from kernel.randomness import allocate_randomness
from tests.unit.kernel.test_campaign_operator_principal import grant_path
from tests.unit.kernel.test_campaign_operator_tools import accepted_tool, invoke
from tests.unit.kernel.test_character_binding_api import _app
from tests.unit.kernel.test_speech_combat_behavior import setup_scene
from tests.unit.kernel.test_tactical_choices import command

pytestmark = pytest.mark.unit


@pytest.fixture
def game(monkeypatch, tmp_path):
    app = _app(monkeypatch, tmp_path)
    return app, *setup_scene(app)


def propose(game, goal="Find the hidden seam", method="Compare the wood grain", key="ask", **extra):
    _, _, player, card, _, _, _, base = game
    response = command(player, base, card, ATTEMPT, dict(goal=goal, method=method, **extra), key)
    assert response.status_code == 200, response.get_json()
    doc = response.get_json()
    assert goal not in response.get_data(as_text=True)
    assert all(d["projection"] != "tabletop.checks" for d in doc["result"]["deltas"])
    result = doc["result"]["result"]
    assert result["outcome"] == "PENDING" and result["roll"] is None
    return {"attempt_id": result["attempt_id"], "participant_id": card["entity_id"]}


def test_voluntary_help_live_training_private_roll_and_idempotency(game):
    app, admin, player, card, path, _, other, base = game
    ref = propose(game)
    assert propose(game) == ref
    req = dict(**ref, mode="CHECK", test=dict(ability="wisdom", skill="observation"), difficulty=1)
    assert invoke(player, base, RESOLVE, req, "bypass", command=True).status_code == 403
    assert (
        admin.post(
            "/api/v2/commands",
            json={
                **base,
                "idempotency_key": "sheet",
                "command_type": "tabletop.body.configure",
                "parameters": {
                    "entity_id": card["entity_id"],
                    "ability_scores": {"wisdom": 18},
                    "proficiency_bonus": 3,
                    "trained_skills": ["Observation"],
                },
            },
        ).status_code
        == 200
    )
    aid = {**ref, "method": "Hold a light across the surface."}
    assert command(player, base, card, HELP, aid, "self").status_code == 400
    assert command(player, base, {"entity_id": other}, HELP, aid, "spoof").status_code == 403
    assert command(admin, base, {"entity_id": other}, HELP, aid, "help").status_code == 200
    (row,) = accepted_tool(admin, base, "world.inspect", {}, "read")["output"]["pending_checks"]
    assert row["assistance"] == aid["method"] and row["helper_id"] == other
    first = accepted_tool(admin, base, RESOLVE, req, "resolve", command=True)
    result = first["output"]
    assert result["outcome"] == "SUCCESS"
    roll = result["roll"]
    assert len(roll["dice"]) == 2 and roll["total"] == max(roll["dice"]) + 4 + 3
    assert first == accepted_tool(admin, base, RESOLVE, req, "resolve", command=True)
    assert invoke(admin, base, RESOLVE, req, "reroll", command=True).status_code == 400
    assert not accepted_tool(admin, base, "world.inspect", {}, "after")["output"]["pending_checks"]
    assert "last_check" not in player.get(path + "/scene").get_json()
    assert player.get(path + "/scene", query_string={"run_id": str(uuid4())}).status_code == 400
    personal = player.get(path + "/scene", query_string={"run_id": base["run_id"]}).get_json()[
        "last_check"
    ]
    assert personal["roll"] == roll and personal["outcome"] == "SUCCESS"
    assert not {"randomness", "opposed_roll", "complication", "goal", "threshold"} & personal.keys()
    proof = result["randomness"]
    rng = random.Random(
        allocate_randomness(proof["run_seed"], proof["branch_sequence"], RESOLVE).action_seed
    )
    assert roll["dice"] == [rng.randint(1, 20), rng.randint(1, 20)]


def test_licensed_dm_contest_does_not_bind_or_mutate_the_target(game):
    app, admin, player, card, path, run, other, base = game
    ref = propose(
        game, "Convince a traveler to stay", "Offer them a share of the fare", target_id=other
    )
    world = UUID(base["world_id"])
    branch = UUID(base["branch_id"])
    assert admin.put(grant_path(world), json={"enabled": True}).status_code == 200
    scope = ToolScope(world, branch, principal_id(world))
    tools = app.extensions["campaign_operator_tools"]
    source = app.extensions["simulation"]
    before = source.states.get(branch).working_copy()
    data = {
        **ref,
        "mode": "CHECK",
        "test": {"ability": "charisma", "skill": "negotiation"},
        "opposition": {"ability": "wisdom", "skill": "insight"},
    }
    result = tools.execute(
        scope, RESOLVE, ToolInvocation(run_id=UUID(run), parameters=data, idempotency_key="contest")
    ).output
    assert result["threshold"] == result["opposed_roll"]["total"] + 1
    assert result["outcome"] == (
        "SUCCESS" if result["roll"]["total"] >= result["threshold"] else "FAILURE"
    )
    assert result["roll"]["proficiency"] == 0
    after = source.states.get(branch)
    assert after.projections["tabletop.entities"] == before.projections["tabletop.entities"]
    assert after.projections.get("tabletop.parties") == before.projections.get("tabletop.parties")
    assert latest(after, UUID(run), UUID(card["entity_id"])).outcome == result["outcome"]
    assert latest(after, uuid4(), UUID(card["entity_id"])) is None
    assert (
        player.get(path + "/scene", query_string={"run_id": run}).get_json()["last_check"][
            "outcome"
        ]
        == result["outcome"]
    )


def test_complication_only_on_predeclared_near_miss_and_recheck_run(game):
    app, _, _, _, _, run, _, base = game
    ref = propose(game)
    state = app.extensions["simulation"].states.get(UUID(base["branch_id"]))
    seed = 102
    die = random.Random(seed).randint(1, 20)
    sheet = state.projections["tabletop.entities"][ref["participant_id"]]
    modifier = (sheet.get("ability_scores", {}).get("wisdom", 10) - 10) // 2
    for gap, expected in [(0, "SUCCESS"), (1, "COMPLICATION"), (3, "FAILURE")]:
        p = CommandProposal(
            **base,
            actor_id=uuid4(),
            command_type=RESOLVE,
            idempotency_key=str(gap),
            seed=seed,
            parameters=dict(
                **ref,
                mode="CHECK",
                test={"ability": "wisdom"},
                difficulty=die + modifier + gap,
                complication_margin=2,
                complication="The work takes longer.",
            ),
        )
        result = resolve(p, state)
        assert result.result["outcome"] == expected
        assert bool(result.result["complication"]) == (expected == "COMPLICATION")
        assert all(delta.projection == "tabletop.checks" for delta in result.deltas)
        with pytest.raises(ValueError, match="unavailable"):
            resolve(p.model_copy(update={"run_id": uuid4()}), state)


def test_direct_rulings_and_failed_roll_do_not_apply_story_effects(game):
    _, admin, player, card, _, _, other, base = game
    for mode, expected in [
        ("IMPOSSIBLE", "IMPOSSIBLE"),
        ("REFUSED", "REFUSED"),
        ("AUTOMATIC", "SUCCESS"),
        ("CHECK", "FAILURE"),
    ]:
        ref = propose(game, key="try-" + mode, target_id=other)
        args = dict(**ref, mode=mode)
        if mode == "CHECK":
            args.update(test={"ability": "constitution"}, difficulty=40)
        result = accepted_tool(admin, base, RESOLVE, args, "decision-" + mode, command=True)[
            "output"
        ]
        assert result["outcome"] == expected
        assert (result["roll"] is None) == (mode != "CHECK")


def test_stale_helper_must_withdraw_and_moved_actor_cannot_keep_retrying(game):
    _, admin, player, card, _, _, other, base = game
    ref = propose(game)
    helper = {"entity_id": other}
    assert (
        command(
            admin, base, helper, HELP, {**ref, "method": "Check the far edge."}, "help"
        ).status_code
        == 200
    )
    assert (
        command(admin, base, helper, "tabletop.spatial.move", dict(dx=1, dy=0), "step").status_code
        == 200
    )
    ruling = {**ref, "mode": "AUTOMATIC"}
    assert invoke(admin, base, RESOLVE, ruling, "far", command=True).status_code == 400
    assert command(admin, base, helper, WITHDRAW, ref, "withdraw").status_code == 200
    assert (
        command(player, base, card, "tabletop.spatial.move", dict(dx=-1, dy=0), "leave").status_code
        == 200
    )
    assert invoke(admin, base, RESOLVE, ruling, "away", command=True).status_code == 400
    assert command(player, base, card, WITHDRAW, ref, "cancel").status_code == 200
    assert propose(game, key="second") != ref
    assert invoke(admin, base, RESOLVE, ruling, "old", command=True).status_code == 400


@pytest.mark.parametrize(
    "invalid",
    [
        {"mode": "CHECK", "difficulty": 15},
        {"mode": "CHECK", "test": {"ability": "wisdom"}, "difficulty": 0},
        {"mode": "CHECK", "test": {"ability": "luck"}, "difficulty": 18},
        {
            "mode": "CHECK",
            "test": {"ability": "wisdom"},
            "difficulty": 15,
            "opposition": {"ability": "strength"},
        },
        {"mode": "REFUSED", "difficulty": 15},
        {
            "mode": "CHECK",
            "test": {"ability": "intelligence"},
            "difficulty": 15,
            "complication_margin": 2,
        },
        {"mode": "AUTOMATIC", "result": {"gold": 100}},
    ],
)
def test_reject_ambiguous_or_untrusted_terms(invalid):
    with pytest.raises(ValidationError):
        Ruling(attempt_id=uuid4(), participant_id=uuid4(), **invalid)
