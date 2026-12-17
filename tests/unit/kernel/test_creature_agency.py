"""Typed creature interactions through the live clock, controller and scene paths."""

from uuid import UUID

import pytest

from domains.tabletop.creatures import BODIES, CREATURES, PREFIX
from tests.unit.kernel.test_action_time_api import advance_clock
from tests.unit.kernel.test_character_binding_api import _app
from tests.unit.kernel.test_live_adjudication import Judge
from tests.unit.kernel.test_npc_agency import another, play, tick
from tests.unit.kernel.test_party_api import party_result, party_scene
from tests.unit.kernel.test_party_runtime import prepare_invited_resident
from tests.unit.kernel.test_tactical_choices import command, resources
from tests.unit.kernel.test_world_time import api_command, clock_game

pytestmark = pytest.mark.unit


@pytest.fixture
def app(monkeypatch, tmp_path):
    return _app(monkeypatch, tmp_path)


def projections(app, base):
    runner = app.extensions["character_runner"]
    return runner.snapshot().states.get(UUID(base["branch_id"])).projections


def link(game, who, kind, grant=True):
    admin, *_, target, base = game
    api_command(
        admin,
        base,
        PREFIX + "link",
        {"target_id": target, "person_id": who, "kind": kind, "grant": grant},
        f"{grant}-{who}-{kind}",
    )


def setup_creature(app, game=None, **traits):
    game, path, _, _ = prepare_invited_resident(app, game, max_steps=4)
    admin, _, card, _, _, target, base = game
    api_command(
        admin,
        base,
        "tabletop.routine.configure",
        {"entity_id": target, "expected_version": 2, "enabled": False},
        "end-work",
    )
    api_command(
        admin,
        base,
        PREFIX + "configure",
        {"target_id": target, "owner_id": card["entity_id"], **traits},
        "animal",
    )
    tick(app, 1)
    return game, path


def ask(game, instruction="FOLLOW", key="ask"):
    _, player, card, _, _, target, base = game
    return command(
        player, base, card, PREFIX + "order", {"target_id": target, "instruction": instruction}, key
    )


def seen(client, path, target):
    return next(
        row for row in party_scene(client, path)["perceived_entities"] if row["entity_id"] == target
    )


def test_handler_only_and_revocation_fences_pending_decision(app):
    game, path = setup_creature(app, training=["FOLLOW"], intelligence="REASONING")
    admin, player, card, owner_path, _, target, base = game
    for kind in ("MAGIC", "RIDER", "SUMMONER", "TRAVEL", "CARETAKER"):
        link(game, card["entity_id"], kind)
    assert ask(game, key="no-grant").status_code == 400
    assert player.get(path + "/scene").status_code == 403
    assert (
        player.post(
            "/api/v2/commands",
            json={
                **base,
                "command_type": PREFIX + "link",
                "parameters": {
                    "target_id": target,
                    "person_id": card["entity_id"],
                    "kind": "HANDLER",
                    "grant": True,
                },
                "idempotency_key": "spoof",
            },
        ).status_code
        == 403
    )
    link(game, card["entity_id"], "HANDLER")
    request = ask(game)
    order = party_result(request)["order_id"]
    assert CREATURES not in str(request.get_json()["result"]["deltas"])
    assert seen(player, owner_path, target)["creature"]["pending_order_id"] == order
    params = {"order_id": order, "accept": True}
    assert (
        command(player, base, {"entity_id": target}, PREFIX + "answer", params, "steal").status_code
        == 403
    )
    model = Judge(
        {"action": "Accept the request to follow", "confidence": 1.0, "rationale": "I know it."},
        lambda: link(game, card["entity_id"], "HANDLER", False),
    )
    decisions = app.extensions["character_decisions"]
    decisions.provider_reader = None
    decisions.deliberation_provider = model
    assert app.extensions["character_runner"].run_once() == 0
    assert len(model.calls) == 1
    assert projections(app, base)[CREATURES][target]["order"] is None


@pytest.mark.parametrize(
    "trained,wounded,expected",
    [(True, False, "ACCEPTED"), (False, False, "REFUSED"), (True, True, "REFUSED")],
)
def test_animal_decides_without_provider(app, trained, wounded, expected):
    game, _ = setup_creature(app, training=["STAY"] if trained else [])
    admin, player, card, path, _, target, base = game
    provider = Judge(None)
    decisions = app.extensions["character_decisions"]
    decisions.provider_reader = None
    decisions.deliberation_provider = provider
    if wounded:
        resources(app, admin, base, target)
    link(game, card["entity_id"], "HANDLER")
    order = party_result(ask(game, "STAY"))["order_id"]
    result = play(app, base)
    assert result.proposal.command_type == PREFIX + "answer"
    assert result.result.result["kind"] == expected
    assert result.result.result["order_id"] == order
    assert seen(player, path, target)["creature"]["last_answer"] == expected
    tick(app, 2)
    assert play(app, base).proposal.command_type == PREFIX + "wait"
    assert not provider.calls


def test_reasoning_creature_can_refuse_and_does_not_call_model_for_ordinary_life(app):
    game, _ = setup_creature(app, training=["STAY"], intelligence="REASONING", instinct="EXPLORE")
    _, _, card, _, _, _, base = game
    decisions = app.extensions["character_decisions"]
    decisions.provider_reader = None
    model = Judge(
        {
            "action": "Refuse the request to stay",
            "confidence": 1.0,
            "rationale": "I want to explore.",
        }
    )
    decisions.deliberation_provider = model
    link(game, card["entity_id"], "HANDLER")
    party_result(ask(game, "STAY"))
    result = play(app, base)
    assert result.result.result["kind"] == "REFUSED"
    assert result.proposal.input_origin == "NPC_MODEL"
    tick(app, 2)
    assert play(app, base).proposal.command_type == "tabletop.spatial.move"
    assert len(model.calls) == 1
    assert set(model.calls[0].allowed_actions) == {
        "Accept the request to stay",
        "Refuse the request to stay",
    }


def follow_handler(app, game=None):
    game, _ = setup_creature(app, game, training=["FOLLOW"])
    _, player, card, _, _, target, base = game
    link(game, card["entity_id"], "HANDLER")
    party_result(ask(game))
    assert play(app, base).result.result["kind"] == "ACCEPTED"
    tick(app, 2)
    party_result(command(player, base, card, "tabletop.spatial.move", {"dx": -1, "dy": 0}, "lead"))
    step = play(app, base)
    assert step.proposal.command_type == "tabletop.spatial.move"
    assert step.result.result["destination"] == {"x": 0, "y": 0}
    assert str(step.proposal.embodied_entity_id) == target
    return game


def test_follow_uses_controller_and_ordinary_motion(app):
    follow_handler(app)


def test_care_changes_an_untrained_choice_and_uses_a_real_meal(app):
    game, _ = setup_creature(app)
    admin, player, card, _, _, target, base = game
    state = app.extensions["simulation"].states.get(UUID(base["branch_id"])).projections
    state[BODIES][target]["hunger"] = 100
    state[BODIES][card["entity_id"]]["inventory"] = {"food": 1, "journal": 1}
    link(game, card["entity_id"], "HANDLER")
    party_result(ask(game, "STAY"))
    assert play(app, base).result.result["kind"] == "REFUSED"
    tick(app, 2)
    feed = command(player, base, card, PREFIX + "care", {"target_id": target}, "care")
    assert party_result(feed)["kind"] == "FED"
    assert "journal" not in str(feed.get_json()) and "trust" not in str(feed.get_json())
    tick(app, 3)
    party_result(ask(game, "STAY", "ask-again"))
    assert play(app, base).result.result["kind"] == "ACCEPTED"
    assert projections(app, base)[BODIES][card["entity_id"]]["inventory"] == {
        "food": 0,
        "journal": 1,
    }


def test_travelling_companion_loses_sight_before_commit(app):
    from domains.tabletop.spatial import move
    from kernel.errors import ActionTargetUnavailable

    game, _ = setup_creature(app)
    _, player, card, _, _, target, base = game
    link(game, card["entity_id"], "TRAVEL")
    party_result(
        command(player, base, card, "tabletop.spatial.move", {"dx": -1, "dy": 0}, "depart")
    )
    runner = app.extensions["character_runner"]
    (controller,) = runner.controllers.due()
    decision = runner.decisions.decide(
        controller.scope, controller.executor_actor_id, controller.decision_key, controller
    )
    step = decision.outcome.proposal
    assert step.command_type == "tabletop.spatial.move"
    assert step.parameters["creature_step"]["order_id"] is None
    state = app.extensions["simulation"].states.get(UUID(base["branch_id"]))
    before = state.working_copy()
    state.projections.setdefault("tabletop.sensory_profiles", {})[target] = {"blinded": True}
    with pytest.raises(ActionTargetUnavailable, match="Companion unavailable"):
        move(step, state)
    before.projections["tabletop.spatial.positions"][card["entity_id"]]["x"] = -2
    with pytest.raises(ActionTargetUnavailable, match="Companion has moved"):
        move(step, before)


def test_operator_can_register_but_cannot_answer_for_creature(app):
    from tests.unit.kernel.test_campaign_operator_tools import accepted_tool, operator_path

    admin, _, _, _, _, target, base = clock_game(app)
    accepted_tool(admin, base, PREFIX + "configure", {"target_id": target}, "setup", command=True)
    facts = accepted_tool(admin, base, "world.inspect", {}, "inspect")
    assert "creatures" in str(facts) and target in str(facts)
    catalog = admin.get(operator_path(base)).get_json()
    assert PREFIX + "order" in str(catalog) and PREFIX + "answer" not in str(catalog)


def test_offscreen_feeding_preserves_gear_and_body(app):
    game = clock_game(app)
    admin, player, card, path, _, _, base = game
    target = another(app, game, x=100, hunger=14340, inventory={"food": 2, "saddle": 1})
    before = projections(app, base)[BODIES]
    api_command(
        admin,
        base,
        PREFIX + "configure",
        {"target_id": target, "owner_id": card["entity_id"]},
        "away",
    )
    advance_clock(admin, base, 60)
    rows = projections(app, base)[BODIES]
    assert set(rows) == set(before)
    assert rows[target]["inventory"] == {"food": 1, "saddle": 1}
    assert rows[target]["meals_eaten"] == 1 and rows[target]["hunger"] == 0
    assert target not in str(party_scene(player, path))
    advance_clock(admin, base, 120)
    assert projections(app, base)[BODIES][target]["hunger"] == 60


def lifecycle(app, game):
    admin, player, card, path, _, _, base = game
    first = another(app, game, x=0, inventory={"food": 2, "badge": 1})
    second = another(app, game, x=0, inventory={"food": 2, "badge": 2})
    target = another(app, game, hunger=28800, inventory={"harness": 1})
    animal = (*game[:-2], target, base)
    api_command(
        admin, base, PREFIX + "configure", {"target_id": target, "owner_id": first}, "companion"
    )
    link(animal, first, "MAGIC")
    link(animal, second, "HANDLER")
    assert seen(player, path, target).get("creature") is None

    def act(who, kind, key, **params):
        return command(
            admin, base, {"entity_id": who}, PREFIX + kind, {"target_id": target, **params}, key
        )

    for person in (first, second):
        response = act(person, "care", person)
        assert party_result(response)["kind"] == "FED"
        assert party_result(act(person, "care", person)) == party_result(response)
    advance_clock(admin, base, 6)
    assert (
        party_result(act(first, "ownership", "offer", action="OFFER", successor_id=second))["kind"]
        == "OFFER"
    )
    assert party_result(act(second, "ownership", "take", action="ADOPT"))["kind"] == "ADOPT"
    advance_clock(admin, base, 12)
    assert party_result(act(second, "ownership", "release", action="ABANDON"))["kind"] == "ABANDON"
    assert (
        command(
            player,
            base,
            card,
            PREFIX + "ownership",
            {"target_id": target, "action": "ADOPT"},
            "stranger",
        ).status_code
        == 400
    )
    assert party_result(act(first, "ownership", "bond", action="ADOPT"))["kind"] == "ADOPT"
    return first, second, target


def assert_lifecycle(app, base, ids):
    first, second, target = ids
    state = projections(app, base)
    animal = state[CREATURES][target]
    assert animal["owner_id"] == first
    assert animal["links"] == {first: ["MAGIC"], second: ["HANDLER"]}
    assert set(animal["bonds"]) == {first, second}
    for badge, person in enumerate((first, second), 1):
        record = animal["bonds"][person]
        assert (
            record["meals"] == 1
            and record["trust"] == 20
            and record["loyalty"] == 10
            and record["last_care"]
        )
        assert state[BODIES][person]["inventory"] == {"food": 1, "badge": badge}
    assert state[BODIES][target]["inventory"] == {"harness": 1}
    assert state[BODIES][target]["meals_eaten"] == 2


def test_two_bonds_survive_transfer_abandonment_and_adoption(app):
    game = clock_game(app)
    ids = lifecycle(app, game)
    assert_lifecycle(app, game[-1], ids)


def test_death_saves_before_releasing_owner_and_links(app):
    from uuid import uuid4

    from domains.tabletop.recovery import VitalState, save_roll

    game = clock_game(app)
    admin, _, _, _, run, _, base = game
    first, second, target = lifecycle(app, game)
    state = app.extensions["simulation"].states.get(UUID(base["branch_id"])).projections
    state[BODIES][first]["hp"] = 0
    seed = next(n for n in range(100) if save_roll(n, UUID(first), 0) < 10)
    state.setdefault("tabletop.vitals", {})[first] = VitalState(
        run_id=UUID(run), seed=seed, source_command_id=uuid4(), failures=2, next_save_seconds=18
    ).model_dump(mode="json")
    advance_clock(admin, base, 17)
    assert projections(app, base)[CREATURES][target]["owner_id"] == first
    advance_clock(admin, base, 18)
    state = projections(app, base)
    assert state["tabletop.vitals"][first]["status"] == "DEAD"
    assert state[CREATURES][target]["owner_id"] is None
    assert state[CREATURES][target]["links"] == {second: ["HANDLER"]}
    assert first in state[CREATURES][target]["bonds"]
    assert state[BODIES][target]["inventory"] == {"harness": 1}


def test_deafness_blocks_delivery_and_orders_expire(app):
    game = clock_game(app)
    admin, _, card, _, _, target, base = game
    api_command(admin, base, PREFIX + "configure", {"target_id": target}, "creature")
    link(game, card["entity_id"], "HANDLER")
    state = app.extensions["simulation"].states.get(UUID(base["branch_id"])).projections
    state.setdefault("tabletop.sensory_profiles", {})[target] = {"deafened": True}
    assert ask(game, key="silent").status_code == 400
    assert projections(app, base)[CREATURES][target]["order"] is None
    state["tabletop.sensory_profiles"][target] = {}
    party_result(ask(game))
    advance_clock(admin, base, 120)
    assert projections(app, base)[CREATURES][target]["order"] is None
