from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from unittest.mock import Mock

import pytest

from cognition.activities import ActivityWindow
from kernel.api.lantern import read_private, write_private
from kernel.lantern import company
from kernel.lantern.conversation_memory import pending_question, settle_question
from kernel.lantern.exchanges import independent_exchange
from kernel.lantern.memory import bind
from tests.unit.kernel.test_lantern_independent_exchanges import together
from tests.unit.kernel.test_lantern_memory import SOUTH, road, seat, think
from tests.unit.kernel.test_lantern_road_dialogue import travelling

pytestmark = pytest.mark.unit


def test_suspension_precedes_voice_and_body_availability():
    for busy in (True, False):
        assert not ActivityWindow(False, busy).eligible(voice_work=True)
    assert not ActivityWindow(True, True).eligible(voice_work=False)
    assert ActivityWindow(True, True).eligible(voice_work=True)
    assert ActivityWindow(True, False).eligible(voice_work=False)


def test_a_fallen_or_ambiguous_companion_cannot_confirm_a_handoff():
    view = together()
    pos = company.travel_context(view)["position"]
    companions = view["scene"]["surroundings"]
    companions[:] = [row for row in companions if row["reference"] == "self"]
    other = dict(name="Torren", reference="smith", position=pos, health=0)
    companions.append(other)
    assert not company.company_in_reach(company.travel_context(view), pos)
    other["health"] = 5
    assert company.company_in_reach(company.travel_context(view), pos) == ["Torren"]
    companions.append(dict(other, reference="someone-else"))
    assert not company.company_in_reach(company.travel_context(view), pos)


def test_new_controller_keeps_experience_but_never_inherits_an_automatic_action(tmp_path):
    view = dict(together(), control_ref="first", character_ref="original")
    state = dict(id="test", seats=dict(Lark=dict(entity="body")), scope=dict(branch_id="root"))
    bind(state, "Lark", view)
    state["seats"]["Lark"].update(
        long_term=dict(places=["Inn"]),
        working=dict(formation={"leg": "outbound"}, trip={"name": "Inn"}),
        pending_replies=[{"speaker": "Torren", "text": "Back home?"}],
        travelling=True,
        follow_up={"action": "GO quay"},
    )
    path = tmp_path / "checkpoint.json"
    write_private(path, state)
    state = read_private(path)
    player = state["seats"]["Lark"]
    bind(state, "Lark", view)
    assert player["travelling"] and player["working"]["formation"]
    changed = dict(view, control_ref="second")
    bind(state, "Lark", changed)
    assert player["long_term"]["places"] and player["pending_replies"]
    assert player["working"] == {"trip": {"name": "Inn"}}
    assert "travelling" not in player and "follow_up" not in player
    assert company.review_choice(view, changed, "GO quay") == (None, "control")
    bind(state, "Lark", dict(changed, character_ref="another"))
    assert not {"pending_replies", "working", "long_term"} & player.keys()


def test_only_selected_formation_continues_then_returns_control(monkeypatch):
    def observe(y, guest, ref="same"):
        v = travelling(y, guest)
        v["speech_references"] = {"guest": ref}
        v["scene"]["surroundings"].append(
            dict(name="Elara", reference="guest", position=dict(area="road", x=5, y=guest))
        )
        return v

    player = seat()
    player.update(escort_stage="outbound", exchanges=["outbound"])

    def elect(s, who, ctx, opts, *args):
        assert "KEEP PACE" in opts and "WAIT" in opts
        return "KEEP PACE", ""

    with ThreadPoolExecutor(max_workers=1) as pool:
        gate = company.WalkingTable(pool)
        counts, ops = think(monkeypatch, player, observe(-3, 0), elect, gate=gate)
        assert counts["formation_accepted"] == 1 and ops[0]["action"] == SOUTH
        counts, ops = think(
            monkeypatch, player, observe(-2, 1), Mock(side_effect=AssertionError), gate=gate
        )
        assert counts["formation_continued"] == 1 and ops[0]["action"] == SOUTH
        for changed in [observe(-1, 1, "another"), observe(-1, 0), observe(-1, 2)]:
            if changed["scene"]["escort"]["traveller_here"]["y"] == 2:
                changed["speech_revision"] = "warning"
            counts, ops = think(
                monkeypatch, deepcopy(player), changed, Mock(return_value=("WAIT", "")), gate=gate
            )
            assert counts.get("formation_rechecks") and not ops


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
