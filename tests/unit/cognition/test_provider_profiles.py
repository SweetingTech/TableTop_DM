import json

import pytest

from cognition.openai_compatible import OpenAICompatibleChat, ProviderRequestError
from cognition.provider_settings import ProfileInput, ProviderStore
from kernel.api.provider_settings import Providers
from tests.unit.kernel.test_agent_creation import CHOICE, body, table
from tests.unit.kernel.test_agent_play import call

pytestmark = pytest.mark.unit


def test_cloud_author_needs_explicit_selection_and_peers_stay_independent(monkeypatch, tmp_path):
    directory = tmp_path / "secure"
    monkeypatch.setenv("TTDM_PROVIDER_DIR", str(directory))
    app, _, _, dm, _, path = table(monkeypatch, tmp_path / "game")
    endpoint = path + "/ai-players"
    store = ProviderStore(directory)
    cloud = ProfileInput(
        kind="OPENROUTER",
        model="story",
        name="External author",
        roles=["creation"],
        api_key="test-only",
    )
    row = store.save(cloud)
    attempts = []

    def complete(self, payload, timeout):
        attempts.append((self.runtime_kind, self.model_version, self.base_url))
        if len(attempts) == 1:
            raise ProviderRequestError("provider_unavailable", "private")
        return json.dumps(CHOICE), None

    monkeypatch.setattr(OpenAICompatibleChat, "_chat", complete)
    roster = dm.get(endpoint).get_json()
    assert roster["local_model"] == "" and roster["hosted_model"] == "story"
    assert dm.post(endpoint, json=body("Old client", "LOCAL")).status_code == 400
    grant = dm.post(endpoint, json=body("Independent", "A2A")).get_json()
    peer = app.test_client()
    assert call(peer, grant["token"], {"op": "roll"})["rolls"]
    assert call(peer, grant["token"], {"op": "create", "character": CHOICE})["status"] == "READY"
    assert not attempts
    reservation = body("Native player", "HOSTED")
    assert dm.post(endpoint, json=reservation).status_code == 400
    other = ProfileInput(
        kind="CUSTOM",
        model="story",
        name="Other author",
        base_url="https://other.example.org/v1",
        roles=["creation"],
        api_key="other",
    )
    store.save(other, row.id)
    assert dm.post(endpoint, json=reservation).status_code == 400
    assert len(attempts) == 1
    store.save(cloud, row.id)
    result = dm.post(endpoint, json=reservation)
    assert result.status_code == 201 and result.get_json()["seat"]["status"] == "READY"
    assert attempts == [("HOSTED_LLM", "story", "https://openrouter.ai/api/v1")] * 2
    assert "test-only" not in result.get_data(as_text=True)


def test_readers_pin_one_version_per_decision_and_never_fall_back_on_corruption(
    monkeypatch, tmp_path
):
    directory = tmp_path / "private"
    monkeypatch.setenv("TTDM_PROVIDER_DIR", str(directory))
    router = Providers(tmp_path / "data", tmp_path / "static")
    store = ProviderStore(directory)
    local = ProfileInput(
        kind="OLLAMA",
        name="Home",
        model="local",
        roles=["operator", "creation", "deliberation", "dialogue"],
    )
    store.save(local)
    first = router.operator(None)
    assert first.runtime_kind == router.author().runtime_kind == "LOCAL_LLM"
    store.save(
        ProfileInput(
            kind="OPENROUTER",
            name="Away",
            model="cloud",
            roles=["operator", "deliberation"],
            api_key="test-only",
        )
    )
    voice, planning = router.characters()
    assert voice.runtime_kind == "LOCAL_LLM" and planning.runtime_kind == "HOSTED_LLM"
    assert first.model_version == "local" and router.operator(first).model_version == "cloud"
    (directory / "profiles.json").write_bytes(b"{")
    assert router.operator(first) is None
    with pytest.raises(ValueError):
        router.characters()
    with pytest.raises(ValueError):
        router.author()


@pytest.mark.parametrize("directory", ["artifacts", "static"])
def test_credentials_require_separate_storage(monkeypatch, tmp_path, directory):
    monkeypatch.setenv("TTDM_PROVIDER_DIR", str(tmp_path / directory / "secrets"))
    with pytest.raises(ValueError):
        Providers(tmp_path / "artifacts", tmp_path / "static")
