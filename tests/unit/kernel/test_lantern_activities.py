from concurrent.futures import ThreadPoolExecutor
from unittest.mock import Mock

import pytest

from cognition.activities import ActivityWindow
from kernel.lantern import company
from tests.unit.kernel.test_lantern_memory import SOUTH, road, seat, think

pytestmark = pytest.mark.unit


def test_suspension_precedes_voice_and_body_availability():
    for busy in (True, False):
        assert not ActivityWindow(False, busy).eligible(voice_work=True)
    assert not ActivityWindow(True, True).eligible(voice_work=False)
    assert ActivityWindow(True, True).eligible(voice_work=True)
    assert ActivityWindow(True, False).eligible(voice_work=False)


def test_walking_line_uses_recovery_without_consuming_the_route(monkeypatch):
    player = seat(travelling=True, trip_revision=None)
    with ThreadPoolExecutor(max_workers=1) as pool:
        gate = company.WalkingTable(pool)
        pick = Mock(return_value=("say", "Torren, did you hear the gulls?"))
        _, ops = think(monkeypatch, player, road(-2), pick, gate=gate)
        assert [op["action"] for op in ops] == [SOUTH]
        gate.drafts["Lark"].future.result(timeout=2)
        waiting = road(-1, key="new")
        waiting["scene"]["physical_wait"] = 1
        waiting["scene"]["destinations"][0]["steps"] = []
        waiting["actions"] = waiting["speech_actions"]
        counts, ops = think(monkeypatch, player, waiting, pick, gate=gate)
        assert counts.get("walking_spoken") == 1
        assert len(ops) == 1 and ops[0]["action"].startswith("Say")
        assert "destination" not in ops[0] and player["travelling"]
        counts, ops = think(monkeypatch, player, road(-1, key="new"), pick, gate=gate)
        assert counts["continued"] == 1 and ops[0]["action"] == SOUTH
