"""Delivery accounting uses attempted choices and confirmed game receipts separately."""

from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from threading import Event
from unittest.mock import Mock

import pytest

from kernel.lantern import company
from kernel.lantern.scenes import Interactions
from kernel.lantern.transport import ObservationPending, Pending
from tests.unit.kernel.test_lantern_conversation import player_view

pytestmark = pytest.mark.unit


def test_walk_within_earshot_rebinds_only_with_the_same_conversation():
    old = player_view()
    new = player_view(2)
    friend = new["scene"]["surroundings"][1]
    friend["position"]["x"] += 1
    assert company.reaffirm(old, new, "say") == "say"
    for change in (
        {"position": dict(x=10, y=2, area="road")},
        {"position": dict(x=1, y=1, area="other")},
        {"position": dict(x=1, y=1, area="road", z=1)},
        {"status": "unconscious"},
        {"name": "Torren"},
        {"name": None},
    ):
        changed = deepcopy(new)
        changed["scene"]["surroundings"][1].update(change)
        assert company.reaffirm(old, changed, "say") is None
    new["scene"]["heard_speech"].append(dict(speaker="Lark", text="Wait!"))
    assert company.reaffirm(old, new, "say") is None


def turn(monkeypatch, api, pick, seat=None, stop=None):
    monkeypatch.setattr(company, "check_host", Mock())
    monkeypatch.setattr(company, "choose", pick)
    s = dict(
        phase="Shipment",
        seats={"Nera": dict(key="test", **(seat or {}))},
        oil=dict(paid=False),
        models={"Nera": "hosted"},
        turn=1,
        errors={},
    )
    return company.work(s, "Nera", api, Mock(), stop or Event(), Mock(), Interactions()).state


@pytest.mark.parametrize(
    "result,reason",
    [
        (Pending(), "rejected"),
        (OSError(), "uncertain"),
        (TimeoutError(), "uncertain"),
        (dict(accepted=True, turn="wrong", action="wrong"), "mismatch"),
        (dict(accepted=False), "rejected"),
        (ObservationPending(), "projection"),
    ],
)
def test_unconfirmed_delivery_has_one_reason_and_no_blind_replay(monkeypatch, result, reason):
    view, api = player_view(), Mock()
    api.peer.side_effect = [view, result, ObservationPending()]
    s = turn(monkeypatch, api, Mock(return_value=("say", "Lark, I'm here.")))
    assert s["oil"]["speech_chosen"] == 1
    assert s["oil"][f"speech_{reason}"] == 1
    assert company.speech_total(s["oil"]) == 1
    assert sum(call.args[1]["op"] == "act" for call in api.peer.call_args_list) == 1
    assert "last_question" not in s["seats"]["Nera"]
    assert "recent_lines" not in s["seats"]["Nera"]


def test_repeat_and_invalid_words_never_reach_the_kernel(monkeypatch):
    api = Mock()
    api.peer.return_value = player_view()
    for words, reason in (("I'm here.", "repeat"), ("", "invalid")):
        s = turn(
            monkeypatch, api, Mock(return_value=("say", words)), {"recent_lines": ["I'm here."]}
        )
        assert s["oil"][f"speech_{reason}"] == company.speech_total(s["oil"]) == 1
    assert all(call.args[1]["op"] == "observe" for call in api.peer.call_args_list)


def test_shutdown_after_choice_has_a_distinct_outcome(monkeypatch):
    api, stop = Mock(), Event()
    api.peer.return_value = player_view()

    def pick(*args):
        stop.set()
        return "say", "Lark, I'm here."

    s = turn(monkeypatch, api, pick, stop=stop)
    assert s["oil"]["speech_chosen"] == s["oil"]["speech_cancelled"] == 1
    assert company.speech_total(s["oil"]) == 1
    api.peer.assert_called_once()


def test_overlapping_discussions_refresh_but_other_groups_and_movement_do_not_wait():
    gate, stop = Interactions(), Event()
    joined = Event()

    def join():
        with gate.changed:
            joined.set()
            with gate.discussion({"Lark", "Torren"}, stop) as outcome:
                return outcome

    with ThreadPoolExecutor(max_workers=1) as pool:
        with gate.discussion({"Lark", "Nera"}, stop) as mine:
            assert mine == "ready"
            waiting = pool.submit(join)
            assert joined.wait(2)
            with gate.discussion({"Cinder", "Vesper"}, stop) as other:
                assert other == "ready"
            with gate.reserve({"actor:Lark"}, gate.snapshot()):
                assert not waiting.done()
        assert waiting.result(timeout=2) == "refresh"


@pytest.mark.parametrize("interrupted", [True, False])
def test_projection_recheck_finishes_with_exactly_one_outcome(monkeypatch, interrupted):
    first, fresh, api = player_view(), player_view(2), Mock()
    fresh["scene"]["surroundings"][1]["position"]["x"] += 1
    if interrupted:
        fresh["scene"]["heard_speech"].append(dict(speaker="Lark", text="Wait!"))
    receipt = dict(accepted=True, action=fresh["speech_actions"][0], turn=fresh["turn"])
    api.peer.side_effect = [first, ObservationPending(), fresh, receipt]
    s = turn(monkeypatch, api, Mock(return_value=("say", "Lark, I can help.")))
    assert company.speech_total(s["oil"]) == s["oil"]["speech_chosen"] == 1
    if interrupted:
        assert s["oil"]["speech_stale"] == s["oil"]["stale_conversation"] == 1
        assert api.peer.call_count == 3
    else:
        assert s["oil"]["speech_committed"] == s["oil"]["speech_rebound"] == 1
        assert api.peer.call_args.args[1]["turn"] == fresh["turn"]


def test_supper_may_be_declined_without_telling_anyone_what_to_say(monkeypatch):
    api, view = Mock(), player_view()
    view["scene"].pop("shipment")
    view["scene"]["heard_speech"] = []
    api.peer.return_value = view
    pick = Mock(return_value=("PASS", ""))
    monkeypatch.setattr(company, "choose", pick)
    state = dict(
        seats={"Nera": dict(key="test", act_next=True)},
        oil=dict(paid=True),
        models={"Nera": "hosted"},
        turn=1,
        errors={},
    )
    result = company.company_turn(state, "Nera", api, Mock(), Event(), Mock(), Interactions())
    assert pick.call_args.args[2]["discussion"] == "supper"
    assert pick.call_args.args[3] == ["say", "PASS"]
    assert result.reflected and not company.speech_total(state["oil"])
    api.peer.assert_called_once()


def test_trade_distance_is_not_speech_range_or_authority_to_do_work():
    old, fresh = player_view(), player_view(2)
    old["scene"]["shipment"]["companions_in_reach"] = ["Lark"]
    fresh["scene"]["shipment"]["companions_in_reach"] = []
    fresh["scene"]["surroundings"][1]["position"]["x"] = 6
    work = "Shipment · Brace the cart"
    old["actions"].append(work)
    fresh["actions"].append(work)
    assert company.reaffirm(old, fresh, "say") == "say"
    assert company.reaffirm(old, fresh, work) is None
    fresh["scene"]["shipment"]["cart_repaired"] = True
    assert company.reaffirm(old, fresh, "say") is None
    fresh["scene"]["shipment"].pop("cart_repaired")
    fresh["scene"]["surroundings"][1]["position"]["x"] = 10
    assert company.reaffirm(old, fresh, "say") is None


def test_distant_footsteps_do_not_change_audible_group_until_someone_joins():
    old, fresh = player_view(), player_view(2)
    for view, x in [(old, 13), (fresh, 11)]:
        view["scene"]["surroundings"].append(
            dict(reference="distant", name="Cinder", position=dict(x=x, y=2, area="road"))
        )
    assert company.reaffirm(old, fresh, "say") == "say"
    fresh["scene"]["surroundings"][-1]["position"]["x"] = 9
    assert company.reaffirm(old, fresh, "say") is None


def test_closing_words_never_offer_a_trip_after_the_final_turn(monkeypatch):
    view, api = player_view(), Mock()
    view["scene"].pop("shipment")
    view["scene"]["heard_speech"] = []
    view["scene"]["destinations"] = [
        dict(
            key="inn",
            name="Last Lantern Hearth",
            x=4,
            y=2,
            steps=view["actions"],
            here=False,
            continuing=False,
        )
    ]
    api.peer.side_effect = [
        view,
        dict(accepted=True, turn=view["turn"], action=view["speech_actions"][0]),
    ]
    monkeypatch.setattr(company, "check_host", Mock())
    pick = Mock(return_value=("say", "Thank you, Lark."))
    monkeypatch.setattr(company, "choose", pick)
    state = dict(
        seats={"Nera": dict(key="test")},
        oil=dict(paid=True),
        models={"Nera": "hosted"},
        turn=1,
        errors={},
    )
    result = company.company_turn(state, "Nera", api, Mock(), Event(), Mock(), Interactions())
    ctx = pick.call_args.args[2]
    assert ctx["discussion"] == "supper" and not ctx.get("possible_next_actions")
    assert result.reflected and state["oil"]["speech_committed"] == 1
    assert "follow_up" not in state["seats"]["Nera"]
