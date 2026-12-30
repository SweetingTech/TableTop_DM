"""Submit through the real admission and reservation paths, with a shared room."""

from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from threading import Barrier, Event
from unittest.mock import Mock

import pytest

from kernel.lantern import company
from kernel.lantern.discourse import Purpose
from kernel.lantern.speaking import FairSpeakingTurns
from tests.unit.kernel.test_lantern_independent_exchanges import question, together

pytestmark = pytest.mark.unit


def pair(name, target):
    view = together()
    view["scene"]["surroundings"].append(
        dict(name="Nera", reference="Nera", position=dict(area="road", x=5, y=1))
    )
    view["scene"]["identity"]["name"] = name
    view["speech_references"] = {}
    for row in view["scene"]["surroundings"]:
        if row["reference"] == "self":
            row["name"] = name
        elif row.get("name") == name:
            row["name"] = "Lark"
        if row.get("name"):
            view["speech_references"][row["reference"]] = row["name"]
    state = dict(
        phase="Escort",
        oil={},
        _speech_observed=1.0,
        _speech_purpose=Purpose("social", target, "songs", target, None, None),
    )
    return view, state


def test_real_submission_overlaps_two_pairs_even_while_bystander_moves(monkeypatch):
    turns = FairSpeakingTurns(lambda: 1.0)
    simultaneous = Barrier(2)

    def submit(*args):
        simultaneous.wait(timeout=3)
        return True

    monkeypatch.setattr(company, "execute", submit)
    with ThreadPoolExecutor(2) as pool:
        table = company.WalkingTable(pool, activities=True, turns=turns)

        def speak(name, target):
            view, state = pair(name, target)
            ok = company.submit_choice(
                state,
                Mock(),
                name,
                view,
                "say",
                "Nice tune.",
                Event(),
                table,
                table.snapshot(),
                None,
            )
            assert ok and state["_exchange"] == {name, target}

        with table.reserve({"actor:Cinder"}, 0):
            # A bystander for Lark, a participant for Vesper. Only the latter must wait.
            assert "actor:Cinder" not in company.interaction_keys(
                dict(pair("Lark", "Torren")[1], _parallel_speech=True),
                "Lark",
                pair("Lark", "Torren")[0],
                "say",
                "normal",
            )
        with table.reserve({"actor:Nera"}, table.snapshot()):
            a = pool.submit(speak, "Lark", "Torren")
            b = pool.submit(speak, "Vesper", "Cinder")
            a.result(timeout=5)
            b.result(timeout=5)
        assert not turns.remaining({"actor:Nera"}, 1.0)
        view, state = pair("Vesper", "Torren")
        assert not company.submit_choice(
            state, Mock(), "Vesper", view, "say", "Hello.", Event(), table, 0, None
        )
        assert state["oil"]["speech_yielded"] == 1


def test_typed_intent_keeps_unnamed_reply_through_other_conversation():
    old = together()
    now = deepcopy(old)
    now.update(turn="next", speech_revision="new")
    line = dict(speaker="Vesper", text="Cinder, do you like music?")
    now["scene"]["heard_speech"].append(line)
    assert company.review_choice(old, now, "say", "I do.", intended="Torren")[0]
    line["text"] = "Torren, do you like music?"
    assert not company.review_choice(old, now, "say", "I do.", intended="Torren")[0]


def test_npc_answer_only_competes_with_asker_and_speaker():
    _, scene = question()
    npc = next(iter(scene.heard))
    scene.players["Nera"] = scene.players["Lark"]
    assert company.cue_audience(scene, npc, "Lark") == {"actor:" + npc, "actor:Lark"}


def test_footstep_is_not_an_interruption_but_a_changed_private_audience_is():
    old, _ = pair("Lark", "Torren")
    old["scene"]["surroundings"].append(
        dict(name="Smith", reference="smith", position=dict(area="road", x=5, y=3))
    )
    old["speech_references"]["smith"] = "stable-smith"
    now = deepcopy(old)
    now["turn"] = "step"
    bystander = now["scene"]["surroundings"][-1]
    bystander["position"]["y"] += 1
    assert company.review_choice(old, now, "say", "Nice tune.", intended="Torren")[0]
    bystander["position"]["y"] += 15
    assert company.review_choice(old, now, "say", "Nice tune.", intended="Torren")[0] is None
