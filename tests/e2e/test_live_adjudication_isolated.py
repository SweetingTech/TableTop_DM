"""Exercise the served UI, normal player cookies, private checks and automatic scene polling."""

import secrets
import threading
from uuid import UUID

import pytest
from playwright.sync_api import expect
from werkzeug.serving import make_server

from domains.tabletop.campaign.operator.adjudication import LiveAdjudicator
from kernel.api.app import create_app
from tests.e2e.test_character_binding_isolated import _QuietRequests
from tests.unit.kernel.test_campaign_operator_principal import grant_path
from tests.unit.kernel.test_live_adjudication import Judge
from tests.unit.kernel.test_speech_combat_behavior import setup_scene

pytestmark = pytest.mark.e2e


def test_console_attempt_clarification_and_withdrawal(browser, monkeypatch, tmp_path):
    for key in ("DATABASE_URL", "REDIS_URL", "QDRANT_URL"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("TTDM_OPERATOR_TOKEN", secrets.token_urlsafe(32))
    app = create_app(artifact_root=tmp_path / "app")
    admin, player, _, _, _, _, base = setup_scene(app)
    world = UUID(base["world_id"])
    assert admin.put(grant_path(world), json={"enabled": True}).status_code == 200
    worker = LiveAdjudicator(app.extensions["campaign_operator_tools"], None)
    server = make_server("127.0.0.1", 0, app, request_handler=_QuietRequests)
    serving = threading.Thread(target=server.serve_forever, daemon=True)
    serving.start()
    context = browser.new_context(viewport={"width": 390, "height": 844})
    context.add_cookies(
        [
            {
                "name": "ttdm_session",
                "value": player.get_cookie("ttdm_session").value,
                "domain": "127.0.0.1",
                "path": "/",
            }
        ]
    )
    try:
        page = context.new_page()
        page.goto(f"http://127.0.0.1:{server.server_port}/v2/game")
        panel = page.get_by_role("region", name="DM ruling")
        ask = panel.get_by_role("button", name="Ask for a ruling")
        panel.get_by_label("Goal", exact=True).fill("Follow the torn trail")
        method = panel.get_by_role("textbox", name="Method")
        method.fill("Somehow")
        ask.click()
        withdraw = panel.get_by_role("button", name="Withdraw attempt")
        expect(withdraw).to_be_visible()

        def judge(answer):
            assert worker.visit(app.extensions["simulation"], world, Judge(answer)) == 1

        judge(dict(mode="CLARIFY", question="METHOD"))
        expect(panel).to_contain_text("How will you try", timeout=10000)
        expect(method).to_have_value("Somehow")
        method.fill("Compare the tracks by lantern light")
        ask.click()
        expect(withdraw).to_be_visible()
        judge(dict(mode="CHECK", ability="wisdom", difficulty=4))
        expect(panel).to_contain_text("wisdom", timeout=10000)
        expect(panel).to_contain_text("Total")
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
        ask.click()
        withdraw.click()
        expect(panel).to_contain_text("Attempt withdrawn", timeout=10000)
    finally:
        context.close()
        server.shutdown()
        serving.join(timeout=5)
        server.server_close()
