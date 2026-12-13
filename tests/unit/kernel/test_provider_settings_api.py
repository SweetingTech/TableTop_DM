"""Provider administration through cookie-authenticated HTTP, with no external I/O."""

import json
import os
import secrets
import uuid

import pytest

from cognition.openai_compatible import OpenAICompatibleChat, ProviderRequestError
from tests.unit.kernel.test_api_authorization import _sign_in
from tests.unit.kernel.test_character_binding_api import _app
from tests.unit.kernel.test_hosted_access import account

pytestmark = pytest.mark.unit

API = "/api/v2/admin/ai-providers"
SECRET = "test-only-credential-not-for-output"
PRIVATE_ERROR = "private diagnostic from provider"
PROFILE = {
    "kind": "OPENROUTER",
    "name": "Harbor voices",
    "base_url": "https://openrouter.ai/api/v1",
    "model": "example/storyteller",
    "roles": ["dialogue"],
}


def checked(response, expected):
    assert response.status_code == expected
    body = response.get_data(as_text=True)
    if SECRET in body or PRIVATE_ERROR in body or (expected < 300 and '"api_key"' in body):
        pytest.fail("Provider settings response disclosed a credential or diagnostic")
    return response.get_json() if body else None


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    """Fail even if an unexpected call is caught by the API's error handling."""
    attempted = []

    def deny(*args, **kwargs):
        attempted.append(True)
        raise ProviderRequestError("provider_unavailable", PRIVATE_ERROR)

    monkeypatch.setattr(OpenAICompatibleChat, "_chat", deny)
    yield
    assert not attempted, "A profile operation contacted a model without a test request"


def signed_in(monkeypatch, tmp_path, *, enabled=True):
    if enabled:
        monkeypatch.setenv("TTDM_PROVIDER_DIR", str(tmp_path / "secure"))
    else:
        monkeypatch.delenv("TTDM_PROVIDER_DIR", raising=False)
    app = _app(monkeypatch, tmp_path / "app")
    app.testing = True
    admin = _sign_in(app, "admin", "admin123")
    changed = admin.post(
        "/api/v2/auth/change-password",
        json={"current_password": "admin123", "new_password": secrets.token_urlsafe(24)},
    )
    assert changed.status_code == 200
    return app, admin


def test_only_a_signed_in_admin_can_read_write_or_probe(monkeypatch, tmp_path):
    app, admin = signed_in(monkeypatch, tmp_path)
    _, dm = account(app, admin, str(app.extensions["demo_ids"]["world_id"]), ["DM", "PLAYER"])
    automation = app.test_client()
    automation.environ_base["HTTP_X_TTDM_OPERATOR_TOKEN"] = os.environ["TTDM_OPERATOR_TOKEN"]
    payload = {**PROFILE, "api_key": SECRET}
    saved = checked(admin.post(API, json=payload), 201)
    path = f"{API}/{saved['id']}"
    for client, status in ((app.test_client(), 401), (dm, 403), (automation, 403)):
        checked(client.get(API), status)
        checked(client.post(API, json=payload), status)
        checked(client.put(path, json=payload), status)
        checked(client.post(path + "/test", json={}), status)
        checked(client.delete(path), status)
    assert checked(admin.get(API), 200)["items"] == [saved]


def test_create_edit_delete_and_missing_profile_are_offline(monkeypatch, tmp_path):
    _, admin = signed_in(monkeypatch, tmp_path)
    initial = checked(admin.get(API), 200)
    assert initial["enabled"] is True and initial["items"] == []
    assert set(initial["presets"]) == {"OLLAMA", "LM_STUDIO", "OPENROUTER"}
    assert initial["presets"]["OPENROUTER"] == PROFILE["base_url"]
    saved = checked(admin.post(API, json={**PROFILE, "api_key": SECRET}), 201)
    identity = uuid.UUID(saved["id"])
    assert saved == {**PROFILE, "id": str(identity), "has_key": True}
    path = f"{API}/{identity}"
    updated = {**PROFILE, "model": "example/second", "roles": ["operator"]}
    edited = checked(admin.put(path, json=updated), 200)
    assert edited == {**updated, "id": str(identity), "has_key": True}
    assert checked(admin.get(API), 200)["items"] == [edited]
    checked(admin.delete(path), 204)
    assert checked(admin.get(API), 200)["items"] == []
    checked(admin.put(path, json={**PROFILE, "api_key": SECRET}), 404)
    checked(admin.post(path + "/test", json={}), 404)
    checked(admin.delete(path), 404)
    assert checked(admin.get(API), 200)["items"] == []


def test_rejected_input_does_not_replace_profile_or_forward_saved_key(monkeypatch, tmp_path):
    _, admin = signed_in(monkeypatch, tmp_path)
    for invalid in (
        PROFILE,
        {**PROFILE, "api_key": SECRET, "roles": ["unknown"]},
        {**PROFILE, "api_key": SECRET + " invalid"},
        {**PROFILE, "api_key": SECRET, "base_url": "https://other.example.com/v1"},
    ):
        checked(admin.post(API, json=invalid), 400)
    assert checked(admin.get(API), 200)["items"] == []
    saved = checked(admin.post(API, json={**PROFILE, "api_key": SECRET}), 201)
    path = f"{API}/{saved['id']}"
    changed = {**PROFILE, "kind": "CUSTOM", "base_url": "https://other.example.com/v1"}
    checked(admin.put(path, json=changed), 400)
    assert checked(admin.get(API), 200)["items"] == [saved]


def test_explicit_probe_uses_preserved_key_and_sanitizes_errors(monkeypatch, tmp_path, caplog):
    _, admin = signed_in(monkeypatch, tmp_path)
    saved = checked(admin.post(API, json={**PROFILE, "api_key": SECRET}), 201)
    path = f"{API}/{saved['id']}"
    checked(admin.put(path, json={**PROFILE, "model": "example/latest", "api_key": ""}), 200)
    calls = []

    def chat(self, payload, timeout):
        calls.append((self.base_url, self.api_key == SECRET, json.loads(payload)["model"]))
        if len(calls) > 1:
            raise ProviderRequestError("provider_unavailable", PRIVATE_ERROR + SECRET)
        return '{"ok":true}', None

    monkeypatch.setattr(OpenAICompatibleChat, "_chat", chat)
    assert checked(admin.post(path + "/test", json={}), 200) == {"ok": True}
    checked(admin.post(path + "/test", json={}), 502)
    assert calls == [(PROFILE["base_url"], True, "example/latest")] * 2
    if SECRET in caplog.text or PRIVATE_ERROR in caplog.text:
        pytest.fail("Provider test leaked a credential or diagnostic into the logs")


def test_disabled_settings_are_readable_but_writes_are_unavailable(monkeypatch, tmp_path):
    _, admin = signed_in(monkeypatch, tmp_path, enabled=False)
    listing = checked(admin.get(API), 200)
    assert listing["enabled"] is False and listing["items"] == []
    payload = {**PROFILE, "api_key": SECRET}
    path = f"{API}/{uuid.uuid4()}"
    checked(admin.post(API, json=payload), 503)
    checked(admin.put(path, json=payload), 503)
    checked(admin.delete(path), 503)
