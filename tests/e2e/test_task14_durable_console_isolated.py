"""Exercise the reviewed Section M SPA with real cookie sessions and PostgreSQL."""

from __future__ import annotations

import json
import secrets
from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, urlsplit

import pytest
from playwright.sync_api import expect

from cognition.projector import WorldEventProjector
from tests.e2e.test_tactical_choices_isolated import serve_game
from tests.integration.conftest import isolated_integration_stack as isolated_integration_stack
from tests.integration.test_campaign_corrections import spawn, state_at
from tests.integration.test_campaign_protection import bolt
from tests.integration.test_operator_planning import OperatorFixture
from tests.integration.test_operator_tasks import task_path, world_grant
from tests.integration.test_world_time import clock_path, prepare
from tests.unit.kernel.test_tactical_choices import command
from tests.unit.tabletop.test_campaign_story import adventure

pytestmark = pytest.mark.e2e


@pytest.fixture
def campaign(isolated_integration_stack, monkeypatch, tmp_path):
    stack = isolated_integration_stack
    app, (admin, player, card, body_path, run, gardener, scope) = prepare(
        stack, monkeypatch, tmp_path
    )
    password = secrets.token_urlsafe(24)
    username = "browser-dm"
    created = admin.post(
        "/api/v2/admin/users",
        json={
            "username": username,
            "temporary_password": password,
            "profile": {"display_name": "Browser DM"},
        },
    )
    assert created.status_code == 201
    user = created.get_json()["user"]["user_id"]
    grant = admin.put(
        f"/api/v2/admin/users/{user}/worlds/{scope['world_id']}/roles", json={"roles": ["DM"]}
    )
    assert grant.status_code == 200
    dm = app.test_client()
    assert (
        dm.post("/api/v2/auth/login", json={"username": username, "password": password}).status_code
        == 200
    )
    assert (
        dm.post(
            "/api/v2/auth/change-password",
            json={
                "current_password": password,
                "new_password": secrets.token_urlsafe(24),
            },
        ).status_code
        == 200
    )
    return (
        app,
        admin,
        dm,
        player,
        card,
        body_path,
        run,
        gardener,
        scope,
        WorldEventProjector(stack.database_url),
    )


def open_console(page):
    page.goto(page.url.removesuffix("/game") + "/dm/campaign")
    expect(page.get_by_role("heading", name="Campaign console")).to_be_visible()


def test_m1_install_edit_spectate_and_advance_resident_work_without_browsers(browser, campaign):
    app, admin, dm, player, card, _, _, gardener, scope, projector = campaign
    definition, story = adventure(card["entity_id"])
    unrelated_contexts = set(browser.contexts)
    with serve_game(app, dm, browser) as page:
        open_console(page)
        expect(page.get_by_text("weed", exact=True)).to_be_visible()
        expect(page.get_by_text("Day 1, 00:00:00")).to_be_visible()
        page.get_by_role("button", name="Setup", exact=True).click()
        page.get_by_label("Campaign definition (JSON)").fill(json.dumps(definition))
        page.get_by_role("button", name="Install starting world").click()
        expect(page.get_by_text("The starting world is installed.", exact=False)).to_be_visible()
        page.get_by_label("Story definition (JSON)").fill(json.dumps(story))
        page.get_by_role("button", name="Install story milestones").click()
        expect(
            page.get_by_text("3 authored milestones are installed.", exact=False)
        ).to_be_visible()
        faction = page.get_by_role("combobox", name="Faction")
        faction.select_option("guild")
        page.get_by_label("Faction name").fill("Wharf Watch")
        page.get_by_role("button", name="Save faction").click()
        expect(faction.locator("option:checked")).to_have_text("Wharf Watch")

        moved = command(
            player, scope, card, "tabletop.spatial.move", {"dx": 1, "dy": 0}, "m1-story-move"
        )
        assert moved.status_code == 200, moved.get_json()
        projector.run_once(limit=1000)
        page.get_by_role("button", name="Story", exact=True).click()
        page.get_by_label("View from").select_option(card["entity_id"])
        expect(page.get_by_text("Raid at the Saltworks", exact=True)).to_be_visible()
        spectator = page.locator(".campaign-story").get_by_text("moves", exact=False)
        expect(spectator).to_be_visible()
        story_text = spectator.inner_text()

        page.get_by_role("button", name="Clock & activity", exact=True).click()
        page.get_by_label("Simulated seconds per tick").fill("3")
        page.get_by_label("Conversation pacing").select_option("fixed")
        expect(page.get_by_label("Conversation pacing")).to_have_value("fixed")
        page.get_by_role("combobox", name="Run until").select_option("time")
        page.get_by_label("Stop at simulated second").fill("6")
        page.get_by_role("button", name="Run world").click()
        unattended = page.get_by_text("Continues while the world worker runs")
        expect(unattended).to_be_visible()
        unattended_text = unattended.inner_text()

    assert set(browser.contexts) == unrelated_contexts
    clock_before = admin.get(clock_path(scope)).get_json()
    assert clock_before["clock"]["seconds_per_tick"] == 3
    assert not clock_before["clock"].get("adaptive")
    assert clock_before["clock"]["until_seconds"] == 6
    runner = app.extensions["world_runner"]
    now = datetime.now(UTC)
    assert [runner.run_once(now + timedelta(seconds=offset)) for offset in (10, 20, 30)] == [
        1,
        1,
        0,
    ]
    stopped = admin.get(clock_path(scope)).get_json()
    assert stopped["clock"]["seconds"] == 6 and stopped["clock"]["paused"]
    assert stopped["activities"][gardener]["progress_seconds"] == 6
    with serve_game(app, dm, browser) as page:
        open_console(page)
        time_view = page.get_by_text("Day 1, 00:00:06")
        expect(time_view).to_be_visible()
        page.get_by_label("Conversation pacing").select_option("adaptive")
        page.get_by_role("combobox", name="Run until").select_option("time")
        page.get_by_label("Stop at simulated second").fill("10")
        page.get_by_role("button", name="Run world").click()
        expect(page.get_by_role("button", name="Pause world")).to_be_visible()
        assert admin.get(clock_path(scope)).get_json()["clock"]["adaptive"]
        page.get_by_role("button", name="Pause world").click()
        expect(page.get_by_role("button", name="Run world")).to_be_visible()
        assert admin.get(clock_path(scope)).get_json()["clock"]["adaptive"]
        print(
            json.dumps(
                {
                    "faction": "Wharf Watch",
                    "spectator_story": story_text,
                    "unattended_label": unattended_text,
                    "browser_contexts_during_ticks": 0,
                    "world_time_after_ticks": time_view.inner_text(),
                    "timed_stop_paused": stopped["clock"]["paused"],
                    "weeding_seconds": stopped["activities"][gardener]["progress_seconds"],
                }
            )
        )


def test_m2_m5_private_instruction_through_durable_runner_and_recoverable_fetch_states(
    browser, campaign
):
    app, admin, dm, player, card, _, _, _, scope, _ = campaign
    world_grant(admin, scope)
    runner = app.extensions["operator_task_runner"]
    runner.provider = OperatorFixture({"steps": [{"tool": "world.inspect"}]})
    instruction = "Verify that our scout is alive"
    with serve_game(app, dm, browser) as page:
        page.get_by_role("link", name="Dungeon Master", exact=True).click()
        page.get_by_role("link", name="Campaign console", exact=False).click()
        expect(page.get_by_role("heading", name="Campaign console")).to_be_visible()
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        held = []

        def hold(route):
            held.append(route)

        page.route("**/operator/tasks", hold)
        page.get_by_role("button", name="AI DM", exact=True).click()
        loading = page.get_by_text("Loading private AI DM tasks", exact=True)
        expect(loading).to_be_visible()
        loading_text = loading.inner_text()
        assert held
        held.pop().continue_()
        empty = page.get_by_text("No AI DM tasks", exact=True)
        expect(empty).to_be_visible()
        empty_text = empty.inner_text()
        page.unroute("**/operator/tasks", hold)

        page.get_by_role("button", name="Clock & activity", exact=True).click()
        page.route("**/operator/tasks", lambda route: route.abort(), times=1)
        page.get_by_role("button", name="AI DM", exact=True).click()
        failure = page.get_by_role("alert")
        expect(failure).to_be_visible()
        error_text = failure.inner_text()
        failure.get_by_role("button", name="Retry", exact=True).click()
        expect(empty).to_be_visible()
        page.get_by_label("Instruction", exact=True).fill(instruction)
        page.get_by_text("Set a specific outcome", exact=True).click()
        page.get_by_label("Outcome conditions (JSON)", exact=True).fill(
            json.dumps(
                {
                    "conditions": [{"kind": "BODY_ALIVE", "entity_id": card["entity_id"]}],
                }
            )
        )
        page.get_by_role("button", name="Queue instruction").click()
        row = page.get_by_role("listitem").filter(has_text=instruction)
        expect(row).to_contain_text("QUEUED")
        queued = row.inner_text()
        for _ in range(4):
            if not runner.run_once():
                break
        expect(row).to_contain_text("COMPLETED", timeout=12000)
        row.get_by_text(instruction, exact=True).click()
        steps = row.get_by_role("list", name="Verified steps")
        expect(steps).to_contain_text("world.inspect")
        expect(steps).to_contain_text("world.verify")
        assert not errors
        completion = steps.inner_text()
    denied = player.get(task_path(scope)).status_code
    assert denied == 403
    with serve_game(app, player, browser) as page:
        expect(page.get_by_role("link", name="Dungeon Master")).to_have_count(0)
        page.goto(page.url.removesuffix("/game") + "/dm/campaign")
        expect(page.get_by_role("heading", name="Campaign console")).to_have_count(0)
    print(
        json.dumps(
            {
                "real_browser_loading": loading_text,
                "empty_after_load_and_retry": empty_text,
                "error_after_one_aborted_request": error_text,
                "before_run": queued,
                "after_run": "COMPLETED",
                "verified_steps": completion,
                "player_tasks_http": denied,
                "player_operator_navigation_visible": False,
            }
        )
    )


def test_m3_protect_capture_preview_restore_and_invalidate_open_player_scene(browser, campaign):
    app, admin, dm, player, card, body_path, _, _, scope, projector = campaign
    actor = app.extensions["demo_ids"]["actor_id"]
    protected = spawn(admin, scope, actor, "Test ferryman", x=1, y=1, hp=2, max_hp=6)
    caster = spawn(
        admin,
        scope,
        actor,
        "Test raider",
        x=1,
        y=2,
        hp=10,
        max_hp=10,
        mana=8,
        max_mana=8,
        known_spells=["ARCANE_BOLT"],
    )
    before = scope["branch_id"]
    world = scope["world_id"]
    viewpoints = f"/api/v2/worlds/{world}/viewpoints"
    with serve_game(app, dm, browser) as page:
        open_console(page)
        page.get_by_role("button", name="Timeline", exact=True).click()
        expect(page.get_by_text("No retained checkpoints", exact=True)).to_be_visible()
        page.get_by_role("combobox", name="Character").select_option(protected)
        page.get_by_label("Expires at simulated second").fill("100")
        page.get_by_label("Reason", exact=True).fill("Keep the ferry crossing open for the test")
        page.get_by_role("button", name="Save protection").click()
        expect(page.get_by_text("RULE ENABLED", exact=True)).to_be_visible()
        projector.run_once(limit=1000)
        page.get_by_text("Capture a checkpoint", exact=True).click()
        page.get_by_role("button", name="Hold world for capture").click()
        expect(page.get_by_label("Checkpoint label")).to_be_visible()
        page.get_by_label("Checkpoint label").fill("Before the test raid")
        page.get_by_role("button", name="Capture and release").click()
        expect(
            page.get_by_role("combobox", name="Checkpoint").locator("option:checked")
        ).to_have_text("Before the test raid · 0s")

        hit = bolt(admin, scope, caster, protected, "m3-protected-hit", legacy=True)
        assert hit.status_code == 200, hit.get_json()
        assert state_at(app, scope).projections["tabletop.entities"][protected]["hp"] == 1
        page.get_by_role("button", name="AI DM", exact=True).click()
        expect(page.get_by_text("Fatal damage limited", exact=False)).to_be_visible()
        page.get_by_role("button", name="Timeline", exact=True).click()

        moved = command(
            player, scope, card, "tabletop.spatial.move", {"dx": 1, "dy": 0}, "m3-discarded-move"
        )
        assert moved.status_code == 200, moved.get_json()
        projector.run_once(limit=1000)
        discarded_event = moved.get_json()["event"]["event_id"]
        before_scene = player.get(body_path + "/scene").get_json()
        assert discarded_event in {
            row["source_event_id"] for row in before_scene["recent_observations"]
        }
        page.get_by_label("Reason for restoring").fill("Return before the test raid")
        page.get_by_text("Include factual corrections", exact=True).click()
        page.get_by_label("Corrections (JSON)").fill(
            json.dumps(
                [
                    {"fact": "HIT_POINTS", "entity_id": card["entity_id"], "hit_points": 6},
                ]
            )
        )
        page.get_by_role("button", name="Preview restoration").click()
        preview = page.get_by_role("list", name="Planned corrections")
        expect(preview).to_contain_text("Set hit points to 6")
        preview_text = preview.inner_text()
        assert dm.get(viewpoints).get_json()["timeline"]["branch_id"] == before

        player_context = browser.new_context()
        player_context.add_cookies(
            [
                {
                    "name": "ttdm_session",
                    "value": player.get_cookie("ttdm_session").value,
                    "domain": "127.0.0.1",
                    "path": "/",
                }
            ]
        )
        player_page = player_context.new_page()
        player_page.goto(page.url.removesuffix("/dm/campaign") + "/game")
        draft = player_page.get_by_label("Command or dialogue", exact=True)
        expect(player_page.locator(".event-row").first).to_be_visible()
        draft.fill("Private draft on the archived timeline")
        reads = []
        player_page.on(
            "request", lambda req: reads.append(req.url) if "/scene" in req.url else None
        )
        try:
            page.get_by_role("button", name="Activate restored timeline").click()
            resume = page.get_by_role("button", name="Resume restored world")
            expect(resume).to_be_visible(timeout=15000)
            expect(page.get_by_text("Restored timeline", exact=True)).to_be_visible()
            after = dm.get(viewpoints).get_json()["timeline"]["branch_id"]
            assert after != before
            history = page.get_by_label("History branch")
            expect(history.locator("option:checked")).to_contain_text("Active timeline")
            expect(history.locator(f"option[value='{before}']")).to_contain_text(
                "Archived timeline"
            )
            player_page.bring_to_front()
            expect(draft).to_have_value("", timeout=15000)
            assert any(
                f"/branches/{after}/" in url
                and "after_event_id" not in parse_qs(urlsplit(url).query)
                for url in reads
            )
            after_scene = player.get(body_path.replace(before, after) + "/scene").get_json()
            assert discarded_event not in {
                row["source_event_id"] for row in after_scene["recent_observations"]
            }
            page.get_by_role("button", name="Resume restored world").click()
            expect(resume).to_have_count(0)
            assert (
                dm.get(clock_path({**scope, "branch_id": after})).get_json()["clock"]["paused"]
                is False
            )
            assert (
                state_at(app, {**scope, "branch_id": after}).projections["tabletop.entities"][
                    card["entity_id"]
                ]["hp"]
                == 6
            )
        finally:
            player_context.close()
    audit_path = clock_path(scope).removesuffix("/clock") + "/operator/audit"
    denied = player.get(audit_path).status_code
    assert denied == 403
    print(
        json.dumps(
            {
                "retained_checkpoint": "Before the test raid",
                "preview": preview_text,
                "protection": {
                    "enabled": True,
                    "hit_points_after_protected_hit": 1,
                    "audit_visible": True,
                },
                "timeline_changed": True,
                "new_timeline_hp": 6,
                "clock_resumed": True,
                "archived_draft_cleared": True,
                "successor_scene_request_without_old_cursor": True,
                "discarded_event_excluded_from_successor": True,
                "player_audit_http": denied,
            }
        )
    )
