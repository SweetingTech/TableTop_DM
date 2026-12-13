"""An ordinary DM hosts a peer on the built SPA, optionally alongside a local model."""

import json
import os
import secrets
import threading
import uuid

import pytest
import requests
from playwright.sync_api import expect
from werkzeug.serving import make_server

from tests.e2e.test_roster_assignment_isolated import _QuietRequests
from tests.unit.kernel.test_api_authorization import _provision, _sign_in
from tests.unit.kernel.test_character_binding_api import _app

pytestmark = pytest.mark.e2e

LENA = {
    "name": "Lena",
    "species": "Human",
    "class_name": "Bard",
    "background": "Sailor",
    "backstory": "Raised on the quay.",
    "motive": "Find my crew.",
    "bond": "I owe the harbormaster a favor.",
    "priorities": ["charisma", "dexterity", "strength", "intelligence", "wisdom", "constitution"],
}


def _host(app):
    admin = app.test_client()
    admin.environ_base["HTTP_X_TTDM_OPERATOR_TOKEN"] = os.environ["TTDM_OPERATOR_TOKEN"]
    password = secrets.token_urlsafe(24)
    user, _ = _provision(admin, "harborhost", secrets.token_urlsafe(24), password, app)
    world = str(app.extensions["demo_ids"]["world_id"])
    roles = admin.put(f"/api/v2/admin/users/{user}/worlds/{world}/roles", json={"roles": ["DM"]})
    assert roles.status_code == 200
    dm = _sign_in(app, "harborhost", password)
    game = dm.post(
        "/api/v2/dm/games", json={"world_id": world, "name": "Harbor watch", "status": "LIVE"}
    )
    assert game.status_code == 201
    return dm, game.get_json()["game_id"]


def _send(peer, origin, operation):
    request_id = uuid.uuid4().hex
    response = peer.post(
        origin + "/a2a",
        json={
            "jsonrpc": "2.0",
            "id": request_id,
            "method": "SendMessage",
            "params": {
                "message": {
                    "messageId": uuid.uuid4().hex,
                    "role": "ROLE_USER",
                    "contextId": "harbor",
                    "parts": [{"text": json.dumps(operation), "mediaType": "text/plain"}],
                }
            },
        },
        timeout=15,
        allow_redirects=False,
    )
    assert response.status_code == 200
    envelope = response.json()
    assert envelope["id"] == request_id
    if "error" in envelope:
        pytest.fail(f"A2A {operation['op']} failed with code {envelope['error']['code']}")
    reply = envelope["result"]["message"]
    assert reply["role"] == "ROLE_AGENT" and reply["contextId"] == "harbor"
    return json.loads(reply["parts"][0]["text"])


def test_dm_adds_peer_and_observes_created_character(browser, monkeypatch, tmp_path):
    base_url = os.getenv("TTDM_LIVE_CREATION_BASE_URL")
    model = os.getenv("TTDM_LIVE_CREATION_MODEL")
    if bool(base_url) != bool(model):
        pytest.fail("Set both TTDM_LIVE_CREATION_BASE_URL and TTDM_LIVE_CREATION_MODEL")
    for var in ("REDIS_URL", "QDRANT_URL", "TTDM_AI_PLAYER_API_KEY"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("TTDM_AI_PLAYER_BASE_URL", base_url or "")
    monkeypatch.setenv("TTDM_AI_PLAYER_MODEL", model or "")
    server = make_server("127.0.0.1", 0, lambda *_: [], request_handler=_QuietRequests)
    origin = f"http://127.0.0.1:{server.server_port}"
    monkeypatch.setenv("TTDM_A2A_PUBLIC_URL", origin)
    app = _app(monkeypatch, tmp_path)
    dm, game_id = _host(app)
    server.app = app
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    context = browser.new_context(viewport={"width": 1440, "height": 1000})
    errors = []
    try:
        context.add_cookies(
            [{"name": "ttdm_session", "value": dm.get_cookie("ttdm_session").value, "url": origin}]
        )
        page = context.new_page()
        page.on("pageerror", lambda error: errors.append(error))
        page.goto(origin + "/v2/dm", wait_until="networkidle")
        page.get_by_role("button", name="Add one seat (6/20)").click()
        expect(page.get_by_role("button", name="Add one seat (7/20)")).to_be_visible()
        roster = page.get_by_role("region", name="AI players")
        name = roster.get_by_label("AI player name")
        provider = roster.get_by_label("AI provider")
        add = roster.get_by_role("button", name="Add AI player", exact=True)
        name.fill("Harbor peer")
        provider.select_option("A2A")
        add.press("Enter")
        key = roster.get_by_label("AI player bearer key")
        expect(key).to_be_visible()
        expect(key).to_have_attribute("type", "password")
        token = key.input_value()
        if not token:
            pytest.fail("The host did not receive a bearer key")
        seat = roster.get_by_role("article", name="Harbor peer", exact=True)
        expect(seat.get_by_text("WAITING", exact=True)).to_be_visible()
        roster.get_by_role("button", name="Dismiss key").click()
        expect(key).to_have_count(0)
        assert page.evaluate(
            "k => !JSON.stringify([sessionStorage, localStorage]).includes(k)", token
        )

        # The independent peer never receives the host's cookie or operator credentials.
        with requests.Session() as peer:
            peer.trust_env = False
            peer.headers.update({"Authorization": "Bearer " + token, "A2A-Version": "1.0"})
            rolled = _send(peer, origin, {"op": "roll"})
            assert rolled["brief"]["game"] == "Harbor watch"
            assert set(rolled["rolls"]) == {"hp_die", "armor_die"}
            created = _send(peer, origin, {"op": "create", "character": LENA})
        assert created["status"] == "READY"
        sheet = created["character"]
        assert sheet["rolls"] == rolled["rolls"]
        assert sheet["maximum_hit_points"] == 7 + rolled["rolls"]["hp_die"]
        assert sheet["armor_class"] == 10 + rolled["rolls"]["armor_die"]
        assert sheet["ability_scores"]["charisma"] == 15
        for field in LENA.keys() - {"priorities"}:
            assert sheet[field] == LENA[field]

        roster.get_by_role("button", name="Refresh AI players").click()
        expect(seat.get_by_text("READY", exact=True)).to_be_visible()
        expect(seat.get_by_text("Lena", exact=True)).to_be_visible()
        seat.locator("summary").click()
        expect(seat.get_by_role("group", name="Starting abilities")).to_be_visible()
        expect(seat.get_by_text(LENA["backstory"])).to_be_visible()
        expect(key).to_have_count(0)
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        page.set_viewport_size({"width": 390, "height": 844})
        if model:
            name.fill("Harbor local")
            provider.select_option("LOCAL")
            add.click()
            local = roster.get_by_role("article", name="Harbor local", exact=True)
            expect(local.get_by_text("READY", exact=True)).to_be_visible(timeout=120_000)
            expect(local.locator("summary strong")).not_to_be_empty()
            local.locator("summary").click()
            expect(local.get_by_role("group", name="Starting abilities")).to_be_visible()
            expect(key).to_have_count(0)

        for path in (f"/api/v2/dm/games/{game_id}/ai-players", "/api/v2/games?view=dm"):
            response = dm.get(path)
            assert response.status_code == 200
            body = response.get_data(as_text=True)
            if any(key in body for key in (token, '"token":', "token_hash", "a2a_key_hash")):
                pytest.fail("A roster read exposed a credential")
        expect(seat.get_by_text("Lena", exact=True)).to_be_visible()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        assert not errors
    finally:
        context.close()
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
