from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from unittest.mock import Mock

import pytest

from cognition.activities import ActivityWindow
from kernel.api.lantern import read_private, write_private
from kernel.lantern import company
from kernel.lantern.conversation_memory import pending_question, settle_question
from kernel.lantern.exchanges import independent_exchange
from tests.unit.kernel.test_lantern_independent_exchanges import together
from tests.unit.kernel.test_lantern_memory import SOUTH, road, seat, think

pytestmark = pytest.mark.unit


def test_suspension_precedes_voice_and_body_availability():
    for busy in (True, False):
        assert not ActivityWindow(False, busy).eligible(voice_work=True)
    assert not ActivityWindow(True, True).eligible(voice_work=False)
    assert ActivityWindow(True, True).eligible(voice_work=True)
    assert ActivityWindow(True, False).eligible(voice_work=False)


def test_question_resumes_only_for_same_listener_across_restart(tmp_path):
    view = together()
    heard = view["scene"]["heard_speech"]
    view["hearing_window"] = [dict(occurrence="one", speaker="torren", own=False)]
    view["speech_references"] = {"friend": "torren", "Vesper": "vesper"}
    ctx = dict(heard=heard, name="Lark", job=view["scene"]["escort"])
    player = {}
    assert pending_question(view, ctx, player, ["Torren"])["occurrence"] == "one"
    save = tmp_path / "table.json"
    write_private(save, {"player": player})
    player = read_private(save)["player"]
    assert pending_question(view, ctx, player, []) is None
    view["speech_references"]["friend"] = "another"
    assert pending_question(view, ctx, player, ["Torren"]) is None
    heard.append(dict(speaker="Vesper", text=heard[0]["text"]))
    view["hearing_window"].append(dict(occurrence="two", speaker="vesper", own=False))
    assert pending_question(view, ctx, player, ["Vesper"])["occurrence"] == "two"
    settle_question(player, dict(asked_by="Vesper", question_for_you=heard[0]["text"]))
    view["speech_references"]["friend"] = "torren"
    assert pending_question(view, ctx, player, ["Torren"])["occurrence"] == "one"
    settle_question(player, dict(asked_by="Torren", question_for_you=heard[0]["text"]))
    assert pending_question(view, ctx, player, ["Torren"]) is None
    heard.append(dict(heard[0]))
    view["hearing_window"].append(dict(occurrence="three", speaker="torren", own=False))
    assert pending_question(view, ctx, player, ["Torren"])["occurrence"] == "three"


def test_hearing_own_accepted_line_never_hides_an_intervening_warning():
    before = together()
    before["hearing_window"] = [dict(occurrence="one", speaker="torren", own=False)]
    now = deepcopy(before)
    now["scene"]["heard_speech"].append(dict(speaker="Lark", text="My reply."))
    now["hearing_window"].append(dict(occurrence="two", speaker=None, own=True))
    assert not independent_exchange(before, now, None, walking=True)
    assert independent_exchange(before, now, None, walking=True, own_receipt="My reply.")
    now["scene"]["heard_speech"].append(dict(speaker="Cinder", text="Look out!"))
    now["hearing_window"].append(dict(occurrence="three", speaker="cinder", own=False, aside=True))
    assert not independent_exchange(before, now, None, walking=True, own_receipt="My reply.")


def test_ready_again_during_a_reply_keeps_the_listener_and_landmark():
    ready = together()
    busy = deepcopy(ready)
    busy["turn"] = "recovering"
    busy["scene"]["physical_wait"] = 1
    busy["scene"]["destinations"][0]["steps"] = []
    busy["actions"] = busy["speech_actions"]
    assert company.review_choice(busy, ready, "say", "A teacher.", reply_to="Torren")[0] == "say"
    ready["scene"]["destinations"][0]["x"] += 1
    assert company.review_choice(busy, ready, "say", "A teacher.", reply_to="Torren")[0] is None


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
