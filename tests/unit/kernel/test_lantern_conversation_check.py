"""Speech remains the player's choice. Only a current, authorized line can be heard."""

import json
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from threading import Event
from unittest.mock import Mock

import pytest

from kernel.lantern import company
from kernel.lantern.conversation_check import ConversationPace, addresses_self
from kernel.lantern.director import propose
from tests.unit.kernel.test_lantern_memory import SOUTH, marching, road, seat, think
from tests.unit.kernel.test_lantern_navigation import client_reply
from tests.unit.kernel.test_lantern_road_dialogue import ASK, WORDS, asked

pytestmark = pytest.mark.unit

BAD = "Keep an eye on the path, Lark — I’ll watch for anything out of place."


@pytest.mark.parametrize("name", ["Torren", "Serev", "Cinder", "Lark", "Vesper", "Nera"])
def test_speaker_cannot_call_themselves(name):
    assert addresses_self(name, BAD.replace("Lark", name))
    assert addresses_self(name, f" {name.upper()}, over here!")
    assert addresses_self(name, f"Ready, {name}?")
    assert addresses_self(name, f"Hey {name}!")
    assert not addresses_self(name, f"Call me {name}, if you like.")
    assert not addresses_self(name, f'He said, "{name}, wait!"')
    assert not addresses_self(name, f"{name} watches the road.")
    assert not addresses_self(name, "Torren, ready?" if name != "Torren" else "Nera, ready?")


def test_bad_reply_never_consumes_question_and_actor_can_change_words(monkeypatch):
    player = seat()
    with ThreadPoolExecutor(1) as pool:
        gate = company.WalkingTable(pool)
        stats, ops = think(monkeypatch, player, asked(-1), lambda *_: ("say", BAD), gate=gate)
        assert not ops and not player.get("answered")
        assert stats["self_address_blocked"] == stats["speech_invalid"] == 1
        assert company.speech_total(stats) == stats["speech_chosen"] == 1
        assert not gate.attention["Lark"].pending
        assert BAD not in str(player)

        def reply(_s, _n, ctx, *_):
            assert ctx["check_listener"] and ctx["question_for_you"] == ASK
            assert BAD not in str(ctx)
            return "say", WORDS

        stats, ops = think(monkeypatch, player, asked(-1), reply, gate=gate)
        assert [op["text"] for op in ops] == [WORDS]
        assert not gate.attention["Lark"].check_listener
        assert stats["speech_committed"] == 1


def test_wrong_name_does_not_cancel_a_chosen_step(monkeypatch):
    def move(s, n, ctx, *_):
        ctx.update(step_line=BAD, also_if_blocked=True, personal_to="Torren")
        return "MOVE south", ""

    with ThreadPoolExecutor(1) as pool:
        gate = company.WalkingTable(pool)
        counts, ops = think(monkeypatch, seat(), road(-1), move, gate=gate)
        assert counts["self_address_blocked"] == counts["speech_invalid"] == 1
        assert company.unconfirmed_step_reason(counts) == "self_address_blocked"
        assert not gate.remarks and ops[0]["action"] == SOUTH
        assert "text" not in ops[0] and len(ops) == 1


def test_model_has_a_real_choice_about_changing_listeners():
    for choice in [True, False, None, "true"]:
        client = client_reply(
            action="MOVE south", speak_during_step=True, text=WORDS, company_ok=choice
        )
        ctx = dict(
            dual_action=True, moving_companions=["Torren"], likely_clear_at={"Torren": "normal"}
        )
        assert propose(client, "Lark", ctx, ["MOVE south", "say"], 13) == ("MOVE south", "")
        schema = json.loads(client._chat.call_args.args[0])["response_format"]["json_schema"][
            "schema"
        ]
        assert schema["properties"]["company_ok"]["type"] == "boolean"
        assert ctx.get("company_ok", False) == (choice is True)


def shifted():
    before, after = road(-1), road(0)
    for v, y in ((before, 8), (after, 8)):
        v["scene"]["surroundings"].append(
            dict(name="Cinder", reference="observer", position=dict(area="road", x=5, y=y))
        )
        v["speech_references"] = {"observer": "one"}
    return before, after


def test_open_company_opt_in_requires_confirmed_step_and_real_hearing_check(monkeypatch):
    def pick(s, n, ctx, *_):
        ctx.update(step_line=WORDS, company_ok=True)
        return "MOVE south", ""

    old, new = shifted()
    assert company.speech_change(old, new, after_step=True, words=WORDS) == "audience"
    with ThreadPoolExecutor(1) as pool:
        player = seat()
        gate = company.WalkingTable(pool)
        stats, ops = think(monkeypatch, player, old, pick, gate=gate)
        assert len(ops) == 1 and "text" not in ops[0]
        assert stats["step_speech_queued"] == 1
        stats, ops = think(monkeypatch, player, new, Mock(side_effect=AssertionError), gate=gate)
        assert stats["audience_company_checked"] == stats["step_speech_committed"] == 1
        assert len(ops) == 1 and ops[0]["text"] == WORDS and ops[0]["turn"] == new["turn"]


@pytest.mark.parametrize(
    "change",
    [
        "ref",
        "question",
        "personal",
        "absent",
        "unknown",
        "injury",
        "named",
        "no_consent",
        "no_listener",
        "danger",
        "warning",
        "escort",
    ],
)
def test_shift_in_known_companions_is_narrow(change):
    old, new = shifted()
    extra = new["scene"]["surroundings"][-1]
    proposal = dict(company_ok=True)
    words = WORDS
    match change:
        case "ref":
            new["speech_references"]["observer"] = "replacement"
        case "question":
            proposal.update(asked_by="Torren", question_for_you=ASK)
        case "personal":
            proposal.update(personal_to="Torren")
        case "absent":
            old["scene"]["surroundings"].pop()
        case "unknown":
            extra["name"] = "Unknown"
        case "injury":
            extra["status"] = "DEFEATED"
        case "named":
            words = "Cinder, are you there?"
        case "no_consent":
            proposal.clear()
        case "no_listener":
            for v in [old, new]:
                v["scene"]["surroundings"][1]["position"]["x"] = 15
        case "danger":
            new["scene"]["travel_interrupted"] = True
        case "warning":
            new["scene"]["heard_speech"].append(dict(speaker="Nera", text="Stop!"))
        case "escort":
            new["scene"]["escort"]["scouted"] = True
    with ThreadPoolExecutor(1) as pool:
        gate = company.WalkingTable(pool)
        assert gate.remember_step("Lark", old, "MOVE south", words, context=proposal)
        assert gate.remarks["Lark"].changed(new) is not None


def test_dispatch_keeps_the_same_remark_through_a_known_boundary_crossing():
    before, latest = shifted()
    same = deepcopy(latest)
    same["scene"]["surroundings"][-1]["position"]["y"] = 9
    same["turn"] = "first read"
    with ThreadPoolExecutor(1) as pool:
        gate = company.WalkingTable(pool)
        assert gate.remember_step(
            "Lark", before, "MOVE south", WORDS, context=dict(company_ok=True)
        )
        remark = gate.remarks["Lark"]
        assert remark.changed(same) is None
        assert company.review_choice(same, latest, "say", WORDS, remark=remark)[0] == "say"
        assert (
            company.review_choice(same, latest, "say", "Different words", remark=remark)[0] is None
        )
        changed = dict(latest, control_ref="another")
        assert remark.changed(changed) == "control"
        latest["scene"]["surroundings"][-1]["name"] = "Stranger"
        assert company.review_choice(same, latest, "say", WORDS, remark=remark)[0] is None


@pytest.mark.parametrize(
    "change", ["social", "group", "handoff", "listener", "no_consent", "danger", "report"]
)
def test_walking_social_line_preserves_explicit_formation_consent(change):
    old, now = marching(-1), marching(0)
    for v, y in ((old, 1), (now, 3)):
        v["scene"]["escort"]["own"] = ["join"]
        ref = v["scene"]["surroundings"][1]["reference"]
        v["speech_references"] = {ref: "listener", "other": "guard"}
        v["scene"]["surroundings"].append(
            dict(name="Cinder", reference="other", position=dict(area="road", x=5, y=y))
        )
    if change == "listener":
        now["speech_references"][ref] = "replacement"
    if change == "danger":
        now["scene"]["travel_interrupted"] = True
    words = WORDS if change != "handoff" else "Torren, take over my post."
    if change == "group":
        words = "Who knows that tune?"
    if change == "report":
        words = "Is the rear guard in position?"
    with ThreadPoolExecutor(1) as pool:
        gate = company.WalkingTable(pool)
        proposal = dict(company_ok=change != "no_consent")
        assert gate.remember_step("Lark", old, "MOVE south", words, context=proposal)
        reason = gate.remarks["Lark"].changed(now)
        assert (reason is None) == (change in ("social", "group"))


@pytest.mark.parametrize("change", ["public", "named", "replaced", "reply", "no_consent", "job"])
def test_movement_news_keeps_job_checks_but_bystanders_can_trade_places(change):
    old = road(0)
    old["speech_references"] = {"first": "1", "second": "2"}
    for ref, name, y in [("first", "Cinder", 6), ("second", "Vesper", 10)]:
        old["scene"]["surroundings"].append(
            dict(reference=ref, name=name, position=dict(x=5, y=y, area="road"))
        )
    new = deepcopy(old)
    new.update(turn="second")
    new["scene"]["surroundings"][-2]["position"]["y"] = 10
    new["scene"]["surroundings"][-1]["position"]["y"] = 6
    if change == "replaced":
        new["speech_references"]["second"] = "3"
    if change == "job":
        new["scene"]["escort"]["scouted"] = "New danger"
    audit = {}
    company.record_audience_change(audit, old, new, "normal")
    assert audit == {
        "walking_audience_mixed": 1,
        "walking_boundary_identity" if change == "replaced" else "walking_boundary_known": 1,
    }
    words = "I plan to go to the quay."
    if change == "named":
        words = "Cinder, " + words
    chosen, _ = company.review_choice(
        old,
        new,
        "say",
        words,
        company_ok=change != "no_consent",
        reply_to="Torren" if change == "reply" else None,
    )
    assert (chosen == "say") == (change == "public")


@pytest.mark.parametrize(
    "change",
    [
        "public",
        "no_opt_in",
        "company_only",
        "near",
        "named",
        "warning",
        "private",
        "no_listener",
        "injured",
        "missing_position",
        "moved_away",
    ],
)
def test_distant_silhouette_never_becomes_an_identified_listener(change):
    old, new = road(-1), road(0)
    old["scene"]["surroundings"].append(
        dict(reference="shape", position=dict(area="road", x=5, y=6))
    )
    extra = dict(reference="figure", name="Wayfarer", position=dict(area="road", x=5, y=6))
    new["scene"]["surroundings"].append(extra)
    old["speech_references"] = {old["scene"]["surroundings"][1]["reference"]: "trusted"}
    new["speech_references"] = {**old["speech_references"], "figure": "other"}
    words = "Torren, how did you learn that tune?"
    ctx = dict(company_ok=change != "no_opt_in", open_air=change != "company_only")
    if change == "near":
        extra["position"]["y"] = 3
    if change == "named":
        words = "Wayfarer, do you know the tune?"
    if change == "warning":
        new["scene"]["heard_speech"].append(dict(speaker="Torren", text="Stop!"))
    if change == "private":
        ctx.update(personal_to="Torren")
    if change == "no_listener":
        for v in [old, new]:
            v["scene"]["surroundings"][1]["position"]["x"] = 14
    if change == "injured":
        extra["status"] = "DEFEATED"
    if change == "missing_position":
        extra.pop("position")
    if change == "moved_away":
        new["scene"]["surroundings"][1]["position"]["x"] = 11
    with ThreadPoolExecutor(1) as pool:
        gate = company.WalkingTable(pool)
        assert gate.remember_step("Lark", old, "MOVE south", words, context=ctx)
        stats = {}
        remark = gate.remarks["Lark"]
        reason = remark.changed(new, stats)
        assert (reason is None) == (change == "public")
        if change == "public":
            assert stats["distant_audience_checked"] == 1
            assert company.review_choice(old, new, "say", words, remark=remark)[0] == "say"
            extra["position"]["y"] = 2
            assert company.review_choice(old, new, "say", words, remark=remark)[0] is None


def test_only_explicit_permission_accepts_distant_public_listeners():
    for value in [False, True, None, "true"]:
        client = client_reply(action="say", text=WORDS, company_ok=True, open_air=value)
        ctx = dict(likely_clear_at={"Torren": "normal"}, job={"traveller": "Elara"})
        assert propose(client, "Lark", ctx, ["say"], 2) == ("say", WORDS)
        assert bool(ctx.get("open_air")) == (value is True)


def test_a_breath_is_local_and_spent_during_deliberation(monkeypatch):
    clock = [20.0]
    monkeypatch.setattr("kernel.lantern.conversation_check.time.monotonic", lambda: clock[0])
    pace = ConversationPace()
    pace.delivered("Torren", ASK)
    assert pace.remaining("Lark", road(0), WORDS, {}) == 0
    assert pace.remaining("Lark", asked(0), "Nera, how are you?", {}) == 0
    assert pace.remaining("Lark", asked(0), "Torren, duck!", {}) == 0
    assert pace.remaining("Lark", asked(0), WORDS, {"danger": True}) == 0
    assert 1.2 < pace.remaining("Lark", asked(0), WORDS, {}) <= 2.5
    clock[0] += 3
    assert pace.remaining("Lark", asked(0), WORDS, {}) == 0


def test_ordinary_offer_does_not_require_a_movement_option():
    client = client_reply(action="say", text=WORDS, company_ok=True)
    ctx = dict(job={"traveller": "Elara"}, likely_clear_at={"Torren": "normal"})
    assert propose(client, "Lark", ctx, ["say", "WAIT"], 7) == ("say", WORDS)
    assert ctx["company_ok"] is True
    required = json.loads(client._chat.call_args.args[0])["response_format"]["json_schema"][
        "schema"
    ]["required"]
    assert "company_ok" in required and "speak_during_step" not in required


@pytest.mark.parametrize("change", ["guard", "warning", "personal_handoff", "control", "missing"])
def test_original_public_intent_rechecked_at_receipt(monkeypatch, change):
    old = marching(0)
    scene = old["scene"]
    scene["escort"]["own"] = ["join"]
    scene["surroundings"].append(
        dict(name="Vesper", reference="other", position=dict(area="road", x=5, y=1))
    )
    old["speech_references"] = {
        row["reference"]: row["name"] for row in scene["surroundings"] if row.get("name")
    }
    interim = deepcopy(old)
    interim.update(turn="preflight")
    interim["scene"]["surroundings"][-1]["position"]["y"] = 3
    latest = deepcopy(interim)
    latest.update(turn="retry")
    if change == "control":
        latest["control_ref"] = "replacement"
    if change == "warning":
        latest.update(speech_revision="new")
        latest["scene"]["heard_speech"] = [dict(speaker="Vesper", text="Look out!")]
    text = WORDS if change != "personal_handoff" else "Torren, take over my post."
    state = dict(phase="Escort", oil={}, _company_ok=change != "missing")
    if change == "personal_handoff":
        state["_personal_to"] = "Torren"
    see = Mock(return_value=interim)
    monkeypatch.setattr(company, "observe", see)
    commit = Mock(side_effect=[company.ChangedView(latest), True])
    monkeypatch.setattr(company, "execute", commit)
    gate = company.Interactions()
    with gate.reserve({"actor:Torren"}, 0):
        pass
    ok = company.submit_choice(state, Mock(), "Lark", old, "say", text, Event(), gate, 0, None)
    assert ok == (change == "guard")
    see.assert_called_once()
    if ok:
        assert [c.args[3]["turn"] for c in commit.call_args_list] == ["preflight", "retry"]
        assert state["oil"]["kept_company_coverage"] == 1
    else:
        assert commit.call_count == int(change in {"warning", "control"})
        assert state["oil"]["speech_stale"] == 1


@pytest.mark.parametrize("cancel", [True, False])
def test_pause_holds_no_floor_and_never_sends_stale_reply(monkeypatch, cancel):
    v = asked(-1)
    changed = deepcopy(v)
    changed.update(turn="different", speech_revision="danger")
    changed["scene"]["heard_speech"].append(dict(speaker="Nera", text="Wait!"))
    state = dict(
        phase="Escort",
        models={"Lark": "hosted"},
        errors={},
        turn=1,
        oil={"paid": False},
        seats={"Lark": seat()},
    )
    api = Mock()
    stop = Event()
    with ThreadPoolExecutor(1) as pool:
        gate = company.WalkingTable(pool)
        gate.pace.delivered("Torren", ASK)

        def breathe(seconds):
            assert 0 < seconds <= 2.5
            assert not gate.talking and not gate.waiting
            with gate.reserve({"actor:Torren"}, gate.snapshot()):
                if cancel:
                    stop.set()
            return cancel

        monkeypatch.setattr(stop, "wait", breathe)
        monkeypatch.setattr(company, "choose", lambda *_: ("say", WORDS))
        monkeypatch.setattr(company, "observe", Mock(side_effect=[v, changed]))
        company.company_turn(state, "Lark", api, None, stop, Mock(), gate)
        assert state["oil"]["dialogue_beats"] == 1 and not api.peer.called
        assert state["oil"]["speech_cancelled" if cancel else "stale_conversation"] == 1
        assert not state["seats"]["Lark"].get("answered")


@pytest.mark.parametrize(
    "line,qualifies",
    [
        ("Torren, my mother sang that tune.", True),
        ("Torren, can you take over?", False),
        ("Torren, guard the crossing.", False),
        ("Torren, Cinder agreed.", False),
        ("Everyone, hold position.", False),
    ],
)
def test_guard_change_only_exempts_explicitly_independent_social_line(line, qualifies):
    from kernel.lantern.conversation_check import independent_listener
    from tests.unit.kernel.test_lantern_independent_exchanges import together

    before = together()
    before["scene"]["heard_speech"] = []
    before["scene"]["surroundings"][-1]["position"].update(x=6, y=2)
    after = deepcopy(before)
    after["turn"] = "next"
    after["scene"]["surroundings"][-1]["position"].update(y=3)
    for ctx in [{}, {"company_ok": False}, {"company_ok": True, "selected_next": "GO quay"}]:
        assert independent_listener(before, ctx, line, "normal") is None
    partner = independent_listener(before, {"company_ok": True}, line, "normal")
    assert (partner == "Torren") is qualifies
    decision, reason = company.review_choice(before, after, "say", line, personal_to=partner)
    assert decision == ("say" if qualifies else None)
    assert reason == ("personal" if qualifies else "coverage")
    after["scene"]["travel_interrupted"] = True
    assert not company.review_choice(before, after, "say", line, personal_to=partner)[0]


def test_listener_correction_is_conditional_and_never_changes_the_model_choice():
    for correction in (True, False):
        client = client_reply(action="WAIT", text="")
        ctx = dict(check_listener=correction, likely_clear_at={"Torren": "normal"})
        assert propose(client, "Lark", ctx, ["WAIT", "say"], 14) == ("WAIT", "")
        request = client._payload.call_args.args[0]
        assert ("You addressed yourself" in request) is correction
        assert "Leave room to listen" not in request


def test_fresh_direct_reply_keeps_the_floor_until_its_receipt(monkeypatch):
    with ThreadPoolExecutor(1) as pool:
        gate = company.WalkingTable(pool)
        original = company.execute

        def checked(*args):
            assert {"Lark", "Torren"} <= gate.talking
            return original(*args)

        monkeypatch.setattr(company, "execute", checked)
        stats, _ = think(monkeypatch, seat(), asked(-1), lambda *_: ("say", WORDS), gate=gate)
        assert stats["speech_committed"] == 1 and not gate.talking
