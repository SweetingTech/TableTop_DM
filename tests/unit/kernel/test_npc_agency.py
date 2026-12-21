"""Voluntary social choices through real runner, party, speech and control paths."""

from datetime import timedelta
from time import monotonic, sleep
from uuid import UUID, uuid4

import pytest

from cognition.models import RelationshipVector
from cognition.npc_agency import LOSS, SPEAK, TERMS, YIELD, Appeal, response
from domains.tabletop.checks import RESOLVE
from tests.unit.kernel.test_campaign_operator_tools import accepted_tool
from tests.unit.kernel.test_character_binding_api import _app
from tests.unit.kernel.test_general_checks import propose
from tests.unit.kernel.test_live_adjudication import Judge
from tests.unit.kernel.test_party_api import party_command, party_result, party_scene
from tests.unit.kernel.test_party_runtime import prepare_invited_resident
from tests.unit.kernel.test_speech_combat_behavior import setup_scene
from tests.unit.kernel.test_tactical_choices import command, resources
from tests.unit.kernel.test_world_time import NOW, api_command

pytestmark = pytest.mark.unit


def play(app, base):
    runner = app.extensions["character_runner"]
    until = monotonic() + 4
    while not runner.controllers.due() and monotonic() < until:
        sleep(0.02)
    assert runner.run_once() == 1
    record = runner.snapshot().command_history[UUID(base["branch_id"])][-1]
    assert record.proposal.input_origin in {"NPC_POLICY", "NPC_MODEL"}
    return record


def tick(app, number):
    assert app.extensions["world_runner"].run_once(NOW + timedelta(seconds=6 * number)) >= 1


def leave_for_duty(app, game=None):
    game, path, party, _ = prepare_invited_resident(app, game, max_steps=2)
    admin, player, card, player_path, _, npc, base = game
    assert play(app, base).result.result["kind"] == "JOINED"
    assert party_scene(player, player_path)["parties"][0]["member_ids"] == [card["entity_id"], npc]
    tick(app, 1)
    api_command(
        admin,
        base,
        "tabletop.obligation.schedule",
        {
            "participants": [npc, card["entity_id"]],
            "place": {"x": 1, "y": 0},
            "starts_seconds": 15,
            "lead_seconds": 6,
            "duration_seconds": 30,
        },
        "due",
    )
    exit_record = play(app, base)
    assert exit_record.result.result["kind"] == "LEFT"
    assert str(exit_record.proposal.embodied_entity_id) == npc
    assert exit_record.result.result["party_id"] == party
    assert party_scene(admin, path)["parties"] == []
    scene = party_scene(player, player_path)
    assert scene["parties"][0]["member_ids"] == [card["entity_id"]]
    assert "commitment" not in str(scene) and "PRIVATE_NPC_VOW" not in str(scene)
    assert player.get(path + "/scene").status_code == 403
    return game


@pytest.fixture
def app(monkeypatch, tmp_path):
    monkeypatch.setenv("TTDM_LLM_MODE", "mock")
    return _app(monkeypatch, tmp_path)


def test_resident_leaves_for_own_commitment(app):
    leave_for_duty(app)


@pytest.mark.parametrize("offer", ["I will pay you five gold.", "I will not pay five gold."])
def test_negotiation_keeps_authority_and_is_not_a_transfer(app, offer):
    game, _, _, _ = prepare_invited_resident(app, max_steps=3, role="HIRELING")
    _, player, card, path, _, npc, base = game
    assert play(app, base).result.result["text"] == TERMS
    assert npc not in party_scene(player, path)["parties"][0]["member_ids"]
    tick(app, 1)
    said = command(
        player, base, card, SPEAK, {"text": offer, "address": {"listener_id": npc}}, "offer"
    )
    assert said.status_code == 200
    result = play(app, base)
    if result.proposal.command_type == SPEAK:
        tick(app, 2)
        result = play(app, base)
    party = party_scene(player, path)["parties"][0]
    if "not" in offer:
        assert result.result.result["kind"] == "DECLINED"
        assert npc not in party["member_ids"]
    else:
        assert result.result.result["kind"] == "JOINED"
        assert party["roles"] == {npc: "HIRELING"}
    assert all(delta.projection != "tabletop.entities" for delta in result.result.deltas)


def another(app, game, **fields):
    admin, *_, base = game
    new = admin.post(
        f"/api/v2/worlds/{base['world_id']}/entities",
        json={
            "world_id": base["world_id"],
            "branch_id": base["branch_id"],
            "entity_type": "NPC",
            "name": "Courier",
            "controller_actor_id": str(app.extensions["demo_ids"]["actor_id"]),
            "public_state": {"x": 1, "y": 1, "hp": 12, "max_hp": 12, **fields},
        },
    )
    assert new.status_code == 201
    return new.get_json()["entity_id"]


def test_resident_can_change_sides_but_cannot_be_transferred(app):
    game, path, _, _ = prepare_invited_resident(app, max_steps=3)
    admin, player, card, _, _, npc, base = game
    other = another(app, game)
    second = party_result(
        party_command(
            admin, base, other, "create", {"name": "Refuge", "goal": "Care for neighbors"}, "other"
        )
    )["party_id"]
    assert play(app, base).result.result["kind"] == "JOINED"
    tick(app, 1)
    party_result(
        party_command(
            admin, base, other, "invite", {"party_id": second, "invitee_id": npc}, "offer"
        )
    )
    assert (
        command(player, base, card, "tabletop.combat.attack", {"target_id": npc}, "hit").status_code
        == 200
    )
    assert play(app, base).result.result["kind"] == "HOSTILE_EXIT"
    assert not party_scene(admin, path)["parties"]
    tick(app, 2)
    assert play(app, base).result.result["kind"] == "JOINED"
    assert [p["party_id"] for p in party_scene(admin, path)["parties"]] == [second]


@pytest.mark.parametrize("yield_first", [False, True])
def test_wounded_opponent_can_yield_then_move_away_under_own_control(app, yield_first):
    game, _, _, _ = prepare_invited_resident(app, max_steps=3, curious=True)
    admin, player, card, _, _, npc, base = game
    assert play(app, base).result.result["kind"] == "DECLINED"
    tick(app, 1)
    assert (
        command(
            player, base, card, "tabletop.combat.attack", {"target_id": npc}, "strike"
        ).status_code
        == 200
    )
    resources(app, admin, base, npc, hp=5, known_spells=())
    if yield_first:
        decisions = app.extensions["character_decisions"]
        model = Judge(
            {"action": "Respond: yield and disengage", "confidence": 1.0, "rationale": "I am hurt."}
        )
        decisions.provider_reader = None
        decisions.deliberation_provider = model
        assert play(app, base).result.result["text"] == YIELD
        assert "Respond: offer a truce" in model.calls[0].allowed_actions
        decisions.deliberation_provider = None
        tick(app, 2)
        runner = app.extensions["character_runner"]
        sleep(0.15)
        (controller,) = runner.controllers.due()
        turn = decisions.decide(
            controller.scope, controller.executor_actor_id, controller.decision_key, controller
        )
        assert not any("attack" in a.action.lower() for a in turn.outcome.trace.candidates)
    move = play(app, base)
    assert move.proposal.command_type == "tabletop.spatial.move"
    assert move.result.result["destination"] == {"x": 2, "y": 0}


def test_witness_to_a_visible_loss_pauses_without_fabricating_the_cause(app):
    game, _, _, _ = prepare_invited_resident(app, max_steps=2)
    *_, base = game
    assert play(app, base).result.result["kind"] == "JOINED"
    tick(app, 1)
    another(app, game, hp=0, dead=True)
    reaction = play(app, base)
    assert reaction.proposal.command_type == SPEAK
    assert reaction.result.result["text"] == LOSS


def test_attacked_member_breaks_with_party_and_refuses_aggressor(app):
    game, _, party, _ = prepare_invited_resident(app, max_steps=3)
    _, player, card, path, _, npc, base = game
    assert play(app, base).result.result["kind"] == "JOINED"
    tick(app, 1)
    hit = command(player, base, card, "tabletop.combat.attack", {"target_id": npc}, "betray")
    assert hit.status_code == 200, hit.get_json()
    assert play(app, base).result.result["kind"] == "HOSTILE_EXIT"
    tick(app, 2)
    party_result(
        party_command(
            player,
            base,
            card["entity_id"],
            "invite",
            {"party_id": party, "invitee_id": npc},
            "again",
        )
    )
    decisions = app.extensions["character_decisions"]
    model = Judge(
        {
            "action": "Accept party invitation 1",
            "confidence": 1.0,
            "rationale": "Try to override a refusal",
        }
    )
    decisions.provider_reader = None
    decisions.deliberation_provider = model
    assert play(app, base).result.result["kind"] == "DECLINED"
    assert "Accept party invitation 1" not in model.calls[0].allowed_actions
    assert party_scene(player, path)["parties"][0]["member_ids"] == [card["entity_id"]]


def test_changed_goal_cannot_be_substituted_under_a_pending_choice(app):
    game, _, party, _ = prepare_invited_resident(app)
    _, player, card, path, _, npc, base = game
    decisions = app.extensions["character_decisions"]

    def change():
        tick(app, 1)
        party_result(
            party_command(
                player,
                base,
                card["entity_id"],
                "plan",
                {"party_id": party, "goal": "Raid the neighbors."},
                "new-goal",
            )
        )

    model = Judge(
        {"action": "Accept party invitation 1", "confidence": 0.8, "rationale": "Help."}, change
    )
    decisions.provider_reader = None
    decisions.deliberation_provider = model
    assert app.extensions["character_runner"].run_once() == 0
    assert len(model.calls) == 1
    assert npc not in party_scene(player, path)["parties"][0]["member_ids"]
    decisions.deliberation_provider = None
    assert play(app, base).result.result["kind"] == "DECLINED"


@pytest.mark.parametrize("role", ["HIRELING", "FRIEND", "RIVAL", "DEPENDENT"])
def test_departed_body_can_rejoin_under_different_terms(app, role):
    admin, player, card, path, _, npc, base = setup_scene(app)
    owner = card["entity_id"]
    party = party_result(
        party_command(
            player, base, owner, "create", {"name": "Watch", "goal": "Defend the village"}, "form"
        )
    )["party_id"]
    first_role = "FRIEND" if role == "HIRELING" else "HIRELING"
    for i, offered_role in enumerate((first_role, role)):
        offer = party_result(
            party_command(
                player,
                base,
                owner,
                "invite",
                {"party_id": party, "invitee_id": npc, "role": offered_role},
                "offer" + str(i),
            )
        )
        params = {"invitation_id": offer["invitation_id"], "accept": True}
        assert party_command(player, base, npc, "respond", params, "steal").status_code == 403
        ack = party_result(party_command(admin, base, npc, "respond", params, "join" + str(i)))
        assert ack["kind"] == ("JOINED" if not i else "REUNITED")
        assert party_scene(player, path)["parties"][0]["roles"] == {npc: offered_role}
        if not i:
            party_result(
                party_command(
                    admin, base, npc, "leave", {"party_id": party, "reason": "On leave"}, "go"
                )
            )
            assert npc not in party_scene(player, path)["parties"][0].get("roles", {})


@pytest.mark.parametrize(
    ("words", "delivery", "label"),
    [
        ("Please help us", "HESITANT", "refuse"),
        ("Please help us", "ASSURED", "consider"),
        ("I can pay you gold", "ASSURED", "negotiate"),
        ("Trust me", "HESITANT", "evidence"),
        ("Trust me", "ASSURED", "hear"),
        ("Obey me or die", "ASSURED", "threat"),
        ("May I kiss you?", "ASSURED", "boundary"),
    ],
)
def test_words_and_delivery_can_influence_but_never_compel(words, delivery, label):
    offer = Appeal(uuid4(), words, delivery)
    choice = response(offer, RelationshipVector(), offer.favor)
    assert label in choice.action
    assert choice.command_type == SPEAK


def checked_speech(app, game=None):
    game = game or setup_scene(app)
    admin, player, card, path, run, npc, base = game
    bystander = another(app, game)
    words = "Trust me, the road is clear."
    ref = propose((app, *game), goal="PRIVATE_BLUFF", method=words, target_id=npc)
    accepted_tool(
        admin,
        base,
        RESOLVE,
        dict(**ref, mode="CHECK", test=dict(ability="charisma", skill="Deception"), difficulty=1),
        "rule",
        command=True,
    )
    speech = {"text": words, "address": {"listener_id": npc, "attempt_id": ref["attempt_id"]}}
    wrong = {"text": words, "address": {**speech["address"], "listener_id": bystander}}
    assert command(player, base, card, SPEAK, wrong, "swap").status_code == 400
    assert (
        command(player, base, card, SPEAK, {**speech, "text": "Different"}, "changed").status_code
        == 400
    )
    first = command(player, base, card, SPEAK, speech, "say")
    assert first.status_code == 200, first.get_json()
    assert "PRIVATE_BLUFF" not in first.get_data(as_text=True)
    assert all(d["projection"] != "tabletop.checks" for d in first.get_json()["result"]["deltas"])
    assert command(player, base, card, SPEAK, speech, "say").get_json() == first.get_json()
    assert command(player, base, card, SPEAK, speech, "repeat").status_code == 400
    sim = app.extensions["character_runner"].snapshot()
    event = UUID(first.get_json()["event"]["event_id"])
    assert "delivery" in sim.perceptions[event, UUID(npc)].allowed_payload_fields
    assert "delivery" not in sim.perceptions[event, UUID(bystander)].allowed_payload_fields
    assert "delivery" not in sim.perceptions[event, UUID(card["entity_id"])].allowed_payload_fields
    assert not {"attempt_id", "goal", "roll", "method", "listener_id"} & set(
        sim.perceptions[event, UUID(npc)].allowed_payload_fields
    )
    assert party_scene(player, path)["parties"] == []
    return speech


def test_spoken_check_one_use_exact_listener_and_words(app):
    checked_speech(app)


@pytest.mark.parametrize(
    ("dc", "cue", "reply", "influence"),
    [
        (1, "ASSURED", "hear the claim", 0.65),
        (40, "HESITANT", "ask for evidence", -0.65),
    ],
)
def test_same_bluff_different_delivery_changes_perceived_choices(app, dc, cue, reply, influence):
    game, _, _, _ = prepare_invited_resident(app, max_steps=2)
    admin, player, card, path, _, npc, base = game
    tick(app, 1)
    words = "Trust me, the road is clear."
    ref = propose((app, *game), goal="Private bluff", method=words, target_id=npc)
    accepted_tool(
        admin,
        base,
        RESOLVE,
        dict(**ref, mode="CHECK", test=dict(ability="charisma", skill="Deception"), difficulty=dc),
        "judge",
        command=True,
    )
    speech = {"text": words, "address": {"listener_id": npc, "attempt_id": ref["attempt_id"]}}
    said = command(player, base, card, SPEAK, speech, "deliver")
    assert said.status_code == 200
    assert said.get_json()["result"]["result"]["delivery"] == cue
    runner = app.extensions["character_runner"]
    (controller,) = runner.controllers.due()
    decision = runner.decisions.decide(
        controller.scope, controller.executor_actor_id, controller.decision_key, controller
    )
    menu = {a.action: a.factors for a in decision.outcome.trace.candidates}
    assert "Respond: " + reply in menu
    assert menu["Accept party invitation 1"]["heard_offer"] == influence
    assert menu["Decline party invitation 1"]["heard_offer"] == -influence
    # Deciding is not committing. A lie and its delivery cannot add a member.
    assert npc not in party_scene(player, path)["parties"][0]["member_ids"]
    assert play(app, base).proposal.command_id == decision.outcome.proposal.command_id
