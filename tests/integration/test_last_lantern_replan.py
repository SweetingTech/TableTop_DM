from __future__ import annotations

import os
import secrets
import uuid
from functools import partial

import pytest

from domains.tabletop.campaign.operator.planning import OPERATOR_QUEST_PROMPT_VERSION
from domains.tabletop.campaign.operator.principal import principal_id
from domains.tabletop.campaign.operator.runner import invocation
from domains.tabletop.campaign.operator.tasks import TaskLeaseLost
from domains.tabletop.quests.contracts import QUESTS
from kernel.api.app import create_app
from kernel.database import transaction
from tests.e2e.test_roster_assignment_isolated import _player
from tests.integration.test_operator_planning import OperatorFixture, natural
from tests.integration.test_operator_tasks import submit_task, task_path, world_grant
from tests.integration.test_relationship_snapshot_repairs import fresh_client
from tests.unit.kernel.test_action_time_api import advance_clock
from tests.unit.kernel.test_character_binding_api import accept_player_seat
from tests.unit.kernel.test_world_time import NOW, api_command

pytestmark = pytest.mark.integration


def start_pub(stack, monkeypatch, tmp_path):
    token = secrets.token_urlsafe(32)
    monkeypatch.setenv("DATABASE_URL", stack.database_url)
    monkeypatch.setenv("REDIS_URL", stack.redis_url)
    monkeypatch.setenv("TTDM_OPERATOR_TOKEN", token)
    monkeypatch.setenv("TTDM_OPERATOR_MODE", "off")
    app = create_app(artifact_root=tmp_path)
    admin = app.test_client()
    admin.environ_base["HTTP_X_TTDM_OPERATOR_TOKEN"] = token
    world = admin.post("/api/v2/worlds", json={"name": "The Last Lantern"}).get_json()
    scope = {
        "world_id": world["world_id"],
        "branch_id": world["canonical_branch_id"],
        "run_id": world["current_run_id"],
    }
    game = admin.post(
        "/api/v2/dm/games", json={"world_id": world["world_id"], "name": "Last Lantern table"}
    ).get_json()
    game_path = f"/api/v2/dm/games/{game['game_id']}"
    cast = {}
    for name in ("Nera", "Torren", "Lark", "Serev"):
        user, card, player = _player(admin, app, world["world_id"], uuid.uuid4().hex[:10], name)
        assert (
            admin.put(
                f"/api/v2/admin/users/{user}/worlds/{world['world_id']}/roles",
                json={"roles": ["PLAYER"]},
            ).status_code
            == 200
        )
        accept_player_seat(admin, player, game["game_id"], user)
        assert (
            admin.put(
                game_path + "/members",
                json={
                    "user_id": user,
                    "character_id": card["character_id"],
                    "membership_role": "PLAYER",
                },
            ).status_code
            == 200
        )
        (bound,) = player.get("/api/v2/player/characters").get_json()["items"]
        cast[name] = (player, bound["entity_id"])
    assert admin.patch(game_path, json={"status": "LIVE"}).status_code == 200

    world_grant(admin, scope)
    app, admin = fresh_client(tmp_path)
    operator = str(principal_id(uuid.UUID(world["world_id"])))
    scout, mira, city, quay, smithy, clinic = (str(uuid.uuid4()) for _ in range(6))
    api_command(
        admin,
        scope,
        "tabletop.entity.spawn",
        {
            "entity_id": scout,
            "entity_type": "NPC",
            "name": "Lantern Warden",
            "controller_actor_id": operator,
            "public_state": {"speed": 30, "hp": 10, "max_hp": 10},
        },
        "warden",
    )
    api_command(
        admin,
        scope,
        "tabletop.campaign.setup",
        {
            "definition": {
                "campaign_id": str(uuid.uuid4()),
                "title": "The Last Lantern: Missing Sluice Crew",
                "locations": [
                    {"name": name, "zone_id": zone}
                    for name, zone in (
                        ("Harborport City", city),
                        ("Quay", quay),
                        ("Smithy", smithy),
                        ("Clinic", clinic),
                    )
                ],
                "residents": [
                    {
                        "entity_id": mira,
                        "zone_id": city,
                        "name": "Mira",
                        "x": 0,
                        "y": -1,
                        "gold": 10,
                    }
                ],
                "placements": [
                    {"entity_id": body, "zone_id": zone, "x": x, "y": y}
                    for body, zone, x, y in (
                        (scout, city, 0, 0),
                        (cast["Nera"][1], city, 1, 0),
                        (cast["Torren"][1], city, 0, 1),
                        (cast["Lark"][1], clinic, 1, 1),
                        (cast["Serev"][1], clinic, 2, 1),
                    )
                ],
            }
        },
        "last-lantern",
    )
    api_command(
        admin,
        scope,
        "tabletop.clock.configure",
        {"expected_epoch": 0, "executor_actor_id": operator, "wall_time": NOW.isoformat()},
        "clock",
    )
    return (
        app,
        admin,
        scope,
        cast,
        {"scout": scout, "mira": mira, "city": city, "operator": operator},
    )


def move_step(body, dx, dy):
    return {"tool": "tabletop.spatial.move", "body_id": body, "parameters": {"dx": dx, "dy": dy}}


def crew_quest(admin, scope, ids, *, add_alley=False):
    scout, mira, city, actor = (ids[key] for key in ("scout", "mira", "city", "operator"))
    approaches = [
        {
            "title": "City-side gate",
            "objectives": [
                {
                    "kind": "MOVE",
                    "description": "Reach the lit city-side gate",
                    "zone_id": city,
                    "x": 1,
                    "y": 0,
                }
            ],
        }
    ]
    if add_alley:
        approaches.insert(
            0,
            {
                "title": "Dark alley",
                "objectives": [
                    {
                        "kind": "MOVE",
                        "description": "Reach the unlit sluice alley",
                        "zone_id": city,
                        "x": -1,
                        "y": 0,
                    }
                ],
            },
        )
    quest = api_command(
        admin,
        scope,
        "tabletop.quest.configure",
        {
            "giver_id": mira,
            "title": "Find the missing sluice crew",
            "description": "Check the quay and the city side of the sluice.",
            "objectives": [
                {
                    "kind": "MOVE",
                    "description": "Search the old waypoint",
                    "zone_id": "world",
                    "x": 1,
                    "y": 0,
                }
            ],
            "alternate_approaches": approaches,
            "reward_gold": 7,
        },
        "configure-crew-quest",
    )["result"]["result"]["quest_id"]
    controlled = {**scope, "actor_id": actor, "embodied_entity_id": scout}
    api_command(admin, controlled, "tabletop.quest.accept", {"quest_id": quest}, "accept-quest")
    return quest


@pytest.mark.parametrize("case", ["lost_contact", "quest_condition"])
def test_last_lantern_replaces_the_unfinished_plan_after_restart(
    isolated_integration_stack, monkeypatch, tmp_path, case
):
    stack = isolated_integration_stack
    app, admin, scope, cast, ids = start_pub(stack, monkeypatch, tmp_path)
    scout, city, actor = (ids[key] for key in ("scout", "city", "operator"))
    controlled = {**scope, "actor_id": actor, "embodied_entity_id": scout}
    available = str(uuid.uuid4())
    prefix = {
        "tool": "tabletop.entity.spawn",
        "parameters": {
            "entity_id": available,
            "entity_type": "NPC",
            "name": "Lantern Watch",
        },
    }
    nera, torren = cast["Nera"][1], cast["Torren"][1]
    if case == "lost_contact":
        instruction = (
            "Use the Lantern Warden to invite Nera to the Quay search. "
            "If Nera leaves the pub, invite Torren to the same party."
        )
        party = api_command(
            admin,
            controlled,
            "tabletop.party.create",
            {"name": "Quay search", "goal": "Find the missing crew"},
            "create-search-party",
        )["result"]["result"]["party_id"]
        outcome = {
            "conditions": [
                {"kind": "PARTY_INVITATION", "party_id": party, "invitee_ids": [nera, torren]}
            ]
        }
        initial = {
            "tool": "tabletop.party.invite",
            "body_id": scout,
            "parameters": {"party_id": party, "invitee_id": nera},
        }
        recovery = {**initial, "parameters": {"party_id": party, "invitee_id": torren}}
    else:
        instruction = (
            "Continue the missing sluice crew quest with the Lantern Warden. "
            "If the old waypoint is wrong, take the city-side gate route in the existing quest."
        )
        quest = crew_quest(admin, scope, ids)
        outcome = {"conditions": [{"kind": "QUEST_STATUS", "quest_id": quest, "status": "READY"}]}
        initial = {"tool": "world.verify", "parameters": outcome}
        recovery = move_step(scout, 1, 0)
    advance_clock(admin, scope, 6)
    task = submit_task(
        admin,
        scope,
        natural(scope, instruction, case, outcome=outcome),
    )
    url = f"{task_path(scope)}/{task['task_id']}"
    runner = app.extensions["operator_task_runner"]
    runner.provider = OperatorFixture({"steps": [prefix, initial]})
    assert runner.run_once() == 1
    assert runner.run_once() == 1
    before = admin.get(url).get_json()
    (first_receipt,) = before["progress"]["receipts"]
    if case == "lost_contact":
        nera_client = cast["Nera"][0]
        moved = nera_client.post(
            "/api/v2/commands",
            json={
                **scope,
                "embodied_entity_id": nera,
                "command_type": "tabletop.spatial.move",
                "parameters": {"dx": 1, "dy": 0},
                "idempotency_key": "nera-leaves-the-pub",
            },
        )
        assert moved.status_code == 200, moved.get_json()
        # Expiry between the runner's first lease check and the kernel commit is also fenced.
        stale = runner.queue.claim(uuid.UUID(scope["world_id"]), uuid.UUID(actor))
        assert stale is not None
        with transaction(dsn=stack.admin_url) as connection, connection.cursor() as cursor:
            cursor.execute(
                "UPDATE sim.campaign_operator_tasks SET lease_until=clock_timestamp() "
                "WHERE task_id=%s",
                (task["task_id"],),
            )
        bound, call = invocation(stale.task, stale.task.progress.plan.steps[1], 2)
        with pytest.raises(TaskLeaseLost):
            runner.tools.execute(
                bound,
                initial["tool"],
                call,
                commit_guard=partial(runner.queue.guard_command, stale),
            )
    assert runner.run_once() == 1
    pending = admin.get(url).get_json()
    assert pending["status"] == "QUEUED" and pending["progress"]["replan_pending"], pending
    assert pending["progress"]["receipts"] == [first_receipt]
    (invalidation,) = pending["progress"]["superseded_plans"]
    assert invalidation["number"] == 2
    assert invalidation["plan"] == before["progress"]["plan"]

    restarted, manager = fresh_client(tmp_path)
    loop = restarted.extensions["operator_task_runner"]
    provider = OperatorFixture({"steps": [recovery]})
    loop.provider = provider
    assert loop.run_once() == 1
    replacement = manager.get(url).get_json()
    assert replacement["progress"]["plan"]["steps"][0] == before["progress"]["plan"]["steps"][0]
    assert replacement["progress"]["plan"]["outcome"] == before["progress"]["plan"]["outcome"]
    (request,) = provider.requests
    assert request.outcome.model_dump(mode="json", exclude_none=True) == outcome
    assert request.replacement.completed[0].event_id == uuid.UUID(
        first_receipt["receipt"]["event_id"]
    )
    names = {tool["name"] for tool in request.tools}
    assert not {"revision.activate", "tabletop.timeline.correct", "task.delegate"} & names
    if case == "lost_contact":
        assert request.replacement.reason == "target_unavailable"
        assert (
            next(row for row in request.facts["entities"] if row["entity_id"] == nera)["location"][
                "x"
            ]
            == 2
        )
    else:
        assert request.replacement.reason == "condition_unmet"
        assert request.replacement.checks[0]["observed"] == {"status": "ACTIVE"}
        assert (
            request.facts["quests"][quest]["alternate_approaches"][0]["objectives"][0]["zone_id"]
            == city
        )

    assert loop.run_once() == 1 and loop.run_once() == 1
    finished = manager.get(url).get_json()
    assert finished["status"] == "COMPLETED", finished["progress"]
    assert finished["progress"]["receipts"][0] == first_receipt
    replay = manager.get(f"/api/v2/branches/{scope['branch_id']}/replay").get_json()
    assert replay["verified"]
    if case == "lost_contact":
        invitations = replay["projections"]["tabletop.party_invitations"]
        assert {row["invitee_id"] for row in invitations.values()} == {torren}
    else:
        completed = replay["projections"][QUESTS][quest]
        assert completed["status"] == "READY" and completed["reward_gold"] == 7
        assert completed["evidence"][0]["progress"] == 0
        assert completed["alternate_evidence"][0][0]["progress"] == 1

    with transaction(dsn=stack.admin_url) as connection, connection.cursor() as cursor:
        cursor.execute(
            "SELECT idempotency_key FROM sim.command_log WHERE run_id=%s "
            "AND idempotency_key LIKE %s ORDER BY idempotency_key",
            (scope["run_id"], f"operator-task:{task['task_id']}:%"),
        )
        assert cursor.fetchall() == [
            (f"operator-task:{task['task_id']}:1",),
            (f"operator-task:{task['task_id']}:2:replacement:1",),
        ]


def test_live_local_model_chooses_reachable_alternate_in_the_last_lantern(
    isolated_integration_stack, monkeypatch, tmp_path
):
    endpoint = os.environ.get("TTDM_LIVE_QUEST_BASE_URL")
    model = os.environ.get("TTDM_LIVE_QUEST_MODEL")
    if not endpoint or not model:
        pytest.skip("opt in with a running local OpenAI-compatible model")

    _, manager, scope, _, ids = start_pub(isolated_integration_stack, monkeypatch, tmp_path)
    quest = crew_quest(manager, scope, ids, add_alley=True)
    advance_clock(manager, scope, 6)
    monkeypatch.setenv("TTDM_OPERATOR_MODE", "openai-compatible")
    monkeypatch.setenv("TTDM_OPERATOR_BASE_URL", endpoint)
    monkeypatch.setenv("TTDM_OPERATOR_MODEL", model)
    monkeypatch.setenv("TTDM_OPERATOR_API_KEY", "")
    monkeypatch.setenv("TTDM_OPERATOR_RUNTIME_KIND", "LOCAL_LLM")
    monkeypatch.setenv("TTDM_OPERATOR_TOKEN_PARAMETER", "max_tokens")
    monkeypatch.setenv("TTDM_OPERATOR_MAX_TOKENS", "128")
    monkeypatch.setenv("TTDM_OPERATOR_TIMEOUT", "30")
    monkeypatch.setenv("TTDM_OPERATOR_JSON_MODE", "1")
    app, manager = fresh_client(tmp_path)
    conditions = [{"kind": "QUEST_STATUS", "quest_id": quest, "status": "READY"}]
    task = submit_task(
        manager,
        scope,
        natural(
            scope,
            "Quest route: First check whether the missing sluice crew quest is ready. "
            "If it is still active, choose any reachable alternate approach.",
            "live-alternate-route",
            outcome={"conditions": conditions},
        ),
    )
    url = f"{task_path(scope)}/{task['task_id']}"
    runner = app.extensions["operator_task_runner"]
    assert runner.run_once() == 1
    before = manager.get(url).get_json()["progress"]
    assert before["plan"] is not None, before
    assert before["plan"]["steps"][0]["tool"] == "world.verify", before
    assert runner.run_once() == 1
    waiting = manager.get(url).get_json()["progress"]
    assert waiting["replan_pending"]
    assert waiting["superseded_plans"][0]["reason"] == "condition_unmet"

    restarted, manager = fresh_client(tmp_path)
    runner = restarted.extensions["operator_task_runner"]
    assert runner.run_once() == 1
    replacement = manager.get(url).get_json()["progress"]
    assert not replacement.get("replan_pending"), replacement
    plan = replacement["plan"]
    assert plan["provider_version"] == model
    assert plan["prompt_version"] == OPERATOR_QUEST_PROMPT_VERSION
    assert plan["outcome"] == before["plan"]["outcome"]
    (step,) = plan["steps"]
    assert step["tool"] == "tabletop.spatial.move" and step["body_id"] == ids["scout"]
    dx = step["parameters"]["dx"]
    assert dx in {-1, 1} and step["parameters"]["dy"] == 0
    assert runner.run_once() == 1 and runner.run_once() == 1

    done = manager.get(url).get_json()
    assert done["status"] == "COMPLETED", done["progress"]
    assert done["progress"].get("planning_retries", 0) == 0
    replay = manager.get(f"/api/v2/branches/{scope['branch_id']}/replay").get_json()
    assert replay["verified"]
    result = replay["projections"][QUESTS][quest]
    assert result["status"] == "READY" and result["reward_gold"] == 7
    assert result["evidence"][0]["progress"] == 0
    assert [route[0]["progress"] for route in result["alternate_evidence"]] == (
        [0, 1] if dx == 1 else [1, 0]
    )
    assert [row["receipt"]["tool"] for row in done["progress"]["receipts"]] == [
        "tabletop.spatial.move",
        "world.verify",
    ]
