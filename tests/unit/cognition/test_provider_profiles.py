import json
from urllib.error import HTTPError

import pytest

from cognition.openai_compatible import OpenAICompatibleChat, ProviderRequestError
from cognition.provider_settings import ProfileInput, ProviderStore
from kernel.api.provider_settings import Providers, _client
from tests.unit.kernel.test_agent_creation import CHOICE, body, table
from tests.unit.kernel.test_agent_play import call

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    ("kind", "model", "tuned"),
    [
        ("OPENROUTER", "meta/muse-spark-1.1", True),
        ("OPENROUTER", "meta/muse-spark-1.3", True),
        ("OPENROUTER", "meta/muse-ember-1.1:free", True),
        ("CUSTOM", "meta/muse-spark-1.1", False),
        ("OLLAMA", "meta/muse-spark-1.1", False),
        ("OPENROUTER", "another/model", False),
    ],
)
def test_spark_completion_budget_is_scoped_to_its_openrouter_profile(
    monkeypatch, tmp_path, kind, model, tuned
):
    monkeypatch.setenv("TTDM_PROVIDER_DIR", str(tmp_path / "private"))
    providers = Providers(tmp_path / "artifacts", tmp_path / "static")
    row = providers.store.save(
        ProfileInput(
            kind=kind,
            model=model,
            name="Model test",
            api_key="test-only",
            base_url="https://api.example.com/v1" if kind == "CUSTOM" else "",
            roles=["creation", "operator", "dialogue", "deliberation"],
        )
    )
    probe = _client(row, OpenAICompatibleChat, 64, probe=True)
    clients = [probe, providers.author(), providers.operator(None), *providers.characters()]
    limits = [256, 1024, 1024, 512, 1024] if tuned else [64, 512, 1024, 256, 512]
    for client, limit in zip(clients, limits, strict=True):
        payload = json.loads(client._payload("Instruction", "Sample", 0))
        assert payload["max_tokens"] == limit
        assert ("response_format" in payload) == (client is not probe)
        if tuned:
            assert payload["reasoning"] == {"effort": "low", "exclude": True}
        else:
            assert "reasoning" not in payload


def test_spark_keeps_strict_choices_and_rejects_duplicate_abilities(monkeypatch, tmp_path):
    from domains.tabletop.agent_creation import character_schema

    directory = tmp_path / "private"
    monkeypatch.setenv("TTDM_PROVIDER_DIR", str(directory))
    _, _, _, dm, _, path = table(monkeypatch, tmp_path / "game")
    ProviderStore(directory).save(
        ProfileInput(
            kind="OPENROUTER",
            model="meta/muse-spark-1.1",
            name="Test Spark",
            roles=["creation"],
            api_key="test-only",
        )
    )
    attempts = []

    def reply(self, payload, timeout):
        data = json.loads(payload)
        fmt = data["response_format"]["json_schema"]
        assert fmt["strict"]
        fields = fmt["schema"]["properties"]
        assert "uniqueItems" not in fields["priorities"]
        assert fields["priorities"]["minItems"] == fields["priorities"]["maxItems"] == 6
        assert "Ranger" in fields["class_name"]["enum"]
        attempts.append(json.loads(data["messages"][1]["content"]))
        if len(attempts) == 1:
            return json.dumps({**CHOICE, "priorities": ["wisdom"] * 6}), None
        return json.dumps(CHOICE), None

    monkeypatch.setattr(OpenAICompatibleChat, "_chat", reply)
    result = dm.post(path + "/ai-players", json=body("Traveler", "HOSTED"))
    assert result.status_code == 201
    assert len(attempts) == 2 and attempts[1]["correct_fields"] == ["priorities"]
    assert attempts[0]["rolls"] == attempts[1]["rolls"]
    assert character_schema()["properties"]["priorities"]["uniqueItems"]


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


@pytest.mark.parametrize("status", [402, 429, 503, 504])
def test_openrouter_outage_changes_new_decisions_only(monkeypatch, tmp_path, status):
    monkeypatch.setenv("TTDM_PROVIDER_DIR", str(tmp_path / "settings"))
    monkeypatch.setenv("OPENROUTER_API_KEY", "hosted-test")
    monkeypatch.setenv("TTDM_OPENROUTER_BASE_MODEL", "base")
    monkeypatch.setenv("TTDM_OPENROUTER_DM_MODEL", "dm")
    monkeypatch.setenv("TTDM_OLLAMA_FALLBACK_MODEL", "local")
    monkeypatch.setenv("TTDM_PROVIDER_DOCKER", "1")
    pool = Providers(tmp_path / "data", tmp_path / "static")
    voice, planner = pool.characters()
    dm = pool.operator(None)
    assert voice.model_version == planner.model_version == "base"
    assert dm.model_version == pool.author().model_version == "dm"
    assert pool.store.list_profiles() == []
    sent = []

    class Outage:
        def open(self, req, timeout):
            sent.append(req.full_url)
            assert req.get_header("Authorization") == "Bearer hosted-test"
            raise HTTPError(req.full_url, status, "busy", {}, None)

    monkeypatch.setattr("cognition.openai_compatible.build_opener", lambda handler: Outage())
    with pytest.raises(ProviderRequestError):
        voice._chat(b"{}", 1)
    assert pool.operator(None).model_version == "dm"
    with pytest.raises(ProviderRequestError):
        dm._chat(b"{}", 1)
    assert sent == ["https://openrouter.ai/api/v1/chat/completions"] * 2
    for client in (*pool.characters(), pool.operator(None)):
        assert client.model_version == "local"
        assert client.base_url == "http://host.docker.internal:11434/v1"
        assert client.runtime_kind == "LOCAL_LLM" and not client.api_key
    assert pool.author().model_version == "dm"
    assert dm.model_version == "dm" and planner.model_version == "base"
    monkeypatch.setattr("kernel.api.provider_settings.time.monotonic", lambda: float("inf"))
    assert pool.operator(None).model_version == "dm"
    assert pool.characters()[0].model_version == "base"


def test_env_routing_is_opt_in_and_dashboard_roles_win(monkeypatch, tmp_path):
    monkeypatch.setenv("TTDM_PROVIDER_DIR", str(tmp_path / "settings"))
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    monkeypatch.delenv("TTDM_OPENROUTER_BASE_MODEL", raising=False)
    monkeypatch.delenv("TTDM_OPENROUTER_DM_MODEL", raising=False)
    pool = Providers(tmp_path / "data", tmp_path / "static")
    assert pool.characters() == (None, None) and pool.operator(None) is None
    monkeypatch.setenv("TTDM_OPENROUTER_BASE_MODEL", "base")
    pool.store.save(ProfileInput(kind="OLLAMA", model="mine", name="Local", roles=["dialogue"]))
    voice, planner = pool.characters()
    assert voice.model_version == "mine" and voice.api_key == ""
    assert planner.model_version == "base"
