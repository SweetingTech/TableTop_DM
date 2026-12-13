"""Manage a disposable hosted profile offline, optionally probing a real local model."""

import os
import secrets
import threading
import uuid
from urllib.parse import urlsplit

import pytest
from playwright.sync_api import expect
from werkzeug.serving import make_server

from cognition.openai_compatible import OpenAICompatibleChat
from cognition.provider_settings import ProviderStore
from tests.e2e.test_roster_assignment_isolated import _QuietRequests
from tests.unit.kernel.test_api_authorization import _sign_in
from tests.unit.kernel.test_character_binding_api import _app
from tests.unit.kernel.test_hosted_access import account

pytestmark = pytest.mark.e2e

API = "/api/v2/admin/ai-providers"
HOSTED = "Harbor narrator"


def _save(page, panel, secret):
    with page.expect_response(
        lambda r: API in r.url and r.request.method in {"POST", "PUT", "PATCH"}
    ) as saved:
        panel.get_by_role("button", name="Save provider", exact=True).press("Enter")
    assert saved.value.ok
    body = saved.value.text()
    if secret in body or '"api_key"' in body:
        pytest.fail("Saving a profile returned credential material")
    expect(panel.get_by_text("Provider saved.", exact=True)).to_be_visible()
    if page.evaluate(
        "s => JSON.stringify([sessionStorage, localStorage, document.body.innerText]).includes(s)",
        secret,
    ):
        pytest.fail("A saved key was left in browser storage or the page text")


def _read(admin, secret):
    response = admin.get(API)
    assert response.status_code == 200
    body = response.get_data(as_text=True)
    if secret in body or '"api_key"' in body:
        pytest.fail("Listing profiles returned credential material")
    return response.get_json()["items"]


def _local_test(page, panel, admin, secret, base_url, model):
    expect(panel.get_by_role("heading", name="New profile", exact=True)).to_be_visible()
    panel.get_by_label("Profile name", exact=True).fill("Local author")
    panel.get_by_role("combobox", name="Provider", exact=True).select_option("OLLAMA")
    panel.get_by_label("Base URL", exact=True).fill(base_url)
    panel.get_by_label("Model", exact=True).fill(model)
    panel.get_by_label("Character creation", exact=True).check()
    _save(page, panel, secret)
    (local,) = _read(admin, secret)
    assert local["kind"] == "OLLAMA" and local["model"] == model and not local["has_key"]
    assert "creation" in local["roles"]
    row = panel.get_by_role("article", name="Local author", exact=True)
    row.get_by_role("button", name="Test Local author", exact=True).click()
    with page.expect_response(
        lambda r: r.url.endswith(f"{API}/{local['id']}/test") and r.request.method == "POST",
        timeout=90_000,
    ) as probe:
        panel.get_by_role("button", name="Send test request", exact=True).click()
    assert probe.value.ok and probe.value.json()["ok"] is True
    expect(panel.get_by_text("Connection test passed.", exact=True)).to_be_visible()


def test_admin_edits_and_revokes_provider_without_exposing_key(browser, monkeypatch, tmp_path):
    base_url = os.getenv("TTDM_LIVE_CREATION_BASE_URL")
    model = os.getenv("TTDM_LIVE_CREATION_MODEL")
    if bool(base_url) != bool(model):
        pytest.fail("Set both TTDM_LIVE_CREATION_BASE_URL and TTDM_LIVE_CREATION_MODEL")
    if base_url and urlsplit(base_url).hostname not in {"127.0.0.1", "localhost", "::1"}:
        pytest.fail("Use a loopback URL for the optional local model check")
    for key in ("REDIS_URL", "QDRANT_URL"):
        monkeypatch.delenv(key, raising=False)
    for role in ("AI_PLAYER", "DIALOGUE", "OPERATOR", "DELIBERATION"):
        for suffix in ("BASE_URL", "MODEL", "API_KEY"):
            monkeypatch.delenv(f"TTDM_{role}_{suffix}", raising=False)
    directory = tmp_path / "secure"
    monkeypatch.setenv("TTDM_PROVIDER_DIR", str(directory))
    app = _app(monkeypatch, tmp_path / "app")
    admin = _sign_in(app, "admin", "admin123")
    changed = admin.post(
        "/api/v2/auth/change-password",
        json={"current_password": "admin123", "new_password": secrets.token_urlsafe(24)},
    )
    assert changed.status_code == 200
    _, dm = account(app, admin, str(app.extensions["demo_ids"]["world_id"]), ["DM"])
    assert dm.get(API).status_code == 403
    secret = "disposable-" + secrets.token_urlsafe(32)
    server = make_server("127.0.0.1", 0, app, request_handler=_QuietRequests)
    origin = f"http://127.0.0.1:{server.server_port}"
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    context = browser.new_context(viewport={"width": 1440, "height": 1000})
    errors = []
    try:
        cookie = admin.get_cookie("ttdm_session").value
        context.add_cookies([{"name": "ttdm_session", "value": cookie, "url": origin}])
        page = context.new_page()
        page.on("pageerror", lambda error: errors.append(type(error).__name__))
        page.goto(origin + "/v2/admin", wait_until="networkidle")
        open_panel = page.get_by_role("button", name="AI providers", exact=True)
        open_panel.click()
        panel = page.get_by_role("region", name="AI provider settings")
        row = panel.get_by_role("article", name=HOSTED, exact=True)
        key = panel.get_by_label("API key", exact=True)
        panel.get_by_label("Profile name", exact=True).fill(HOSTED)
        panel.get_by_role("combobox", name="Provider", exact=True).select_option("OPENROUTER")
        panel.get_by_label("Model", exact=True).fill("sample/storyteller")
        panel.get_by_label("Dialogue", exact=True).check()
        expect(key).to_have_attribute("type", "password")
        key.fill(secret)

        # Saving/editing must never perform a paid probe. Restore the real transport
        # before the optional local test, which requires a separate confirmation.
        attempted = threading.Event()

        def reject_call(*args, **kwargs):
            attempted.set()
            raise AssertionError("A hosted request was attempted without confirmation")

        with monkeypatch.context() as offline:
            offline.setattr(OpenAICompatibleChat, "_chat", reject_call)
            _save(page, panel, secret)
            expect(row).to_be_visible()
            (saved,) = _read(admin, secret)
            assert saved["kind"] == "OPENROUTER" and saved["has_key"]
            assert "dialogue" in saved["roles"]
            identity = uuid.UUID(saved["id"])
            assert dm.delete(f"{API}/{identity}").status_code == 403
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            page.set_viewport_size({"width": 390, "height": 844})
            page.reload(wait_until="networkidle")
            open_panel.click()
            row.get_by_role("button", name=f"Edit {HOSTED}", exact=True).click()
            expect(panel.get_by_label("Profile name", exact=True)).to_have_value(HOSTED)
            if key.input_value():
                pytest.fail("The edit form contained a stored key")
            panel.get_by_label("Model", exact=True).fill("sample/storyteller-v2")
            panel.get_by_label("AI DM", exact=True).check()
            _save(page, panel, secret)
            (edited,) = _read(admin, secret)
            assert edited["id"] == saved["id"] and edited["model"] == "sample/storyteller-v2"
            assert edited["has_key"] and {"operator", "dialogue"} <= set(edited["roles"])
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            if ProviderStore(directory).get(identity).api_key.get_secret_value() != secret:
                pytest.fail("Editing with an empty key changed the stored credential")
            row.get_by_role("button", name=f"Delete {HOSTED}", exact=True).click()
            expect(row).to_be_visible()
            panel.get_by_role("button", name="Confirm deletion", exact=True).click()
            expect(panel.get_by_text("Provider deleted.", exact=True)).to_be_visible()
            expect(row).to_have_count(0)
            assert not _read(admin, secret)
            with pytest.raises(KeyError):
                ProviderStore(directory).get(identity)
            assert not attempted.is_set()
        if base_url and model:
            _local_test(page, panel, admin, secret, base_url, model)
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        assert not errors
    finally:
        context.close()
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
