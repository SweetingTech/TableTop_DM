import pytest

from experiments.activity_lab import run_activity_lab
from kernel.lantern.game import CAST

pytestmark = pytest.mark.unit


def test_six_seats_rotating_partners_in_isolated_branches():
    assert set(CAST) == {"Lark", "Cinder", "Serev", "Nera", "Torren", "Vesper"}
    first = run_activity_lab()
    assert first.canonical_world_unchanged and first.completed == first.trial_count == 3
    assert first.metrics["source_retained"] == first.metrics["source_returned"] == 18
    for case in ("replaced", "impostor", "away", "unaccounted"):
        assert first.metrics["source_" + case] == 0
    for delay in (250, 1000):
        for latency in (500, 1500, 3000):
            prefix = f"wake_{delay}_{latency}_"
            assert first.metrics[prefix + "shared_activities"] == 18
            assert first.metrics[prefix + "shared_step76_predicate"] == (
                18 if delay + latency < 1200 else 0
            )
            assert first.metrics[prefix + "disjoint_activities"] == 0
            assert first.metrics[prefix + "disjoint_step76_predicate"] == 0
    assert first.metrics == run_activity_lab().metrics
    assert first.metrics["ready_speech"] == first.metrics["aside_step"] == 18
    assert first.metrics["aside_reply"] == 18
    assert first.metrics["busy_speech"] == 18
    assert first.metrics["ambient_step"] == first.metrics["ambient_reply"] == 18
    assert first.metrics["unclassified_step"] == first.metrics["unclassified_reply"] == 0
    for name, number in first.metrics.items():
        if name.startswith("move_"):
            assert number == (
                18 if name in {"move_inspection", "move_parallel", "move_progress"} else 0
            ), name
        if name.startswith("ordinary_"):
            assert number == (
                18
                if name
                in {
                    "ordinary_guard",
                    "ordinary_group",
                    "ordinary_incoming",
                    "ordinary_bystander",
                    "ordinary_open_air",
                }
                else 0
            ), name
    for key in ("warning_step", "warning_reply", "unknown_step", "unknown_reply", "busy_physical"):
        assert first.metrics[key] == 0
