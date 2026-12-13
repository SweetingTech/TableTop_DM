import base64
import io
import json

import pytest

from scripts import generate_image as art

pytestmark = pytest.mark.unit


def test_only_image_prompt_reaches_openrouter(monkeypatch, tmp_path):
    env = tmp_path / ".env"
    env.write_text("TTDM_OPENROUTER_IMAGE_MODEL=image-model\nOPENROUTER_API_KEY=dummy-key\n")
    monkeypatch.delenv("TTDM_OPENROUTER_IMAGE_MODEL", raising=False)
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    image = b"\x89PNG\r\n\x1a\nexample"

    class Transport:
        def open(self, req, timeout):
            assert req.full_url == "https://openrouter.ai/api/v1/images"
            assert req.get_header("Authorization") == "Bearer dummy-key"
            assert json.loads(req.data) == {"model": "image-model", "prompt": "A lighthouse"}
            return io.BytesIO(json.dumps({"data": [{"b64_json": encoded}]}).encode())

    monkeypatch.setattr(art, "build_opener", lambda handler: Transport())
    encoded = base64.b64encode(image).decode()
    assert art.generate("A lighthouse", tmp_path, env=env).read_bytes() == image
    encoded = "dummy-key"
    with pytest.raises(ValueError, match="^OpenRouter image request failed.$"):
        art.generate("A lighthouse", tmp_path, env=env)
    assert len(list(tmp_path.glob("*.png"))) == 1
