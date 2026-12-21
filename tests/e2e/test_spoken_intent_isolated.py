"""Device dictation through the real console. No microphone, network speech or live provider."""

import json
import secrets
import subprocess
import sys
import threading
from uuid import UUID

import pytest
from playwright.sync_api import expect
from werkzeug.serving import make_server

from domains.tabletop.campaign.operator.adjudication import LiveAdjudicator
from kernel.api.app import create_app
from tests.e2e.test_character_binding_isolated import _QuietRequests
from tests.unit.kernel.test_campaign_operator_principal import grant_path
from tests.unit.kernel.test_live_adjudication import Judge
from tests.unit.kernel.test_speech_combat_behavior import setup_scene

pytestmark = pytest.mark.e2e

SPEECH = r"""
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Speech
if (!([System.Speech.Recognition.SpeechRecognitionEngine]::InstalledRecognizers() |
        Where-Object { $_.Culture.Name -eq 'en-US' })) { exit 77 }
$voice = New-Object System.Speech.Synthesis.SpeechSynthesizer
$engine = [System.Speech.Recognition.SpeechRecognitionEngine]::new([cultureinfo]'en-US')
$engine.LoadGrammar((New-Object System.Speech.Recognition.DictationGrammar))
try {
    foreach ($line in @('Find the missing shipment', 'Look for footprints')) {
        $wav = New-Object System.IO.MemoryStream
        $voice.SetOutputToWaveStream($wav)
        $voice.Speak($line)
        $voice.SetOutputToNull()
        $wav.Position = 0
        $engine.SetInputToWaveStream($wav)
        $heard = $engine.Recognize()
        if (!$heard) {throw 'No speech recognized'}
        @{text=$heard.Text; wav_bytes=$wav.Length; recognizer=$engine.RecognizerInfo.Name;
          source=$line; voice=$voice.Voice.Name} | ConvertTo-Json -Compress
        $engine.SetInputToNull()
        $wav.Dispose()
    }
} finally {
    $voice.Dispose()
    $engine.Dispose()
}
"""


@pytest.mark.skipif(sys.platform != "win32", reason="Uses Windows offline dictation")
def test_spoken_intent_reaches_adjudicator(browser, monkeypatch, tmp_path):
    audio = subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", SPEECH],
        capture_output=True,
        text=True,
        timeout=45,
        check=False,
    )
    if audio.returncode == 77:
        pytest.skip("No US English speech recognizer installed")
    audio.check_returncode()
    utterances = [json.loads(line) for line in audio.stdout.splitlines()]
    assert len(utterances) == 2
    for sample in utterances:
        assert sample["wav_bytes"] > 44 and sample["text"].strip()
    for key in ("DATABASE_URL", "REDIS_URL", "QDRANT_URL"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("TTDM_OPERATOR_TOKEN", secrets.token_urlsafe(32))
    app = create_app(artifact_root=tmp_path / "app")
    admin, player, _, _, _, _, base = setup_scene(app)
    world = UUID(base["world_id"])
    assert admin.put(grant_path(world), json={"enabled": True}).status_code == 200
    worker = LiveAdjudicator(app.extensions["campaign_operator_tools"], None)
    server = make_server("127.0.0.1", 0, app, request_handler=_QuietRequests)
    serving = threading.Thread(target=server.serve_forever, daemon=True)
    serving.start()
    try:
        with browser.new_context() as context:
            context.add_cookies(
                [
                    {
                        "name": "ttdm_session",
                        "value": player.get_cookie("ttdm_session").value,
                        "domain": "127.0.0.1",
                        "path": "/",
                    }
                ]
            )
            page = context.new_page()
            page.goto(f"http://127.0.0.1:{server.server_port}/v2/game")
            panel = page.get_by_role("region", name="DM ruling")
            for label, sample in zip(("Goal", "Method"), utterances, strict=True):
                panel.get_by_role("textbox", name=label).focus()
                page.keyboard.insert_text(sample["text"])
            panel.get_by_role("button", name="Ask for a ruling").click()
            expect(panel.get_by_role("button", name="Withdraw attempt")).to_be_visible()
            judge = Judge(dict(mode="CLARIFY", question="TARGET"))
            visits = worker.visit(app.extensions["simulation"], world, judge)
            assert visits == len(judge.calls) == 1
            request = judge.calls[0].facts["request"]
            received = {k: request[k] for k in ("goal", "method")}
            assert list(received.values()) == [u["text"] for u in utterances]
            expect(panel).to_contain_text("Who or what are you acting on?", timeout=10000)
            print(
                "TTDM_RESULT "
                + json.dumps(
                    dict(
                        audio=utterances,
                        browser=browser.version,
                        received=received,
                        submitted=visits,
                        provider=judge.model_version,
                        clarification="Who or what are you acting on?",
                    )
                )
            )
    finally:
        server.shutdown()
        serving.join(timeout=5)
        server.server_close()
