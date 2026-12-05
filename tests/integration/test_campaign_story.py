from __future__ import annotations

from copy import deepcopy
from datetime import timedelta

import pytest

from cognition.choice_store import PostgresChoiceEvidence
from cognition.projector import WorldEventProjector
from domains.tabletop.campaign.faction_plans import SCHEDULE, STOCKS, read_factions
from domains.tabletop.campaign.setup import SETUP
from domains.tabletop.campaign.story import CHOOSE, CONFIGURE, DIRECTOR, visible_offers
from domains.tabletop.world_time import read_clock
from kernel.control import ControllerState
from tests.integration.test_campaign_corrections import state_at, submit
from tests.integration.test_character_deliberation import handoff, model_worker
from tests.integration.test_relationship_snapshot_repairs import fresh_client
from tests.integration.test_world_time import prepare
from tests.unit.kernel.test_world_time import NOW, api_command
from tests.unit.tabletop.test_campaign_story import adventure

pytestmark = pytest.mark.integration


def test_story_raid_and_faction_work_continue_without_a_player_and_choices_keep_consequences(
    isolated_integration_stack, monkeypatch, tmp_path
):
    app, (admin, player, card, path, _, npc, scope) = prepare(
        isolated_integration_stack, monkeypatch, tmp_path
    )
    hero = card["entity_id"]
    world, story = adventure(hero)
    wharf, saltworks = [row["zone_id"] for row in world["locations"]]
    world["factions"][1].update(leader_id=npc, members=[hero, npc])
    world["placements"].append({"entity_id": npc, "zone_id": wharf, "x": 12, "y": 11})
    api_command(admin, scope, SETUP, {"definition": world}, "setup")
    api_command(admin, scope, CONFIGURE, {"definition": story}, "story")
    original_position = deepcopy(
        state_at(app, scope).projections["tabletop.spatial.positions"][hero]
    )
    clock = read_clock(state_at(app, scope))
    assert clock is not None
    api_command(
        admin,
        scope,
        "tabletop.clock.configure",
        {
            "expected_epoch": clock.epoch,
            "executor_actor_id": str(clock.executor_actor_id),
            "paused": False,
            "seconds_per_tick": 10,
            "wall_time": NOW.isoformat(),
        },
        "running-clock",
    )
    faction = {
        "faction_id": "boats",
        "kind": "SCOUT",
        "location_id": wharf,
        "item": "timber",
        "due_seconds": 8,
    }
    planned = submit(admin, scope, SCHEDULE, faction, "scout", body=npc)
    assert planned.status_code == 200, planned.get_json()
    before = player.get(f"{path}/scene")
    assert before.status_code == 200 and "story_opportunities" not in before.get_json()

    restarted, operator = fresh_client(tmp_path)
    runner = restarted.extensions["world_runner"]
    assert runner.run_once(NOW + timedelta(seconds=1)) == 1
    opening = state_at(restarted, scope)
    assert opening.projections[STOCKS][saltworks]["resources"]["salt"] == 6
    assert opening.projections[DIRECTOR]["singleton"]["ending"] is None
    assert opening.projections["tabletop.spatial.positions"][hero] == original_position
    assert read_factions(opening)["boats"].faction.gold == 5
    available = player.get(f"{path}/scene").get_json()["story_opportunities"]
    assert [row["scene_id"] for row in available] == ["crossroads"]
    assert "Harbor abandoned" not in str(available)
    chosen = submit(
        player,
        scope,
        CHOOSE,
        {"scene_id": "crossroads", "choice_id": "leave"},
        "choose",
        body=hero,
    )
    assert chosen.status_code == 200, chosen.get_json()
    assert chosen.get_json()["result"]["result"]["ending"] == "Harbor abandoned"
    assert runner.run_once(NOW + timedelta(seconds=2)) == 1
    final = state_at(restarted, scope)
    assert final.projections[STOCKS][saltworks]["resources"]["salt"] == 4
    before_retry = final.state_hash
    assert runner.run_once(NOW + timedelta(seconds=2)) == 0
    assert state_at(restarted, scope).state_hash == before_retry
    replay = operator.get(f"/api/v2/branches/{scope['branch_id']}/replay")
    assert replay.status_code == 200 and replay.get_json()["verified"]
    assert replay.get_json()["state_hash"] == before_retry


@pytest.mark.parametrize(
    ("backstory", "prior_choices", "use_model", "expected", "ending", "salt"),
    [
        (
            "A peaceful negotiator who offers terms and a truce.",
            False,
            False,
            "bargain",
            "Uneasy truce",
            6,
        ),
        (
            "A sailor who wants to leave and escape by boat.",
            False,
            False,
            "leave",
            "Harbor abandoned",
            4,
        ),
        (
            "I always walk away and stay out of other people's disputes.",
            False,
            False,
            None,
            None,
            6,
        ),
        (
            "A peaceful negotiator who offers terms and a truce.",
            True,
            False,
            "leave",
            "Harbor abandoned",
            4,
        ),
        ("A courier between ports.", False, True, "leave", "Harbor abandoned", 4),
    ],
)
def test_unattended_route_uses_pinned_card_and_human_choices(
    isolated_integration_stack,
    monkeypatch,
    tmp_path,
    backstory,
    prior_choices,
    use_model,
    expected,
    ending,
    salt,
):
    monkeypatch.setenv("TTDM_DELIBERATION_MODE", "off")
    app, (admin, player, card, path, run, _, scope) = prepare(
        isolated_integration_stack, monkeypatch, tmp_path
    )
    hero = card["entity_id"]
    card_path = f"/api/v2/player/characters/{card['character_id']}"
    assert (
        player.patch(card_path, json={"authored_identity": {"backstory": backstory}}).status_code
        == 200
    )
    revision = player.get(card_path + "/history").get_json()["items"][-1]
    binding = player.get(path + "/character-binding", query_string={"run_id": run}).get_json()[
        "binding"
    ]
    pinned = player.post(
        path + "/character-binding",
        json={
            "character_id": card["character_id"],
            "run_id": run,
            "card_revision_id": revision["revision_id"],
            "replaces_binding_id": binding["binding_id"],
        },
    )
    assert pinned.status_code == 200, pinned.get_json()

    world, story = adventure(hero)
    clue = story["set_pieces"][1]
    if prior_choices:
        clue["opens_seconds"] = 22
        clue["deadline_seconds"] = 50
        for opened in (1, 12):
            practice = deepcopy(clue)
            practice.update(scene_id=f"prior-{opened}", opens_seconds=opened, prerequisites=[])
            for choice in practice["effect"]["choices"]:
                choice.pop("ending")
            story["set_pieces"].append(practice)
    api_command(admin, scope, SETUP, {"definition": world}, "setup")
    api_command(admin, scope, CONFIGURE, {"definition": story}, "story")
    projector = WorldEventProjector(isolated_integration_stack.database_url)

    def advance(start, end, epoch=1):
        api_command(
            admin,
            scope,
            "tabletop.clock.advance",
            {
                "expected_epoch": epoch,
                "expected_seconds": start,
                "to_seconds": end,
            },
            f"advance-{end}",
        )
        projector.run_once(limit=1000)

    humans = set()
    if prior_choices:
        advance(0, 1)
        for opened, next_time in ((1, 12), (12, 22)):
            manual = submit(
                player,
                scope,
                CHOOSE,
                {
                    "scene_id": f"prior-{opened}",
                    "choice_id": "leave",
                },
                f"manual-{opened}",
                body=hero,
            )
            assert manual.status_code == 200, manual.get_json()
            humans.add(manual.get_json()["event"]["event_id"])
            advance(opened, next_time)
    else:
        advance(0, 10)

    before = state_at(app, scope)
    clock = read_clock(before)
    assert clock is not None
    visible = player.get(path + "/scene").get_json()["story_opportunities"]
    assert [choice["text"] for choice in visible[0]["choices"]] == ["Offer terms", "Leave by boat"]
    api_command(
        admin,
        scope,
        "tabletop.clock.configure",
        {
            "expected_epoch": clock.epoch,
            "executor_actor_id": str(clock.executor_actor_id),
            "paused": False,
            "wall_time": NOW.isoformat(),
        },
        "run-clock",
    )
    state = ControllerState.model_validate(handoff(player, path, run))
    received = []

    class Provider:
        model_version = "route-choice-provider-fixture"

        def complete(self, request):
            received.append(request)
            return {
                "action": "Choose option 2 for opportunity 1",
                "rationale": "Board the boat and leave the harbor.",
                "confidence": 0.9,
            }

    worker = model_worker(tmp_path, Provider() if use_model else None, run, monkeypatch)
    assert worker.run_once() == 1
    after = state_at(app, scope)
    director = after.projections[DIRECTOR]["singleton"]
    progress = director["scenes"]["crossroads"]
    assert director["ending"] == ending
    recorded = [
        item
        for item in worker.snapshot().command_history[state.branch_id]
        if item.proposal.input_origin == "STAND_IN"
    ]
    assert len(recorded) == 1
    action = recorded[0].proposal
    assert action.embodied_entity_id == state.entity_id and action.decision_trace_id
    assert (action.command_type, progress["choice_id"]) == (
        (CHOOSE, expected) if expected else ("tabletop.spatial.move", None)
    )
    if expected is None:
        assert not visible_offers(after, state.entity_id)
        assert progress["stage"] == "OFFERED"
        assert (
            after.projections["tabletop.spatial.positions"][hero]
            != (before.projections["tabletop.spatial.positions"][hero])
        )
    if use_model:
        assert action.model_version == Provider.model_version
        assert len(received) == 1
        fiction = received[0].situation["story_opportunities"][0]
        assert fiction["title"] == "Mira's Warning"
        assert fiction["walk_away"] in received[0].allowed_actions
        assert fiction["choices"][1] == {
            "action": "Choose option 2 for opportunity 1",
            "text": "Leave by boat",
        }
        assert all(
            word not in str(fiction) for word in ("crossroads", "bargain", "Harbor abandoned")
        )

    evidence = PostgresChoiceEvidence(isolated_integration_stack.database_url)
    assert {str(event) for event, _ in evidence.read(state.scope, state.owner_actor_id)} == humans
    active_clock = read_clock(after)
    assert active_clock is not None
    api_command(
        admin,
        scope,
        "tabletop.clock.configure",
        {
            "expected_epoch": active_clock.epoch,
            "executor_actor_id": str(active_clock.executor_actor_id),
            "paused": True,
            "wall_time": NOW.isoformat(),
        },
        "pause-clock",
    )
    advance(active_clock.seconds, 60, epoch=active_clock.epoch + 1)
    final = state_at(app, scope)
    if expected is None:
        assert final.projections[DIRECTOR]["singleton"]["scenes"]["crossroads"]["stage"] == "MISSED"
    assert final.projections[STOCKS][world["locations"][1]["zone_id"]]["resources"]["salt"] == salt
