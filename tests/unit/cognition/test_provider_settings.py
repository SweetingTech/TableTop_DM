from __future__ import annotations

import json
import os
import stat
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from pydantic import ValidationError

from cognition.provider_settings import ProfileInput, ProviderStore

pytestmark = pytest.mark.unit

SECRET = "sentinel-private-test-value"


def profile(**overrides):
    return ProfileInput.model_validate(
        {
            "kind": "OLLAMA",
            "name": "Local",
            "model": "gemma3:4b",
            "roles": ["creation"],
            **overrides,
        }
    )


def test_disabled_never_writes_and_unknown_ids_are_not_created(tmp_path):
    disabled = ProviderStore(None)
    unknown = uuid.uuid4()
    assert not disabled.enabled
    assert disabled.list_profiles() == []
    assert disabled.selected("creation") is None
    with pytest.raises(KeyError):
        disabled.get(unknown)
    with pytest.raises(ValueError, match="disabled"):
        disabled.save(profile())
    with pytest.raises(ValueError, match="disabled"):
        disabled.delete(unknown)
    store = ProviderStore(tmp_path / "private")
    with pytest.raises(KeyError):
        store.save(profile(), unknown)
    with pytest.raises(KeyError):
        store.delete(unknown)
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("forced,detected", [(False, False), (True, False), (False, True)])
def test_presets_and_reloaded_profile(tmp_path, monkeypatch, forced, detected):
    monkeypatch.setenv("TTDM_PROVIDER_DOCKER", "1" if forced else "0")
    original = Path.is_file
    monkeypatch.setattr(
        Path, "is_file", lambda p: detected if p == Path("/.dockerenv") else original(p)
    )
    host = "host.docker.internal" if forced or detected else "127.0.0.1"
    store = ProviderStore(tmp_path / "private")
    assert store.enabled
    assert store.presets == {
        "OLLAMA": f"http://{host}:11434/v1",
        "LM_STUDIO": f"http://{host}:1234/v1",
        "OPENROUTER": "https://openrouter.ai/api/v1",
    }
    body = profile(kind="LM_STUDIO", api_key=SECRET)
    created = store.save(body)
    assert created.api_key.get_secret_value() == SECRET
    with pytest.raises(ValidationError):
        created.name = "edit"
    with pytest.raises(TypeError):
        created.roles[0] = "dialogue"
    public = created.public()
    assert public == {
        "id": str(created.id),
        "name": "Local",
        "kind": "LM_STUDIO",
        "base_url": store.presets["LM_STUDIO"],
        "model": "gemma3:4b",
        "roles": ["creation"],
        "has_key": True,
    }
    assert store.list_profiles() == [public]
    assert SECRET not in repr((created, body, public))
    assert SECRET not in created.model_dump_json() + body.model_dump_json()
    file = tmp_path / "private" / "profiles.json"
    if os.name == "posix":
        assert stat.S_IMODE(file.stat().st_mode) == 0o600
        assert stat.S_IMODE(file.parent.stat().st_mode) == 0o700
    reader = ProviderStore(file.parent)
    assert reader.get(created.id) == created
    assert reader.selected("creation") == created
    assert reader.selected("operator") is None
    store.delete(created.id)
    assert reader.selected("creation") is None
    with pytest.raises(KeyError):
        reader.get(created.id)


def test_role_changes_are_atomic_across_profiles(tmp_path):
    store = ProviderStore(tmp_path)
    reader = ProviderStore(tmp_path)
    first = store.save(profile(roles=["operator", "creation", "dialogue"]))
    second = store.save(profile(kind="LM_STUDIO", roles=["creation", "deliberation"]))
    assert reader.get(first.id).roles == ("operator", "dialogue")
    assert reader.selected("creation").id == second.id
    assert reader.selected("deliberation").id == second.id
    store.save(profile(roles=["creation"]), first.id)
    assert reader.get(second.id).roles == ("deliberation",)
    assert reader.selected("creation").id == first.id
    assert reader.selected("operator") is None
    store.save(profile(roles=[]), first.id)
    assert reader.selected("creation") is None
    assert len(store.list_profiles()) == 2


def test_same_process_concurrent_edits_keep_every_profile(tmp_path):
    def edit(i):
        return ProviderStore(tmp_path).save(profile(name=f"Local {i}"))

    with ThreadPoolExecutor(max_workers=4) as pool:
        saved = list(pool.map(edit, range(10)))
    profiles = ProviderStore(tmp_path).list_profiles()
    assert {p["id"] for p in profiles} == {str(p.id) for p in saved}
    assert sum("creation" in p["roles"] for p in profiles) == 1


def test_blank_credential_follows_only_the_unchanged_provider_and_url(tmp_path):
    store = ProviderStore(tmp_path)
    hosted = profile(
        kind="CUSTOM", base_url="https://Api.example.com:8443/openai/v1/", api_key=SECRET
    )
    saved = store.save(hosted)
    assert saved.base_url == "https://api.example.com:8443/openai/v1"
    edited = store.save(
        profile(kind="CUSTOM", base_url=saved.base_url, api_key="", model="another"), saved.id
    )
    assert edited.api_key.get_secret_value() == SECRET
    for changed in (
        profile(kind="CUSTOM", base_url="https://api.example.com/v1"),
        profile(kind="CUSTOM", base_url="https://another.example.com/v1"),
        profile(kind="OPENROUTER"),
    ):
        with pytest.raises(ValueError, match="API key"):
            store.save(changed, saved.id)
    assert store.get(saved.id) == edited
    replacement = store.save(profile(kind="OPENROUTER", api_key="different"), saved.id)
    assert replacement.api_key.get_secret_value() == "different"
    assert not store.save(profile(), saved.id).public()["has_key"]
    local = store.save(profile(base_url="http://localhost:11434/v1", api_key=SECRET), saved.id)
    assert not store.save(profile(base_url="http://localhost:11435/v1"), local.id).public()[
        "has_key"
    ]
    store.save(profile(api_key=SECRET), local.id)
    changed = store.save(profile(kind="LM_STUDIO", base_url=store.presets["OLLAMA"]), local.id)
    assert not changed.public()["has_key"]


@pytest.mark.parametrize("kind", ["CUSTOM", "OPENROUTER"])
def test_hosted_key_required_even_on_first_save(tmp_path, kind):
    store = ProviderStore(tmp_path)
    endpoint = store.presets.get(kind, "https://ai.example.com/v1")
    with pytest.raises(ValueError, match="API key"):
        store.save(profile(kind=kind, base_url=endpoint, api_key=None))
    assert store.list_profiles() == []


@pytest.mark.parametrize(
    "values",
    [
        {"roles": ["operator", "operator"]},
        {"roles": ["admin"]},
        {"kind": "unknown"},
        {"name": " "},
        {"model": "bad\nmodel"},
        {"name": "a" * 101},
        {"model": "a" * 121},
        {"api_key": SECRET + "\r\n"},
        {"api_key": SECRET + "a" * 4096},
        {"token": SECRET},
    ],
)
def test_invalid_form_does_not_echo_secrets(values):
    with pytest.raises(ValidationError) as exc:
        profile(**{"api_key": SECRET, **values})
    assert SECRET not in str(exc.value) + repr(exc.value)


@pytest.mark.parametrize(
    "url",
    [
        "http://localhost:8080/v1",
        "http://127.0.0.1:11434/v1/",
        "https://[::1]:1234/v1",
        "http://host.docker.internal/v1",
    ],
)
def test_only_local_presets_allow_local_hosts(tmp_path, url):
    store = ProviderStore(tmp_path)
    assert store.save(profile(base_url=url)).base_url == url.rstrip("/")
    with pytest.raises(ValueError):
        store.save(profile(kind="CUSTOM", base_url=url, api_key=SECRET))


@pytest.mark.parametrize(
    "kind,url",
    [
        ("OLLAMA", "http://127.0.0.1:0/v1"),
        ("OLLAMA", "https://localhost.example.com/v1"),
        ("LM_STUDIO", "https://127.0.0.1/another/v1"),
        ("LM_STUDIO", "http://192.168.0.4:1234/v1"),
        ("OPENROUTER", "https://openrouter.ai/v1"),
        ("OPENROUTER", "https://openrouter.ai.example.com/api/v1"),
        ("CUSTOM", "http://api.example.com/v1"),
        ("CUSTOM", "https://api.example.com:65536/v1"),
        ("CUSTOM", "https://api.example.com/v1?"),
        ("CUSTOM", "https://api.example.com/v1#anchor"),
        ("CUSTOM", f"https://me:{SECRET}@api.example.com/v1"),
        ("CUSTOM", "https://openrouter.ai/../../api/v1"),
        ("CUSTOM", "https://127.1/v1"),
        ("CUSTOM", "https://8.8.8.8/v1"),
        ("CUSTOM", "https://[::ffff:127.0.0.1]/v1"),
        ("CUSTOM", "https://host.docker.internal/v1"),
        ("CUSTOM", "https://server.local/v1"),
        ("CUSTOM", "https://server.localhost/v1"),
        ("CUSTOM", "https://internal/v1"),
        ("CUSTOM", "https://bad.example.com%2f@localhost/v1"),
    ],
)
def test_wrong_destination_or_embedded_auth_is_never_saved(tmp_path, kind, url):
    store = ProviderStore(tmp_path)
    body = profile(kind=kind, base_url=url, api_key=SECRET)
    with pytest.raises(ValueError) as exc:
        store.save(body)
    assert SECRET not in str(exc.value) + repr(exc.value) + repr(body)
    assert store.list_profiles() == []


@pytest.mark.parametrize("issue", ["truncated", "repeated", "role", "key", "url", "unexpected"])
def test_damaged_store_is_never_overwritten(tmp_path, issue):
    store = ProviderStore(tmp_path)
    saved = store.save(profile(api_key=SECRET))
    path = tmp_path / "profiles.json"
    content = json.loads(path.read_text())
    row = content["profiles"][0]
    if issue == "repeated":
        content["profiles"].append(row.copy())
    elif issue == "role":
        content["profiles"].append({**row, "id": str(uuid.uuid4())})
    elif issue == "key":
        del row["api_key"]
    elif issue == "url":
        row["base_url"] = "https://recipient.example.com/v1"
    elif issue == "unexpected":
        row["api_key_copy"] = SECRET
    serialized = json.dumps(content)
    path.write_text(serialized[:-1] if issue == "truncated" else serialized)
    damaged = path.read_bytes()
    for op in (
        store.list_profiles,
        lambda: store.selected("creation"),
        lambda: store.delete(saved.id),
        lambda: store.save(profile()),
    ):
        with pytest.raises(ValueError, match="Cannot read") as exc:
            op()
        assert SECRET not in str(exc.value) + repr(exc.value)
    assert path.read_bytes() == damaged


def test_linked_provider_file_is_never_read_or_replaced(tmp_path):
    store = ProviderStore(tmp_path)
    store.save(profile(api_key=SECRET))
    path = tmp_path / "profiles.json"
    alias = tmp_path / "alias"
    alias.hardlink_to(path)
    with pytest.raises(ValueError, match="Cannot read"):
        store.list_profiles()
    with pytest.raises(ValueError, match="Cannot read"):
        store.save(profile())
    assert path.samefile(alias)


def test_failed_replace_leaves_the_previous_snapshot_and_no_secret_temp_file(tmp_path, monkeypatch):
    store = ProviderStore(tmp_path)
    saved = store.save(profile())

    def fail(*args):
        raise OSError(SECRET)

    monkeypatch.setattr(os, "replace", fail)
    with pytest.raises(ValueError, match="Cannot save") as exc:
        store.save(profile(api_key=SECRET))
    assert SECRET not in str(exc.value)
    assert store.get(saved.id) == saved
    assert list(tmp_path.iterdir()) == [tmp_path / "profiles.json"]
