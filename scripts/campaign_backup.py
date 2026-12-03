#!/usr/bin/env python3
"""Back up a stopped TableTop DM Compose project or restore into a fresh project."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
import tarfile
import uuid
from pathlib import Path, PurePosixPath
from typing import BinaryIO

PARTS = {
    "postgres_data": "postgres",
    "redis_data": "redis",
    "qdrant_data": "qdrant",
    "artifacts_data": "app",
}
MANIFEST = "manifest.json"
PROJECT_LABEL = "com.docker.compose.project"
VOLUME_LABEL = "com.docker.compose.volume"
RESTORE_LABEL = "io.tabletop-dm.restore"


def docker(*args: str) -> str:
    check = subprocess.run(["docker", *args], text=True, capture_output=True, check=True)
    return check.stdout.strip()


def valid_project(project: str) -> str:
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,62}", project):
        raise ValueError("expected a Docker Compose project name")
    return project


def volume_label(volume: str, key: str) -> str:
    return docker("volume", "inspect", "--format", f'{{{{index .Labels "{key}"}}}}', volume)


def verify_volume(volume: str, project: str, part: str) -> None:
    if volume_label(volume, PROJECT_LABEL) != project or volume_label(volume, VOLUME_LABEL) != part:
        raise ValueError(f"volume {volume} is not the expected Compose project volume")


def require_unmounted(volumes: list[str]) -> None:
    for volume in volumes:
        if docker("ps", "--quiet", "--filter", f"volume={volume}"):
            raise ValueError(f"stop the Compose project before copying {volume}")


def service_image(project: str, service: str, volume: str) -> str:
    containers = docker(
        "ps",
        "--all",
        "--quiet",
        "--filter",
        f"label={PROJECT_LABEL}={project}",
        "--filter",
        f"label=com.docker.compose.service={service}",
    ).splitlines()
    if len(containers) != 1:
        raise ValueError(f"the stopped Compose service {service} must have one retained container")
    container = containers[0]
    mounts = docker(
        "inspect", "--format", "{{range .Mounts}}{{println .Name}}{{end}}", container
    ).splitlines()
    if volume not in mounts:
        raise ValueError(f"Compose service {service} is missing {volume}")
    return docker("inspect", "--format", "{{.Image}}", container)


def archive_part(image: str, volume: str, stream: BinaryIO, *, restore: bool) -> None:
    mount = f"type=volume,source={volume},target=/volume,volume-nocopy"
    command = [
        "docker",
        "run",
        "--pull=never",
        "--rm",
        "--network=none",
        "--user=0:0",
        "--read-only",
    ]
    if restore:
        command.append("-i")
    else:
        mount += ",readonly"
    command.extend(("--mount", mount, "--entrypoint", "/usr/bin/tar", image))
    if restore:
        command.extend(("--extract", "--same-owner", "--same-permissions"))
    else:
        command.append("--create")
    command.extend(("--gzip", "--file=-", "--directory=/volume", "--numeric-owner"))
    if not restore:
        command.append(".")
    subprocess.run(
        command,
        stdin=stream if restore else subprocess.DEVNULL,
        stdout=subprocess.DEVNULL if restore else stream,
        stderr=subprocess.PIPE,
        check=True,
    )


def sha256(stream: BinaryIO) -> str:
    return hashlib.file_digest(stream, "sha256").hexdigest()


def backup(project: str, destination: Path) -> None:
    project = valid_project(project)
    volumes = {part: f"{project}_{part}" for part in PARTS}
    for part, volume in volumes.items():
        verify_volume(volume, project, part)
    require_unmounted(list(volumes.values()))
    images = {
        service: service_image(project, service, volumes[part]) for part, service in PARTS.items()
    }
    destination.mkdir(mode=0o700)
    parts = {}
    for part, volume in volumes.items():
        require_unmounted(list(volumes.values()))
        path = destination / f"{part}.tar.gz"
        with path.open("x+b") as stream:
            archive_part(images["app"], volume, stream, restore=False)
            stream.seek(0)
            parts[part] = {"bytes": path.stat().st_size, "sha256": sha256(stream)}
    require_unmounted(list(volumes.values()))
    manifest = {"version": 1, "source_project": project, "images": images, "parts": parts}
    with (destination / MANIFEST).open("x", encoding="utf-8") as stream:
        json.dump(manifest, stream, indent=2, sort_keys=True)
        stream.write("\n")


def verify_archive(path: Path, size: int, digest: str) -> None:
    if path.is_symlink() or not path.is_file() or path.stat().st_size != size:
        raise ValueError(f"missing or incorrect backup part: {path.name}")
    with path.open("rb") as stream:
        if sha256(stream) != digest:
            raise ValueError(f"checksum mismatch: {path.name}")
    with tarfile.open(path, mode="r|gz") as archive:
        for member in archive:
            member_path = PurePosixPath(member.name)
            if (
                member_path.is_absolute()
                or ".." in member_path.parts
                or "\\" in member.name
                or not (member.isfile() or member.isdir())
            ):
                raise ValueError(f"unsupported backup member in {path.name}")


def verified_manifest(bundle: Path) -> dict:
    manifest_path = bundle / MANIFEST
    if manifest_path.is_symlink():
        raise ValueError("invalid backup manifest path")
    metadata = json.loads(manifest_path.read_text(encoding="utf-8"))
    if not isinstance(metadata, dict) or metadata.get("version") != 1:
        raise ValueError("unsupported backup manifest version")
    source = metadata.get("source_project")
    if not isinstance(source, str):
        raise ValueError("backup manifest is missing its source project")
    valid_project(source)
    images = metadata.get("images")
    if (
        not isinstance(images, dict)
        or set(images) != set(PARTS.values())
        or not all(
            isinstance(image, str) and re.fullmatch(r"sha256:[0-9a-f]{64}", image)
            for image in images.values()
        )
    ):
        raise ValueError("backup manifest has invalid service image identities")
    parts = metadata.get("parts")
    if not isinstance(parts, dict) or set(parts) != set(PARTS):
        raise ValueError("backup manifest must describe all four Compose volumes")
    for part, info in parts.items():
        if (
            not isinstance(info, dict)
            or not isinstance(info.get("bytes"), int)
            or info["bytes"] < 1
        ):
            raise ValueError(f"backup manifest has an invalid size for {part}")
        digest = info.get("sha256")
        if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
            raise ValueError(f"backup manifest has an invalid checksum for {part}")
        verify_archive(bundle / f"{part}.tar.gz", info["bytes"], digest)
    return metadata


def require_fresh_project(project: str) -> None:
    label = f"label={PROJECT_LABEL}={project}"
    if any(
        docker(*args, "--quiet", "--filter", label)
        for args in (("ps", "--all"), ("network", "ls"), ("volume", "ls"))
    ):
        raise ValueError("restore requires a fresh Compose project name")
    existing = set(docker("volume", "ls", "--format", "{{.Name}}").splitlines())
    if any(f"{project}_{part}" in existing for part in PARTS):
        raise ValueError("a destination volume already exists")


def restore(project: str, bundle: Path) -> None:
    project = valid_project(project)
    manifest = verified_manifest(bundle)
    if project == manifest["source_project"]:
        raise ValueError("restore requires a different Compose project")
    require_fresh_project(project)
    for image in set(manifest["images"].values()):
        docker("image", "inspect", "--format", "{{.Id}}", image)
    marker = uuid.uuid4().hex
    created = []
    try:
        for part in PARTS:
            volume = f"{project}_{part}"
            docker(
                "volume",
                "create",
                "--label",
                f"{PROJECT_LABEL}={project}",
                "--label",
                f"{VOLUME_LABEL}={part}",
                "--label",
                f"{RESTORE_LABEL}={marker}",
                volume,
            )
            verify_volume(volume, project, part)
            if volume_label(volume, RESTORE_LABEL) != marker:
                raise ValueError("an existing volume appeared during restore")
            created.append(volume)
            require_unmounted([volume])
            with (bundle / f"{part}.tar.gz").open("rb") as stream:
                # Recheck the exact stream in case it changed after validation.
                if sha256(stream) != manifest["parts"][part]["sha256"]:
                    raise ValueError(f"backup part changed during restore: {part}")
                stream.seek(0)
                archive_part(manifest["images"]["app"], volume, stream, restore=True)
    except (OSError, ValueError, subprocess.CalledProcessError, KeyboardInterrupt):
        for volume in reversed(created):
            try:
                if volume_label(volume, RESTORE_LABEL) == marker:
                    docker("volume", "rm", volume)
            except subprocess.CalledProcessError:
                print(f"could not remove incomplete restore volume {volume}", file=sys.stderr)
        raise


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=("backup", "restore"))
    parser.add_argument("--project", required=True, help="exact Docker Compose project name")
    parser.add_argument("bundle", type=Path, help="private backup directory")
    args = parser.parse_args()
    try:
        if args.operation == "backup":
            backup(args.project, args.bundle)
        else:
            restore(args.project, args.bundle)
    except (ValueError, OSError, tarfile.TarError, subprocess.CalledProcessError) as exc:
        print(f"campaign {args.operation} failed: {exc}", file=sys.stderr)
        return 1
    print(f"campaign {args.operation} complete for Compose project {args.project}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
