"""A moving conversation depends on the chosen listener, not every passing silhouette."""

from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from threading import Event
from unittest.mock import Mock

import pytest

from kernel.lantern import company
from kernel.lantern.director import propose
from kernel.lantern.discourse import Purpose
from tests.unit.kernel.test_lantern_memory import marching
from tests.unit.kernel.test_lantern_navigation import client_reply

pytestmark = pytest.mark.unit
WORDS = "Torren, how did you learn that tune?"


def street(y, shadow):
    view = marching(y)
    scene = view["scene"]
    scene["escort"]["own"] = ["join"]
    view["speech_references"] = {
        row["reference"]: row["name"]
        for row in scene["surroundings"]
        if row.get("name") and row["reference"] != "self"
    }
    scene["surroundings"].append(dict(reference=shadow, position=dict(area="road", x=5, y=3)))
    return view


def public_context(**settings):
    ctx = dict(
        conversation_mode=True,
        name="Lark",
        job={"traveller": "Elara"},
        likely_clear_at={"Torren": "normal"},
        reply_options={},
    )
    client = client_reply(
        **dict(
            dict(
                action="say",
                text=WORDS,
                speech_act="social",
                intended="Torren",
                subject="music",
                intent_choice="new",
                audience="public",
            ),
            **settings,
        )
    )
    assert propose(client, "Lark", ctx, ["say", "WAIT"], 28) == ("say", WORDS)
    return ctx


@pytest.mark.parametrize(
    "change",
    [
        "public",
        "no_consent",
        "company_only",
        "missing",
        "changed",
        "duplicate",
        "too_far",
        "fallen",
        "danger",
        "job",
        "third_party",
        "private",
        "new_question",
        "wrong_step",
        "handoff",
        "unknown_position",
        "no_identity",
        "wounded",
        "new_control",
    ],
)
def test_public_address_survives_incidental_traffic_only(change):
    old, latest = street(-1, "shape"), street(0, "outline")
    ctx = public_context(
        audience={"no_consent": "unchanged", "company_only": "company"}.get(change, "public")
    )
    rows = latest["scene"]["surroundings"]
    friend = rows[1]
    words = WORDS
    if change == "missing":
        rows.remove(friend)
    if change == "changed":
        latest["speech_references"][friend["reference"]] = "another"
    if change == "no_identity":
        old["speech_references"].clear()
    if change == "duplicate":
        rows.append(dict(friend, reference="double"))
    if change == "too_far":
        friend["position"]["x"] += 3
    if change == "fallen":
        friend["health"] = 0
    if change == "wounded":
        rows[-1].update(health=2, max_health=8)
    if change == "unknown_position":
        rows[-1].pop("position")
    if change == "danger":
        latest["scene"]["travel_interrupted"] = True
    if change == "new_control":
        latest["control_ref"] = "another"
    if change == "job":
        latest["scene"]["escort"]["stage"] = "lost"
    if change == "private":
        ctx["personal_to"] = "Torren"
    if change == "new_question":
        latest["scene"]["heard_speech"].append(dict(speaker="Torren", text="Where now?"))
    if change == "third_party":
        words = "Torren, did Cinder teach you?"
    if change == "wrong_step":
        rows[0]["position"]["x"] += 1
    if change == "handoff":
        words = "Torren, take over my post."
        rows.append(dict(reference="guard", name="Cinder", position=dict(area="road", x=5, y=1)))
    with ThreadPoolExecutor(1) as pool:
        gate = company.WalkingTable(pool)
        assert gate.remember_step("Lark", old, "MOVE south", words, context=ctx)
        remark = gate.remarks["Lark"]
        verdict = remark.changed(latest)
        assert (verdict is None) == (change == "public"), verdict
        assert bool(company.review_choice(old, latest, "say", words, remark=remark)[0]) == (
            change == "public"
        )


@pytest.mark.parametrize("case", ["public", "replacement", "private", "urgent", "coverage"])
def test_stationary_preflight_and_final_attempt_retain_exact_listener(monkeypatch, case):
    old, fresh = street(0, "a"), street(0, "b")
    fresh["turn"] = "preflight"
    last = deepcopy(fresh)
    last["turn"] = "final"
    last["scene"]["surroundings"][-1]["reference"] = "c"
    if case == "replacement":
        last["speech_references"][last["scene"]["surroundings"][1]["reference"]] = "replacement"
    if case == "urgent":
        last["scene"]["travel_interrupted"] = True
    words = WORDS
    if case == "coverage":
        words = "Torren, guard the front!"
        last["scene"]["surroundings"].append(
            dict(reference="other", name="Cinder", position=dict(area="road", x=5, y=1))
        )
    purpose = Purpose("social", "Torren", "music", "Torren", None, None)
    s = dict(
        phase="Escort",
        oil={},
        _company_ok=True,
        _open_air=case != "private",
        _speech_purpose=purpose,
    )
    see = Mock(return_value=fresh)
    monkeypatch.setattr(company, "observe", see)
    commit = Mock(side_effect=[company.ChangedView(last), True])
    monkeypatch.setattr(company, "execute", commit)
    gate = company.Interactions()
    with gate.reserve({"actor:Torren"}, 0):
        pass
    ok = company.submit_choice(s, Mock(), "Lark", old, "say", words, Event(), gate, 0, None)
    assert ok == (case == "public")
    see.assert_called_once()
    assert commit.call_count == (2 if ok else 0 if case == "private" else 1)
    if ok:
        assert s["oil"]["speech_public_address_committed"] == 1
        assert [c.args[3]["turn"] for c in commit.call_args_list] == ["preflight", "final"]
        assert all(c.args[4] == ("say", words) for c in commit.call_args_list)
    else:
        assert "speech_public_address_committed" not in s["oil"]
        assert s["oil"]["speech_stale"] == 1


@pytest.mark.parametrize("label", ["public", "company", "unchanged", None, True, "unknown"])
def test_semantic_consent_has_one_source_and_defaults_to_strict(label):
    ctx = public_context(audience=label, company_ok=True, open_air=True)
    assert bool(ctx.get("company_ok")) == (label in ("public", "company"))
    assert bool(ctx.get("open_air")) == (label == "public")


@pytest.mark.parametrize("mode", ["group", "nobody", "swapped", "missing", "named", "warning"])
def test_public_group_still_requires_a_known_listener_and_no_interruptions(mode):
    old, fresh = street(0, "old"), street(0, "new")
    fresh["turn"] = "new"
    friend = fresh["scene"]["surroundings"][1]
    if mode == "swapped":
        fresh["speech_references"][friend["reference"]] = "different"
    if mode == "nobody":
        friend["position"]["x"] += 4
    if mode == "warning":
        fresh["scene"]["heard_speech"].append(dict(speaker="Torren", text="Stop!"))
    choice, _ = company.review_choice(
        old,
        fresh,
        "say",
        WORDS if mode == "named" else "Who knows that tune?",
        company_ok=True,
        open_air=True,
        intended=None if mode == "missing" else "",
    )
    assert bool(choice) == (mode == "group")


@pytest.mark.parametrize("change", ["near", "job", "lost", "private", "retreat", "handoff"])
def test_predicted_proximity_change_carries_the_original_audience(change):
    old, fresh = street(-1, "shadow"), street(0, "other")
    for view in (old, fresh):
        scene = view["scene"]
        scene["escort"].update(traveller_here=dict(x=5, y=2), near=view is fresh)
        scene["surroundings"][2]["position"]["y"] = 2
    if change == "job":
        fresh["scene"]["escort"]["waiting"] = True
    if change == "lost":
        fresh["scene"]["surroundings"][1]["position"]["x"] += 4
    if change == "retreat":
        fresh["scene"]["heard_speech"].append(dict(speaker="Torren", text="Retreat!"))
    if change == "handoff":
        fresh["scene"]["surroundings"].append(
            dict(reference="second", name="Vesper", position=dict(area="road", x=5, y=1))
        )
    with ThreadPoolExecutor(1) as pool:
        table = company.WalkingTable(pool)
        ctx = public_context(audience="unchanged" if change == "private" else "public")
        words = "Torren, I'll check the wheel."
        assert table.remember_step("Lark", old, "MOVE south", words, context=ctx)
        remark = table.remarks["Lark"]
        stats = {}
        assert (remark.changed(fresh, stats) is None) == (change == "near")
        if change == "near":
            assert stats["step_verified_escort"] == stats["public_address_checked"] == 1
            assert company.review_choice(old, fresh, "say", words, remark=remark)[0] == "say"
