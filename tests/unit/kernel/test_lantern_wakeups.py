"""Advance the scheduler from deterministic host signals, without real sleeps."""

from unittest.mock import Mock
from uuid import uuid4

import pytest

from cognition.activities import ActivityWindow
from kernel.api.lantern import Control, Host, read_private, write_private
from kernel.lantern.game import CAST, fresh
from kernel.lantern.wakeups import ActivityScheduler

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    "setting,expected", [("activities", "activities"), ("", "step76"), ("unknown", "step76")]
)
def test_host_selects_once_before_first_elapsed_tick(monkeypatch, tmp_path, setting, expected):
    monkeypatch.setenv("TTDM_LANTERN_RUNTIME", setting)
    state = fresh(str(uuid4()), str(uuid4()), dict.fromkeys(["DM", *CAST], "hosted"))
    state.update(phase="Ready")
    path = tmp_path / "table.json"
    write_private(path, state)
    host = Host(path, "unused", Mock())
    monkeypatch.setattr(host, "work", Mock())
    host.handle(Mock(), Control(action="escort", table=state["id"]), "")
    monkeypatch.setenv("TTDM_LANTERN_RUNTIME", "step76")
    saved = read_private(path)
    assert saved["activity_runtime"] == expected
    assert saved["oil"] == {"elapsed": 0}


def ready(q, now, *, available=True, busy=False, projecting=False):
    return q.plan(
        now,
        {"listener": ActivityWindow(controlled=available, recovering=busy)},
        capacity=1,
        voice=set(),
        projecting={"listener"} if projecting else set(),
        measure=lambda *args: None,
    )


def test_heard_while_busy_coalesces_and_wakes_only_after_rest():
    counts = {}
    q = ActivityScheduler(["speaker", "listener"], counts, 7)
    q.observe(
        0.2,
        {7: {"listener"}, 8: {"speaker", "listener"}, 9: {"listener"}},
        {8: "speaker", 9: "speaker"},
        {"listener"},
    )
    q.finish("listener", 1, 5, True)
    assert counts == {"hearing_during_work": 2, "hearing_coalesced": 1, "hearing_wakeups": 1}
    assert q.heard == {"listener"}
    assert not ready(q, 1, available=False).ready
    assert ready(q, 1, projecting=True).deadline == 1.075
    assert ready(q, 1, projecting=True).deadline == 1.25
    assert ready(q, 1, busy=True).ready == ("listener",)
    q.dispatched("listener", 1)
    q.finish("listener", 1, 5, True)
    q.observe(2, {9: {"listener"}}, {}, set())
    assert not ready(q, 2).ready
    assert not ready(q, 6, busy=True).ready


def test_grants_never_shorten_retry_or_controller_backoff():
    q = ActivityScheduler(["listener"], {})
    q.finish("listener", 1, 2, False)
    q.observe(1.5, {1: {"listener"}}, {}, set())
    assert ready(q, 2.9).deadline == 3
    assert not ready(q, 2.9).ready
    assert ready(q, 3).ready == ("listener",)
