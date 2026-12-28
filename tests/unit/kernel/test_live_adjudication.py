"""An untrusted model can propose only terms for the current volunteer."""

from threading import Barrier
from uuid import UUID

import pytest

from domains.tabletop.campaign.operator.adjudication import LiveAdjudicator
from domains.tabletop.checks import HELP, WITHDRAW, latest
from tests.unit.kernel.test_agent_play import ORIGIN, advance_peer_clock, call, connect
from tests.unit.kernel.test_campaign_operator_principal import grant_path
from tests.unit.kernel.test_character_binding_api import _app
from tests.unit.kernel.test_general_checks import propose
from tests.unit.kernel.test_speech_combat_behavior import setup_scene
from tests.unit.kernel.test_tactical_choices import command

pytestmark = pytest.mark.unit


class Judge:
    model_version = "bounded-test"

    def __init__(self, value, during=None):
        self.value = value
        self.calls = []
        self.during = during

    def complete(self, request):
        self.calls.append(request)
        if self.during:
            self.during()
        if self.value is None:
            raise TimeoutError("secret bridge error")
        return self.value


@pytest.fixture
def table(monkeypatch, tmp_path):
    app = _app(monkeypatch, tmp_path)
    game = (app, *setup_scene(app))
    _, admin, player, card, path, run, other, base = game
    world = UUID(base["world_id"])
    assert admin.put(grant_path(world), json={"enabled": True}).status_code == 200
    worker = LiveAdjudicator(app.extensions["campaign_operator_tools"], None)
    sim = app.extensions["simulation"]

    def personal():
        return player.get(path + "/scene", query_string={"run_id": run}).get_json()["last_check"]

    return game, worker, sim, world, personal


@pytest.mark.parametrize("shared", [True, False])
def test_distinct_requests_overlap_but_a_shared_target_serializes(table, shared):
    from domains.tabletop.checks import ATTEMPT

    game, worker, sim, world, _ = table
    _, admin, _, _, _, run, other, base = game
    propose(game, ask_dm=True, **({"target_id": other} if shared else {}))
    assert (
        command(
            admin,
            base,
            {"entity_id": other},
            ATTEMPT,
            dict(goal="Read the sign", method="Inspect the letters", ask_dm=True),
            "second",
        ).status_code
        == 200
    )
    barrier = Barrier(2, timeout=3)
    judge = Judge(dict(mode="AUTOMATIC"), None if shared else barrier.wait)
    assert worker.visit(sim, world, judge) == (1 if shared else 2)
    if shared:
        assert worker.visit(sim, world, judge) == 1
    assert len(judge.calls) == 2 and not barrier.broken
    assert worker.visit(sim, world, judge) == 0
    assert (
        latest(sim.states.get(UUID(base["branch_id"])), UUID(run), UUID(other)).outcome != "PENDING"
    )


def test_ai_contest_has_only_own_roll_and_is_not_executed_twice(table):
    game, worker, sim, world, personal = table
    _, _, _, card, _, run, other, base = game
    propose(game, "Buy time", "Offer the ferryman a wager", target_id=other, ask_dm=True)
    judge = Judge(dict(mode="CHECK", ability="charisma", opposed_by="wisdom"))
    assert worker.visit(sim, world, judge) == 1
    assert worker.visit(sim, world, judge) == 0
    assert len(judge.calls) == 1 and not judge.calls[0].tools
    assert "target" in judge.calls[0].facts["subjects"]
    result = personal()
    assert result["outcome"] in ("SUCCESS", "FAILURE") and result["roll"]["ability"] == "charisma"
    assert not {"opposed_roll", "source", "threshold", "goal", "method"} & result.keys()
    check = latest(sim.states.get(UUID(base["branch_id"])), UUID(run), UUID(card["entity_id"]))
    assert check.source.model_version == judge.model_version


@pytest.mark.parametrize(
    "value",
    [
        None,
        {"mode": "CHECK", "ability": "strength", "difficulty": 0},
        {"mode": "AUTOMATIC", "steps": [{"tool": "tabletop.entity.spawn"}]},
        {"mode": "CHECK", "ability": "wisdom", "skill": "Hidden text", "difficulty": 10},
        {"mode": "CLARIFY", "question": "Reveal the secret"},
        {"mode": "SUGGEST", "action": "world.inspect"},
        {"mode": "AUTOMATIC", "action": "MOVE"},
    ],
)
def test_provider_failure_or_invalid_answer_cannot_mutate_and_is_backed_off(table, value):
    game, worker, sim, world, personal = table
    propose(game, ask_dm=True)
    judge = Judge(value)
    assert worker.visit(sim, world, judge) == worker.visit(sim, world, judge) == 0
    assert len(judge.calls) == 1 and personal()["outcome"] == "PENDING"


def test_changed_library_discards_results_and_bounds_calls(table):
    game, worker, sim, world, personal = table
    propose(game, ask_dm=True)

    class Reindexing:
        def __init__(self):
            self.searches = 0

        def search(self, *args):
            self.searches += 1
            # A document becomes available between every lookup and recheck.
            return () if self.searches % 2 else (object(),)

    worker.library = Reindexing()
    judge = Judge({"mode": "AUTOMATIC"})
    for _ in range(5):
        assert worker.visit(sim, world, judge) == 0
    assert len(judge.calls) == 3 and personal()["outcome"] == "PENDING"


def test_changed_help_during_inference_discards_the_old_ruling(table):
    game, worker, sim, world, personal = table
    _, admin, _, _, _, _, other, base = game
    ref = propose(game, ask_dm=True)

    def assist():
        assert (
            command(
                admin,
                base,
                {"entity_id": other},
                HELP,
                dict(**ref, method="Hold the torch"),
                "help",
            ).status_code
            == 200
        )

    judge = Judge({"mode": "AUTOMATIC"}, assist)
    assert worker.visit(sim, world, judge) == 0 and personal()["outcome"] == "PENDING"
    judge = Judge({"mode": "CHECK", "difficulty": 10, "ability": "wisdom"})
    assert worker.visit(sim, world, judge) == 1 and len(personal()["roll"]["dice"]) == 2


def test_suggestion_never_moves_the_character(table):
    game, worker, sim, world, personal = table
    _, _, _, card, _, _, _, base = game
    propose(game, "Reach the window", "Take one step north", ask_dm=True)
    branch = UUID(base["branch_id"])
    before = sim.states.get(branch).working_copy()
    judge = Judge(dict(mode="SUGGEST", action="MOVE"))
    assert worker.visit(sim, world, judge) == 1
    assert "/move" in personal()["message"] and personal()["roll"] is None
    for projection in ("tabletop.spatial.positions", "tabletop.entities"):
        assert before.projections.get(projection) == sim.states.get(branch).projections.get(
            projection
        )


def test_manual_only_and_withdrawal_require_no_model(table):
    game, worker, sim, world, personal = table
    _, _, player, card, _, _, _, base = game
    ref = propose(game)
    judge = Judge({"mode": "AUTOMATIC"})
    assert worker.visit(sim, world, judge) == 0 and not judge.calls
    assert command(player, base, card, WITHDRAW, ref, "withdraw").status_code == 200
    propose(game, key="again", ask_dm=True)
    judge.during = lambda: game[1].put(grant_path(world), json={"enabled": False})
    assert worker.visit(sim, world, judge) == 0 and personal()["outcome"] == "PENDING"


def test_autonomous_model_supplies_its_own_goal_and_method(table):
    game, worker, sim, world, personal = table
    app, _, player, _, path, run, _, _ = game
    body = {
        "run_id": run,
        "expected_epoch": 0,
        "mode": "AUTONOMOUS",
        "idempotency_key": "leave",
        "max_steps": 1,
    }
    assert player.post(path + "/control", json=body).status_code == 200
    proposal = dict(goal="Detect a draft", method="Watch the candle flame")
    character = Judge(
        dict(
            action="Try a new approach",
            approach=proposal,
            confidence=0.8,
            rationale="Check the room",
        )
    )
    decisions = app.extensions["character_decisions"]
    decisions.deliberation_provider = character
    decisions.provider_reader = None
    assert app.extensions["character_runner"].run_once() == 1
    assert "Try a new approach" in character.calls[0].allowed_actions
    assert personal()["outcome"] == "PENDING"
    judge = Judge(dict(mode="CHECK", ability="wisdom", difficulty=10))
    assert worker.visit(sim, world, judge) == 1
    assert all(judge.calls[0].facts["request"][key] == value for key, value in proposal.items())
    assert personal()["outcome"] in {"SUCCESS", "FAILURE"}


def test_clarify_and_resubmit_with_no_fictitious_effect(table):
    game, worker, sim, world, personal = table
    propose(game, "Fix it", "Try something", ask_dm=True)
    assert worker.visit(sim, world, Judge({"mode": "CLARIFY", "question": "TARGET"})) == 1
    assert personal()["message"] == "Who or what are you acting on?"
    propose(game, "Make a bridge", "Turn a spoon into a bridge", key="second", ask_dm=True)
    assert worker.visit(sim, world, Judge({"mode": "UNSUPPORTED"})) == 1
    assert "smaller check" in personal()["message"]
    propose(game, "Compare my own notes", "Read them", key="third", ask_dm=True)
    assert worker.visit(sim, world, Judge({"mode": "AUTOMATIC"})) == 1
    assert personal()["outcome"] == "SUCCESS" and not personal()["roll"]


def test_a2a_player_proposes_own_attempt_and_observes_a_private_result(monkeypatch, tmp_path):
    monkeypatch.setenv("TTDM_A2A_PUBLIC_URL", ORIGIN)
    app = _app(monkeypatch, tmp_path)
    admin, player, card, path, run, _, base = setup_scene(app)
    world = UUID(base["world_id"])
    game = player.get("/api/v2/games?view=player").get_json()["items"][0]
    token = connect((admin, player, card, game, path, run, None))
    client = app.test_client()
    choice = "Try a new approach"
    assert choice not in call(client, token, {"op": "observe"})["actions"]
    assert admin.put(grant_path(world), json={"enabled": True}).status_code == 200
    menu = call(client, token, {"op": "observe"})
    assert choice in menu["actions"]
    attempt = dict(
        op="act",
        turn=menu["turn"],
        action=choice,
        approach=dict(goal="Find a draft", method="Watch a candle flame"),
    )
    result = call(client, token, attempt)
    assert result["accepted"] and result == call(client, token, attempt)
    worker = LiveAdjudicator(app.extensions["campaign_operator_tools"], None)
    assert (
        worker.visit(
            app.extensions["simulation"], world, Judge({"mode": "CLARIFY", "question": "TARGET"})
        )
        == 1
    )
    advance_peer_clock(monkeypatch)
    next_view = call(client, token, {"op": "observe"})
    assert next_view["scene"]["recent_attempt"] == {
        **attempt["approach"],
        "outcome": "CLARIFY",
        "clarify": "TARGET",
    }
    assert next_view["turn"] != menu["turn"]
