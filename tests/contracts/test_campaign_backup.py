from __future__ import annotations

import io
import json
import tarfile

import pytest

from scripts import campaign_backup as backup

pytestmark = pytest.mark.contracts


@pytest.fixture
def bundle(tmp_path):
    images = {service: "sha256:" + "a" * 64 for service in backup.PARTS.values()}
    parts = {}
    for part in backup.PARTS:
        path = tmp_path / f"{part}.tar.gz"
        contents = part.encode()
        info = tarfile.TarInfo("saved-data.txt")
        info.size = len(contents)
        with tarfile.open(path, "w:gz") as archive:
            archive.addfile(info, io.BytesIO(contents))
        with path.open("rb") as stream:
            parts[part] = {"bytes": path.stat().st_size, "sha256": backup.sha256(stream)}
    metadata = {"version": 1, "source_project": "source", "images": images, "parts": parts}
    (tmp_path / backup.MANIFEST).write_text(json.dumps(metadata), encoding="utf-8")
    return tmp_path


def test_missing_or_corrupt_part_leaves_docker_untouched(bundle, monkeypatch):
    calls = []
    monkeypatch.setattr(backup, "docker", lambda *args: calls.append(args))
    path = bundle / "artifacts_data.tar.gz"
    original = path.read_bytes()
    path.write_bytes(original[:-1] + bytes([original[-1] ^ 1]))
    with pytest.raises(ValueError, match="checksum mismatch"):
        backup.restore("restored", bundle)
    path.unlink()
    with pytest.raises(ValueError, match="missing or incorrect backup part"):
        backup.restore("restored", bundle)
    assert calls == []


def test_restore_requires_fresh_distinct_project(bundle, monkeypatch):
    calls = []

    def docker(*args):
        calls.append(args)
        return "existing-container" if args[:2] == ("ps", "--all") else ""

    monkeypatch.setattr(backup, "docker", docker)
    with pytest.raises(ValueError, match="different Compose project"):
        backup.restore("source", bundle)
    assert calls == []
    with pytest.raises(ValueError, match="fresh Compose project"):
        backup.restore("restored", bundle)
    assert all(args[:2] != ("volume", "create") for args in calls)


def test_partial_restore_removes_only_its_new_volumes(bundle, monkeypatch):
    owned = {}
    removed = []

    def docker(*args):
        if args[:2] == ("volume", "create"):
            owned[args[-1]] = dict(label.split("=", 1) for label in args[3:-1:2])
        if args[:2] == ("volume", "rm"):
            del owned[args[-1]]
            removed.append(args[-1])
        return ""

    def archive_part(image, volume, stream, *, restore):
        assert restore
        if volume.endswith("redis_data"):
            raise OSError("fixture extraction failure")

    monkeypatch.setattr(backup, "docker", docker)
    monkeypatch.setattr(backup, "volume_label", lambda volume, label: owned[volume][label])
    monkeypatch.setattr(backup, "archive_part", archive_part)
    with pytest.raises(OSError, match="fixture extraction failure"):
        backup.restore("restored", bundle)
    assert removed == ["restored_redis_data", "restored_postgres_data"]
    assert owned == {}
