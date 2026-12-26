"""Speech and an independently chosen move must survive only the right changes."""

import json
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from threading import Event
from unittest.mock import Mock

import pytest

from kernel.lantern import company
from kernel.lantern.director import propose
from tests.unit.kernel.test_lantern_memory import SOUTH, road, seat, think
from tests.unit.kernel.test_lantern_navigation import client_reply
from tests.unit.kernel.test_lantern_walk_and_talk import moving_choice

pytestmark = pytest.mark.unit
ASK = "Lark, where did you learn that song?"
WORDS = "Torren, my mother sang it at dawn."


def asked(y):
    v = road(y)
    v["scene"]["heard_speech"] = [dict(speaker="Torren", text=ASK)]
    v["speech_revision"] = "heard once"
    return v


def answer(action="GO Quay", speaking=True, text=WORDS):
    def choose(state, name, ctx, opts, default, models):
        assert {"GO quay", "MOVE south", "say", "PASS"} <= set(opts)
        assert ctx["question_for_you"] == ASK
        client = client_reply(
            action=action, text=text, speak_during_step=speaking, personal_to="Torren"
        )
        result = propose(client, name, ctx, opts, 34)
        payload = json.loads(client._chat.call_args.args[0])
        properties = payload["response_format"]["json_schema"]["schema"]["properties"]
        assert properties["personal_to"]["enum"] == ["", "Torren"]
        assert "speak_during_step" in properties
        return result

    return choose


@pytest.mark.parametrize("move", ["GO Quay", "MOVE south"])
def test_walk_and_answer_only_after_independent_receipts(monkeypatch, move):
    player = seat()
    with ThreadPoolExecutor(1) as pool:
        gate = company.WalkingTable(pool)
        pick = Mock(side_effect=answer(move))
        counts, ops = think(monkeypatch, player, asked(-1), pick, gate=gate)
        assert len(ops) == 1 and ops[0]["action"] == SOUTH and "text" not in ops[0]
        assert counts["exchange_step_queued"] == 1
        assert player["pending_replies"] == [dict(speaker="Torren", text=ASK)]
        assert "answered" not in player and WORDS not in str(player)
        counts, ops = think(monkeypatch, player, asked(0), pick, gate=gate)
        assert counts["walking_reply_committed"] == counts["speech_committed"] == 1
        assert len(ops) == 1 and ops[0]["turn"] == "at 0" and ops[0]["text"] == WORDS
        assert not player["pending_replies"]
        assert player["answered"] == [dict(speaker="Torren", asked=ASK, you_said=WORDS)]
        assert not gate.remarks
        pick.assert_called_once()


@pytest.mark.parametrize("action", ["say", "PASS", "GO Quay"])
def test_step_is_optional_and_a_silent_step_cannot_answer(monkeypatch, action):
    with ThreadPoolExecutor(1) as pool:
        gate = company.WalkingTable(pool)
        player = seat()
        _, ops = think(monkeypatch, player, asked(-1), answer(action, False), gate=gate)
        assert bool(player["pending_replies"]) == (action == "GO Quay")
        assert bool(ops) == (action != "PASS")
        assert bool(player.get("answered")) == (action == "say")
        assert not gate.remarks


@pytest.mark.parametrize("change", ["warning", "question", "danger", "too_far", "refusal"])
def test_interrupted_answer_does_not_consume_a_question(monkeypatch, change):
    player = seat()
    with ThreadPoolExecutor(1) as pool:
        gate = company.WalkingTable(pool)
        think(monkeypatch, player, asked(-1), answer(), gate=gate)
        v = asked(0)
        reject = None
        if change == "warning":
            v["speech_revision"] = "heard another"
        elif change == "question":
            player["pending_replies"].insert(0, dict(speaker="Torren", text="Lark, stop?"))
        elif change == "danger":
            v["scene"]["travel_interrupted"] = True
        elif change == "too_far":
            v["scene"]["surroundings"][1]["position"]["x"] = 9
        else:
            reject = dict(v, turn="later", speech_revision="new warning")
        counts, _ = think(
            monkeypatch, player, v, Mock(side_effect=ValueError), gate=gate, reject=reject
        )
        assert not gate.remarks and not player.get("answered")
        assert any(q["text"] == ASK for q in player["pending_replies"])
        assert counts["speech_stale"] == 1
        assert not counts.get("speech_committed") and WORDS not in str(player)


def changed_guard():
    before = asked(-1)
    before["scene"]["escort"].update(stage="outbound", traveller_here=dict(x=5, y=0))
    after = deepcopy(before)
    after["turn"] = "new"
    after["scene"]["surroundings"][1]["position"]["x"] = 8
    return before, after


def test_personal_exchange_ignores_only_guard_geometry():
    before, after = changed_guard()
    original = deepcopy((before, after))
    assert company.review_choice(before, after, "say", WORDS) == (None, "coverage")
    after["scene"]["surroundings"][1]["position"].update(x=7, y=-1)
    assert company.review_choice(before, after, "say", WORDS, personal_to="Torren") == (
        "say",
        "personal",
    )
    after["scene"]["surroundings"][1]["position"]["x"] = 6
    after["scene"]["escort"]["traveller_here"]["x"] = 3
    assert company.review_choice(before, after, "say", WORDS) == (None, "escort")
    assert company.review_choice(before, after, "say", WORDS, personal_to="Torren") == (
        "say",
        "personal",
    )
    assert before == original[0]


@pytest.mark.parametrize(
    "change",
    [
        "warning",
        "lost_range",
        "unknown",
        "injury",
        "stranger",
        "threat",
        "job",
        "out_of_sight",
        "wrong_name",
        "handoff",
        "promise",
        "location",
        "new_level",
        "another_speaker",
        "speech_menu",
    ],
)
def test_personal_flag_cannot_override_other_dependencies(change):
    old, new = changed_guard()
    new["scene"]["surroundings"][1]["position"]["x"] = 6
    scene = new["scene"]
    scene["escort"]["traveller_here"]["x"] = 3
    words = WORDS
    match change:
        case "warning":
            new["speech_revision"] = "new"
        case "lost_range":
            scene["surroundings"][1]["position"]["x"] = 9
        case "unknown":
            scene["surroundings"][1]["reference"] = "changed"
        case "injury":
            scene["surroundings"][1]["status"] = "DEFEATED"
        case "stranger":
            scene["surroundings"].append(
                dict(scene["surroundings"][1], reference="new", name="Nera")
            )
        case "threat":
            scene["travel_interrupted"] = True
        case "job":
            scene["escort"]["stage"] = "safe"
        case "out_of_sight":
            del scene["escort"]["traveller_here"]
        case "wrong_name":
            words = "Nera, my mother sang it."
        case "handoff":
            words = "Torren, take my place on guard."
        case "promise":
            words = "Torren, I'll bring tea."
        case "location":
            words = "Torren, I reached the Quay."
        case "new_level":
            scene["escort"]["traveller_here"]["z"] = 2
        case "another_speaker":
            scene["identity"]["name"] = "Nera"
        case "speech_menu":
            new["speech_actions"] = []
    assert company.review_choice(old, new, "say", words, personal_to="Torren")[0] is None


def test_failed_step_returns_intent_without_reusing_words_or_finishing_exchange(monkeypatch):
    player = seat()
    with ThreadPoolExecutor(1) as pool:
        gate = company.WalkingTable(pool)
        view = asked(-1)
        changed = dict(view, turn="warning", speech_revision="new")
        counts, ops = think(monkeypatch, player, view, answer(), gate=gate, reject=changed)
        assert counts["step_line_selected"] == counts["step_listener_retained"] == 1
        assert company.unconfirmed_step_reason(counts) == "conversation"
        assert not counts.get("speech_chosen") and not gate.remarks
        assert len(ops) == 1 and "text" not in ops[0]
        assert "answered" not in player and player["revisit_exchange"] == "Torren"
        assert WORDS not in str(player)
        pick = Mock(return_value=("PASS", ""))
        counts, ops = think(monkeypatch, player, changed, pick, gate=gate)
        ctx = pick.call_args.args[2]
        assert ctx["wanted_to_address"] == "Torren" and WORDS not in str(ctx)
        assert not ops and not player["pending_replies"]
        assert company.unconfirmed_step_reason(counts) is None


@pytest.mark.parametrize("reason", ["projection_waits", "route_checks", "rally_checks", "retries"])
def test_classify_only_combined_proposals_without_a_confirmed_step(reason):
    counts = {reason: 1}
    assert company.unconfirmed_step_reason(counts) is None
    counts["step_line_selected"] = 1
    assert company.unconfirmed_step_reason(counts) == reason
    counts["step_speech_queued"] = 1
    assert company.unconfirmed_step_reason(counts) is None


def test_unnamed_reply_still_needs_the_asker_at_final_dispatch(monkeypatch):
    player = seat()
    with ThreadPoolExecutor(1) as pool:
        gate = company.WalkingTable(pool)
        think(monkeypatch, player, asked(-1), answer(text="My mother taught it to me."), gate=gate)
        view = asked(0)
        fresh = deepcopy(view)
        fresh["turn"] = "later"
        fresh["scene"]["surroundings"][1]["position"]["x"] = 9
        counts, ops = think(
            monkeypatch, player, view, Mock(side_effect=AssertionError), gate=gate, reject=fresh
        )
        assert len(ops) == 1 and counts["stale_range"] == 1
        assert player["pending_replies"] and "answered" not in player


@pytest.mark.parametrize("stage,delay", [("outbound", 0.1), ("standoff", 1.0)])
def test_road_pacing_does_not_accelerate_combat(monkeypatch, stage, delay):
    v = road(-1)
    v["scene"]["escort"]["stage"] = stage
    player = {"key": "seat", "escort_stage": stage, "exchanges": [stage]}
    s = dict(
        phase="Escort",
        models={"Lark": "hosted"},
        seats={"Lark": player},
        oil={"paid": False},
        turn=1,
        errors={},
    )
    api = Mock()
    api.peer.side_effect = [v, dict(accepted=True, turn=v["turn"], action=SOUTH)]
    monkeypatch.setattr(company, "choose", Mock(return_value=("MOVE south", "")))
    monkeypatch.setattr(company, "check_host", Mock())
    with ThreadPoolExecutor(1) as pool:
        result = company.company_turn(
            s, "Lark", api, Mock(), company.threading.Event(), Mock(), company.WalkingTable(pool)
        )
    assert api.peer.call_count == 2 and result.delay == delay


def travelling(y, guest_y):
    v = road(y)
    v["scene"]["escort"].update(stage="outbound", traveller_here={"x": 5, "y": guest_y})
    v["scene"]["surroundings"][1]["position"].update(x=5, y=y)
    return v


@pytest.mark.parametrize("distance", [2, 3, 4])
def test_authorized_route_can_close_the_visible_gap(monkeypatch, distance):
    view = travelling(0, distance)
    player = dict(
        key="opaque",
        escort_stage="outbound",
        exchanges=["outbound"],
        travelling=True,
        trip_revision=None,
        act_next=True,
    )
    company.accepted_trip(player, view, "GO quay")
    counts, ops = think(monkeypatch, player, view, Mock(side_effect=AssertionError))
    assert counts["continued"] == 1 and ops[0]["action"] == SOUTH


@pytest.mark.parametrize("change", ["away", "absent", "heard", "danger", "different_goal"])
def test_closing_a_gap_never_authorizes_a_changed_plan(monkeypatch, change):
    view = travelling(0, 3)
    player = dict(
        key="opaque",
        escort_stage="outbound",
        exchanges=["outbound"],
        travelling=True,
        trip_revision=None,
        act_next=True,
    )
    company.accepted_trip(player, view, "GO quay")
    if change == "away":
        view["scene"]["escort"]["traveller_here"]["y"] = -2
    elif change == "absent":
        del view["scene"]["escort"]["traveller_here"]
    elif change == "heard":
        view["speech_revision"] = "warning"
    elif change == "danger":
        view["scene"]["travel_interrupted"] = True
    else:
        view["scene"]["destinations"][0]["name"] = "Pier"
    pick = Mock(return_value=("WAIT", ""))
    counts, ops = think(monkeypatch, player, view, pick)
    assert pick.called and not ops and not counts.get("continued")


def test_distant_milestone_keeps_ordinary_movement_and_voice_choice(monkeypatch):
    v = travelling(-1, 2)
    v["scene"]["surroundings"][1]["position"]["x"] = 10
    player = dict(key="opaque", escort_stage="outbound")
    with ThreadPoolExecutor(1) as pool:
        gate = company.WalkingTable(pool)
        pick = Mock(return_value=("WAIT", ""))
        counts, ops = think(monkeypatch, player, v, pick, gate=gate)
        ctx, opts = pick.call_args.args[2:4]
        assert not ops and counts["distant_exchange_open"] == 1
        assert {"say", "WAIT", "GO quay", "MOVE south"} <= set(opts)
        assert "discussion" not in ctx and "group_call" in ctx
        assert "outbound" not in player.get("exchanges", [])
        v["scene"]["surroundings"][1]["position"]["x"] = 6
        pick.return_value = ("PASS", "")
        think(monkeypatch, player, v, pick, gate=gate)
        assert pick.call_args.args[2]["discussion"] == "outbound"
        assert "outbound" in player["exchanges"]


@pytest.mark.parametrize("next_choice", ["say", "WAIT", "MOVE south"])
@pytest.mark.parametrize("still_busy", [True, False])
def test_busy_listener_composes_only_on_the_fresh_view(monkeypatch, next_choice, still_busy):
    player = seat()
    with ThreadPoolExecutor(1) as pool:
        gate = company.WalkingTable(pool)
        with gate.discussion({"Lark", "Torren"}, Event()):
            counts, acts = think(monkeypatch, player, road(), moving_choice(words=""), gate=gate)
        assert counts["listen_after_step"] == 1 and not gate.remarks
        assert len(acts) == 1 and acts[0]["action"] == SOUTH and "text" not in acts[0]
        assert not counts.get("speech_chosen")
        assert "Lark" in gate.listening
        assert "Lark" not in company.WalkingTable(pool).listening
        pick = Mock(return_value=(next_choice, WORDS if next_choice == "say" else ""))
        with gate.discussion({"Torren"} if still_busy else set(), Event()):
            counts, acts = think(monkeypatch, player, road(0), pick, gate=gate)
        ctx, opts = pick.call_args.args[2:4]
        assert bool(counts.get("listening_overlap")) == still_busy
        assert "step_only_voice" not in ctx
        assert ctx["position"]["y"] == 0 and ctx["after_listening"]
        assert {"say", "WAIT", "MOVE south"} <= set(opts)
        assert not gate.listening and not gate.remarks
        assert counts["after_listening_offered"] == 1
        assert bool(counts.get("after_listening_committed")) == (next_choice == "say")
        assert not counts.get("walking_spoken")
        if next_choice == "say":
            assert acts[0]["turn"] == "at 0" and acts[0]["text"] == WORDS
        elif next_choice == "WAIT":
            assert not acts
        else:
            assert len(acts) == 1 and acts[0]["action"] == SOUTH and "text" not in acts[0]


@pytest.mark.parametrize("invalid", ["quiet", "refused", "open", "malformed"])
def test_listening_requires_an_explicit_busy_choice_and_a_receipt(monkeypatch, invalid):
    with ThreadPoolExecutor(1) as pool:
        gate = company.WalkingTable(pool)
        initial = road()
        reject = (
            dict(initial, turn="warning", speech_revision="new") if invalid == "refused" else None
        )
        pick = moving_choice(words="\n" if invalid == "malformed" else "", flag=invalid != "quiet")
        with gate.discussion(set() if invalid == "open" else {"Lark", "Torren"}, Event()):
            counts, _ = think(monkeypatch, seat(), initial, pick, gate=gate, reject=reject)
        assert bool(counts.get("listen_requested")) == (invalid == "refused")
        assert not gate.listening and not gate.remarks and not counts.get("listen_after_step")
        assert not counts.get("speech_chosen")


@pytest.mark.parametrize("change", ["before_choice", "before_dispatch"])
def test_listening_never_overrides_new_speech(monkeypatch, change):
    player = seat()
    with ThreadPoolExecutor(1) as pool:
        gate = company.WalkingTable(pool)
        with gate.discussion({"Torren"}, Event()):
            think(monkeypatch, player, road(), moving_choice(words=""), gate=gate)
            pick = Mock(return_value=("say", WORDS))
            fresh = road(0)
            updated = dict(fresh, turn="warning", speech_revision="new")
            if change == "before_choice":
                monkeypatch.setattr(gate, "speech_since", lambda *_: True)
            counts, acts = think(monkeypatch, player, fresh, pick, gate=gate, reject=updated)
            if change == "before_choice":
                assert counts["speech_refreshes"] == 1
                assert not acts and not pick.called and "Lark" in gate.listening
            else:
                assert counts["stale_conversation"] == counts["after_listening_chosen"] == 1
                assert len(acts) == 1 and not gate.listening
            assert not counts.get("after_listening_committed") and not counts.get(
                "speech_committed"
            )


@pytest.mark.parametrize(
    "change",
    [
        "hidden",
        "farther",
        "now_visible",
        "entered",
        "left",
        "louder",
        "named",
        "other_level",
        "unknown",
        "injured",
        "alone",
        "warning",
    ],
)
def test_local_exchange_ignores_only_sight_changes_beyond_voice_range(change):
    old = road(0)
    rows = old["scene"]["surroundings"]
    distant = dict(reference="far", name="Serev", position=dict(rows[1]["position"], x=-5))
    rows.append(distant)
    later = deepcopy(old)
    later["turn"] = "later"
    later["scene"]["surroundings"].pop()
    voice = "normal"
    line = WORDS
    match change:
        case "farther":
            distant.pop("name")
            later["scene"]["surroundings"].append(
                dict(distant, position=dict(distant["position"], x=-6))
            )
        case "now_visible":
            old, later = later, old
        case "entered":
            later["scene"]["surroundings"].append(
                dict(distant, position=dict(distant["position"], x=-3))
            )
        case "left":
            distant["position"]["x"] = -3
        case "louder":
            voice = "loud"
        case "named":
            line = "Torren, did you see Serev?"
        case "other_level":
            distant["position"]["z"] = 2
        case "unknown":
            distant["position"].pop("x")
        case "injured":
            distant["status"] = "DEFEATED"
        case "alone":
            for v in (old, later):
                v["scene"]["surroundings"][1]["position"]["x"] = 11
        case "warning":
            later["speech_revision"] = "new"
    choice, reason = company.review_choice(old, later, "say", line, voice)
    if change in ("hidden", "now_visible", "farther"):
        assert (choice, reason) == ("say", "rebound")
    else:
        assert choice is None and reason == ("conversation" if change == "warning" else "audience")


def test_local_speech_rebind_uses_fresh_authorization_once(monkeypatch):
    old = road(0)
    current = deepcopy(old)
    current["turn"] = "after"
    old["scene"]["surroundings"].append(
        dict(
            reference="far",
            name="Serev",
            position=dict(old["scene"]["surroundings"][1]["position"], x=-5),
        )
    )
    api = Mock()

    def peer(key, op):
        if op["turn"] == old["turn"]:
            raise company.ChangedView(current)
        return dict(accepted=True, turn=op["turn"], action=op["action"])

    api.peer.side_effect = peer
    monkeypatch.setattr(company, "check_host", Mock())
    counts = {}
    state = dict(phase="Escort", turn=1, seats={"Lark": seat()}, oil=counts)
    with company.selected_action(counts, "say", Event()):
        assert company.dispatch(state, api, "Lark", old, "say", WORDS, True, Event())
    acts = [c.args[1] for c in api.peer.call_args_list]
    assert [a["turn"] for a in acts] == ["at 0", "after"]
    assert (
        counts["speech_committed"]
        == counts["speech_chosen"]
        == counts["distant_speech_rebound"]
        == 1
    )
    assert not counts.get("speech_stale")
