from __future__ import annotations

import secrets

import pytest
from playwright.sync_api import expect

from tests.e2e.test_tactical_choices_isolated import serve_game
from tests.unit.kernel.test_character_binding_api import _app
from tests.unit.kernel.test_world_time import api_command, clock_game

pytestmark = pytest.mark.e2e


def test_campaign_clock_keyboard_mobile_and_player_boundary(browser, monkeypatch, tmp_path):
    app = _app(monkeypatch, tmp_path)
    admin, player, _, _, _, _, base = clock_game(app)
    api_command(
        admin,
        base,
        "tabletop.clock.advance",
        {"expected_epoch": 1, "expected_seconds": 0, "to_seconds": 5},
        "campaign-browser-time",
    )
    clock_path = f"/api/v2/worlds/{base['world_id']}/branches/{base['branch_id']}/clock"
    audit_path = clock_path.removesuffix("/clock") + "/operator/audit"
    password = secrets.token_urlsafe(24)
    created = admin.post(
        "/api/v2/admin/users",
        json={
            "username": "campaign-dm",
            "temporary_password": password,
            "profile": {"display_name": "Campaign DM"},
        },
    )
    assert created.status_code == 201
    user = created.get_json()["user"]["user_id"]
    assert (
        admin.put(
            f"/api/v2/admin/users/{user}/worlds/{base['world_id']}/roles", json={"roles": ["DM"]}
        ).status_code
        == 200
    )
    dm = app.test_client()
    assert (
        dm.post(
            "/api/v2/auth/login", json={"username": "campaign-dm", "password": password}
        ).status_code
        == 200
    )
    assert (
        dm.post(
            "/api/v2/auth/change-password",
            json={"current_password": password, "new_password": secrets.token_urlsafe(24)},
        ).status_code
        == 200
    )
    with serve_game(app, dm, browser) as page:
        console_url = page.url.removesuffix("/game") + "/dm/campaign"
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(console_url)
        expect(page).to_have_url(console_url)
        expect(page).to_have_title("TableTop Simulation Kernel")
        expect(page.get_by_role("heading", name="Campaign console")).to_be_visible()
        expect(page.locator(".workspace-context strong")).to_have_text("Dungeon Master")
        expect(page.get_by_text("Day 1, 00:00:05")).to_be_visible()
        expect(page.get_by_text("weed", exact=True)).to_be_visible()
        run = page.get_by_role("button", name="Run world")
        expect(run).to_be_visible()
        run.press("Enter")
        pause = page.get_by_role("button", name="Pause world")
        expect(pause).to_be_visible()
        assert dm.get(clock_path).get_json()["clock"]["paused"] is False
        pause.focus()
        expect(pause).to_be_focused()
        page.keyboard.press("Enter")
        expect(run).to_be_focused()
        assert admin.get(clock_path).get_json()["clock"]["paused"] is True
        expect(page.get_by_text("World clock paused.")).to_be_visible()
        page.screenshot(path=tmp_path / "campaign-console-desktop.png")

        page.get_by_role("button", name="Setup", exact=True).click()
        expect(page.get_by_label("Campaign definition (JSON)")).to_be_visible()
        page.get_by_role("button", name="Install starting world").click()
        expect(page.get_by_text("The starting world is installed.", exact=False)).to_be_visible()

        page.set_viewport_size({"width": 390, "height": 844})
        navigation = page.get_by_role("navigation", name="Primary navigation")
        menu = page.get_by_role("banner")
        expect(navigation).to_be_hidden()
        menu.get_by_role("button", name="Open navigation").press("Enter")
        expect(navigation).to_be_visible()
        menu.get_by_role("button", name="Close navigation").press("Enter")
        expect(navigation).to_be_hidden()
        page.get_by_role("button", name="AI DM", exact=True).click()
        expect(page.get_by_role("heading", name="Campaign audit")).to_be_visible()
        expect(page.get_by_text("No recorded interventions", exact=True)).to_be_visible()
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
        assert not errors
        page.screenshot(path=tmp_path / "campaign-console-mobile.png")

    with serve_game(app, player, browser) as page:
        console_url = page.url.removesuffix("/game") + "/dm/campaign"
        page.goto(console_url)
        expect(page.get_by_role("heading", name="Campaign console")).to_have_count(0)
        expect(page.get_by_role("button", name="Run world")).to_have_count(0)
        assert player.get(audit_path).status_code == 403
