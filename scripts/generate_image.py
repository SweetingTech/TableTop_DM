"""Opt-in, host-side OpenRouter image generation. No campaign data is read."""

from __future__ import annotations

import argparse
import base64
import json
import os
import uuid
from pathlib import Path
from urllib.request import HTTPRedirectHandler, Request, build_opener

ROOT = Path(__file__).resolve().parents[1]
ENDPOINT = "https://openrouter.ai/api/v1/images"
LIMIT = 32 * 1024 * 1024


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def settings(path: Path) -> tuple[str, str]:
    keys = ("TTDM_OPENROUTER_IMAGE_MODEL", "OPENROUTER_API_KEY")
    values = {}
    if path.is_file():
        for line in path.read_text(encoding="utf-8-sig").splitlines():
            name, _, value = line.partition("=")
            if name.strip() in keys:
                values[name.strip()] = value.strip().strip("\"'")
    model, key = (os.getenv(k) or values.get(k, "") for k in keys)
    if not model or not key or not key.isascii() or not key.isprintable():
        raise ValueError("Set TTDM_OPENROUTER_IMAGE_MODEL and OPENROUTER_API_KEY in .env.")
    return model, key


def generate(prompt: str, directory: Path, *, env: Path = ROOT / ".env") -> Path:
    model, key = settings(env)
    if not prompt.strip() or len(prompt) > 4000:
        raise ValueError("Enter a description of 1 to 4000 characters.")
    try:
        request = Request(
            ENDPOINT,
            data=json.dumps({"model": model, "prompt": prompt.strip()}).encode(),
            headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
        )
        with build_opener(NoRedirect()).open(request, timeout=120) as response:
            raw = response.read(LIMIT + 1)
        if len(raw) > LIMIT:
            raise ValueError
        data = base64.b64decode(json.loads(raw)["data"][0]["b64_json"], validate=True)
        if data.startswith(b"\x89PNG\r\n\x1a\n"):
            suffix = ".png"
        elif data.startswith(b"\xff\xd8\xff"):
            suffix = ".jpg"
        elif data.startswith(b"RIFF") and data[8:12] == b"WEBP":
            suffix = ".webp"
        else:
            raise ValueError
    except (OSError, TypeError, ValueError, KeyError, IndexError) as exc:
        status = getattr(exc, "code", None)
        detail = f" (HTTP {status})" if isinstance(status, int) else ""
        raise ValueError(f"OpenRouter image request failed{detail}.") from None
    directory.mkdir(exist_ok=True, parents=True)
    output = directory / (uuid.uuid4().hex + suffix)
    with output.open("xb") as stream:
        stream.write(data)
    return output


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prompt", help="Text to send to the selected image model")
    args = parser.parse_args()
    try:
        model, _ = settings(ROOT / ".env")
        prompt = args.prompt
        if prompt is None:
            print(f"OpenRouter image model — {model}")
            print("Only your prompt is sent. Generation may cost credits. Leave blank to cancel.")
            prompt = input("Describe the scene or portrait > ").strip()
            if not prompt:
                return
        print(generate(prompt, ROOT / ".local-run" / "images"))
    except (ValueError, OSError) as exc:
        parser.exit(1, (str(exc) if isinstance(exc, ValueError) else "Image I/O failed.") + "\n")


if __name__ == "__main__":
    main()
