import json
import threading
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest

from kernel.lantern import company
from kernel.lantern.coordination import escort_plan, share
from kernel.lantern.transport import ChangedView, Pending
from tests.unit.kernel.test_shipment import discussion_view

pytestmark = pytest.mark.unit


def briefing():
    view = discussion_view()
    del view["scene"]["shipment"]
    view["scene"]["escort"] = dict(
        traveller="Elara",
        route=["Inn", "Crossing", "Quay"],
        own=["join"],
        stage="outbound",
        traveller_here=dict(x=3, y=0),
    )
    view["scene"]["heard_speech"] = [dict(speaker="Torren", text="Lark, meet at the crossing?")]
    view["actions"] = ["Escort · Shield the traveller at close range"]
    return view


def test_private_intention_survives_a_reload_and_separation_until_known_resolution():
    from kernel.lantern.coordination import remember_intention
    from kernel.lantern.director import propose

    seat = {}
    view = briefing()
    ctx, opts, _ = escort_plan(view, seat, "Lark", False)
    client = Mock(timeout=1)
    client._payload.return_value = b"{}"
    client._chat.return_value = '{"action":"WAIT","intention":"stay alongside","text":""}', None
    assert propose(client, "Lark", ctx, opts, 9) == ("WAIT", "")
    assert "escort_intention" not in seat
    remember_intention(seat, ctx)
    seat = json.loads(json.dumps(seat))
    job = view["scene"]["escort"]
    del job["stage"], job["traveller_here"]
    ctx, _, _ = escort_plan(view, seat, "Lark", False)
    assert ctx["responsibility"]["your_intention"] == "stay alongside"
    assert ctx["responsibility"]["contact"] == "out of sight"
    assert "visible_volunteers_in_reach" not in ctx["responsibility"]
    assert (
        escort_plan(view, {}, "Lark", False)[0]["responsibility"]["your_intention"] == "undecided"
    )
    job.update(stage="crossing", traveller_here=dict(x=5, y=0), mustering=False)
    ctx, choices, _ = escort_plan(view, seat, "Lark", False)
    assert ctx["responsibility"]["last_contact"] == "out of sight"
    assert ctx["suggested_route"] is None and "WAIT" in choices
    remember_intention(seat, {**ctx, "selected_intention": "act independently"})
    assert seat["escort_intention"] == "act independently"
    job.update(stage="safe")
    ctx, _, _ = escort_plan(view, seat, "Lark", False)
    assert "responsibility" not in ctx and "escort_intention" not in seat


def test_handoff_needs_witnessed_volunteering_and_current_proximity():
    view = briefing()
    seat = {}
    job = view["scene"]["escort"]
    job.update(stage="crossing", traveller_here=dict(x=5, y=-1), mustering=False)
    view["scene"]["heard_speech"] = [dict(speaker="Torren", text="I'll take over!")]
    ctx, _, _ = escort_plan(view, seat, "Lark", False)
    share(ctx, seat)
    assert ctx["heard_plans"][0]["speaker"] == "Torren"
    assert ctx["responsibility"]["visible_companions_in_reach"] == ["Torren"]
    assert not ctx["responsibility"]["visible_volunteers_in_reach"]
    job["witnessed_work"] = [dict(worker="Torren", completed="Joined the escort.")]
    ctx, _, _ = escort_plan(view, seat, "Lark", False)
    assert ctx["responsibility"]["visible_volunteers_in_reach"] == ["Torren"]
    job.pop("witnessed_work")
    view["scene"]["surroundings"][1]["position"]["x"] = 10
    view["scene"]["heard_speech"] = [dict(speaker="Torren", text="Hello.")]
    ctx, _, _ = escort_plan(view, seat, "Lark", False)
    share(ctx, seat)
    assert ctx["heard_plans"][0]["text"] == "I'll take over!"
    assert ctx["responsibility"]["witnessed_volunteers"] == ["Torren"]
    assert not ctx["responsibility"]["visible_volunteers_in_reach"]
    job["own"] = ["decline"]
    assert "responsibility" not in escort_plan(view, {}, "Lark", False)[0]


def test_rejected_speech_cannot_change_a_volunteers_intention(monkeypatch):
    from kernel.lantern.scenes import Interactions

    seat = dict(key="private", escort_intention="stay alongside")
    s = dict(phase="Escort", seats={"Lark": seat}, oil={"paid": False}, models={"Lark": "hosted"})
    monkeypatch.setattr(company, "observe", lambda *_: briefing())

    def pick(s, name, ctx, *args):
        ctx["selected_intention"] = "go ahead"
        return "say", "I can go on ahead."

    monkeypatch.setattr(company, "choose", pick)
    monkeypatch.setattr(company, "dispatch", lambda *_: False)
    company.company_turn(s, "Lark", Mock(), Mock(), threading.Event(), Mock(), Interactions())
    assert seat["escort_intention"] == "stay alongside"


def test_reports_are_personal_and_do_not_change_work_or_set_a_destination():
    seat = {}
    view = briefing()
    ctx, options, _ = escort_plan(view, seat, "Lark", False)
    share(ctx, seat)
    assert ctx["asked_by"] == "Torren" and ctx["companions_nearby"] == ["Torren"]
    assert {"say", "WAIT", view["actions"][0]} <= set(options)
    assert "follow_up" not in seat
    view["scene"]["heard_speech"] = [dict(speaker="Torren", text="I got her to the quay!")]
    ctx, _, _ = escort_plan(view, seat, "Lark", False)
    share(ctx, seat)
    view["scene"]["heard_speech"] = []
    for memory in (seat, {}):
        ctx, _, _ = escort_plan(view, memory, "Lark", False)
        share(ctx, memory)
        assert bool(ctx["companion_reports"]) == (memory is seat)
        assert ctx["job"]["stage"] == "outbound" and ctx["job"]["own"] == ["join"]
        assert ctx["destination"] == "Crossing"


def test_settlement_retires_stale_requests_but_keeps_new_questions_and_receipts():
    from kernel.lantern.intent import reconsider
    from kernel.lantern.recall import focus, for_model

    seat = {}
    view = briefing()
    job = view["scene"]["escort"]
    job.update(stage="standoff", scouted="An armed group blocks the crossing.")
    old = "Lark, can you negotiate?"
    view["scene"]["heard_speech"][0]["text"] = old
    ctx, _, _ = escort_plan(view, seat, "Lark", False)
    share(ctx, seat)
    assert ctx["question_for_you"] == old
    seat.update(
        follow_up=dict(name="Lark", words=old, escort_stage="standoff"),
        answered=[dict(speaker="Torren", asked=old, you_said="Yes")],
        travelling=True,
        recent_lines=[old],
    )
    question = "Lark, wait here with me?"
    view["scene"]["heard_speech"].append(dict(speaker="Torren", text=question))
    job.update(
        stage="crossing",
        mustering=True,
        outcome="negotiate",
        witnessed_work=[dict(worker="Nera", completed="The road is still blocked.")],
    )
    ctx, opts, _ = escort_plan(view, seat, "Lark", False)
    share(ctx, seat)
    assert reconsider(seat, view, ctx, opts) is None
    assert "travelling" not in seat
    assert focus(ctx, seat) == question
    prompt = for_model(ctx)
    assert prompt["destination"] == "Crossing" and prompt["discussion"] == "muster"
    assert old not in str(prompt) and "blocked" not in str(prompt)
    assert prompt["companion_reports"] == [dict(speaker="Torren", text=question)]
    assert seat["answered"][0]["asked"] == old
    assert view["scene"]["heard_speech"][0]["text"] == old
    ctx, _, _ = escort_plan(view, seat, "Lark", False)
    assert ctx["question_for_you"] == question and len(ctx["heard"]) == 1
    job.update(mustering=False)
    ctx, _, _ = escort_plan(view, seat, "Lark", False)
    assert ctx["destination"] == "Quay" and not ctx["heard"]
    assert "question_for_you" not in ctx


def test_a_separated_scout_does_not_learn_the_outcome_or_lose_a_report():
    seat = {}
    view = briefing()
    ctx, _, _ = escort_plan(view, seat, "Lark", False)
    share(ctx, seat)
    job = view["scene"]["escort"]
    del job["stage"], job["traveller_here"]
    ctx, _, _ = escort_plan(view, seat, "Lark", False)
    share(ctx, seat)
    assert "settled" not in ctx["job"] and ctx["companion_reports"]
    assert ctx["job"]["last_sighting"]["stage"] == "outbound"


def test_arriving_at_the_quay_alone_is_not_completing_the_escort():
    view = briefing()
    job = view["scene"]["escort"]
    job.update(stage="crossing", traveller_here={"x": 5, "y": 1}, mustering=False)
    view["scene"]["surroundings"][0]["position"].update(x=5, y=4)
    view["actions"].extend(["Try to take one step north", "Try to take one step south"])
    ctx, options, _ = escort_plan(view, {}, "Lark", False)
    assert ctx["escort_distance"] == 3
    assert ctx["steps_toward_traveller"] == ["MOVE north"]
    assert {"MOVE north", "MOVE south", "WAIT"} <= set(options)
    assert "outside escort range" in ctx["goal"]
    job["traveller_here"]["y"] = 2
    assert escort_plan(view, {}, "Lark", False)[0]["escort_distance"] == 2
    job["own"] = ["decline"]
    assert "escort_distance" not in escort_plan(view, {}, "Lark", False)[0]
    del job["stage"], job["traveller_here"]
    job["own"] = ["join"]
    assert "steps_toward_traveller" not in escort_plan(view, {}, "Lark", False)[0]


def test_handoff_drafts_recheck_companions_leaving_reach_within_earshot():
    view = briefing()
    job = view["scene"]["escort"]
    job.update(stage="crossing", traveller_here=dict(x=5, y=0), mustering=False)
    fresh = deepcopy(view)
    fresh["turn"] = "two"
    fresh["scene"]["surroundings"][1]["position"]["x"] = 7
    assert company.listeners(view) == company.listeners(fresh)
    assert company.reaffirm(view, fresh, "say") is None
    assert company.reaffirm(view, fresh, view["actions"][0]) is None
    fresh["scene"]["surroundings"][1]["position"]["x"] = 5
    assert company.reaffirm(view, fresh, "say") == "say"


def test_success_removes_the_old_itinerary_from_the_active_prompt_only():
    view = briefing()
    view["scene"]["escort"].update(stage="safe", outcome="negotiate")
    seat = {"recent_work": ["Rally at the crossing for the last leg"]}
    ctx, options, _ = escort_plan(view, seat, "Lark", False)
    assert "Crossing" not in ctx["goal"] and "Quay" in ctx["goal"]
    assert "route" not in ctx["job"] and ctx["recent_actions"] == []
    assert "WAIT" in options and seat["recent_work"]
    assert view["scene"]["escort"]["route"] == ["Inn", "Crossing", "Quay"]


def test_arrivals_supersede_old_plans_even_when_a_line_is_rebound():
    from kernel.lantern.coordination import obsolete_draft

    view = briefing()
    view["scene"]["escort"].update(stage="crossing", mustering=True)
    here = view["scene"]["surroundings"][0]["position"]
    words = "Vesper and Cinder are still on their way — we wait here a moment longer."
    assert not obsolete_draft(view, words)
    for name in ("Vesper", "Cinder"):
        view["scene"]["surroundings"].append(dict(reference=name, name=name, position=here))
    ctx, _, _ = escort_plan(view, {}, "Lark", False)
    assert ctx["beside_you_now"] == ["Cinder", "Vesper"]
    assert obsolete_draft(view, words)
    assert obsolete_draft(view, "Captain, name your toll!")
    for line in (
        "Vesper and Cinder are on their way to the quay.",
        "Vesper and Cinder were on their way.",
        "Vesper, are you on your way?",
        "Torren is still on his way.",
        "We secured safe passage.",
    ):
        assert not obsolete_draft(view, line)
    api = Mock()
    s = dict(seats={"Lark": {}}, oil={})
    assert not company.execute(s, api, "Lark", view, ("say", words), threading.Event())
    api.peer.assert_not_called()
    assert s["oil"] == {"speech_obsolete": 1} and "follow_up" not in s["seats"]["Lark"]
    view["scene"]["escort"]["stage"] = "standoff"
    assert not obsolete_draft(view, "Captain, name your toll!")


def test_stranded_traveller_can_call_once_without_moving_anyone():
    from cognition.outing import Site, Traveller
    from kernel.lantern.game import ROYAL
    from kernel.lantern.travel import cue

    apart = Traveller(uuid4(), "Lark", Site("road", 5, 4), 10)
    job = SimpleNamespace(stage="crossing", hold_until=10, members=lambda _: [apart.entity])
    scene = SimpleNamespace(
        convoy=job,
        players={ROYAL: Traveller(uuid4(), ROYAL, Site("road", 5, 1), 10), "Lark": apart},
        seconds=9,
        recovering=set(),
    )
    save = {"history": ["escort-crossing"]}
    assert cue(save, scene) is None
    scene.seconds = 10
    beat, ctx = cue(save, scene)
    assert ctx["name"] == ROYAL and "Lark" not in str(ctx)
    assert beat == "escort-separated"
    save["history"].append(beat)
    assert cue(save, scene) is None
    save["history"].pop()
    scene.players["Lark"] = Traveller(apart.entity, "Lark", Site("road", 5, 3), 10)
    assert cue(save, scene) is None


def test_slow_dm_never_blocks_seats_and_cannot_revive_an_old_scene(monkeypatch):
    from concurrent.futures import ThreadPoolExecutor

    from kernel.lantern.game import CAPTAIN, ROYAL

    release = threading.Event()
    stop = threading.Event()
    started = threading.Event()

    def slow(*args):
        started.set()
        assert release.wait(5)
        return ("say", "Give her up!")

    monkeypatch.setattr(company, "choose", slow)
    api = Mock()
    s = dict(oil={}, history=[], errors={}, id=uuid4().hex)
    role = SimpleNamespace(ready=True, position=SimpleNamespace(x=5, y=-1))
    scene = SimpleNamespace(
        convoy=SimpleNamespace(stage="standoff"),
        players={CAPTAIN: role, ROYAL: role},
        recovering=set(),
        heard={CAPTAIN: []},
        seconds=10,
    )
    with ThreadPoolExecutor(max_workers=2) as pool:
        worker = company.CueWorker(pool)
        args = s, scene, 12, Mock(), api, stop
        try:
            assert not worker.escort(*args) and started.wait(2)
            assert not worker.escort(*args)
            assert pool.submit(lambda: "seat").result(timeout=2) == "seat"
            scene.convoy.stage = "crossing"
        finally:
            release.set()
        worker.pending.result(timeout=2)
        assert not worker.escort(*args)
    assert s["oil"]["dm_superseded"] == 1
    api.command.assert_not_called()


@pytest.mark.parametrize("stage", ["safe", "withdrawn"])
@pytest.mark.parametrize("ending", ["arrival", "timeout", "change", "words", "body", "elsewhere"])
def test_independent_arrival_is_bounded_and_requires_an_accepted_trip(stage, ending):
    from cognition.outing import Site, Traveller
    from kernel.lantern import travel
    from kernel.lantern.game import INN, QUAY, ROYAL, SITES

    target = QUAY if stage == "safe" else INN
    x, y = SITES[target]
    here = Site("road", x, y)
    other = Traveller(uuid4(), "Lark", Site("road", x, y - 4), 10)
    scene = SimpleNamespace(
        convoy=SimpleNamespace(stage=stage, members=lambda deed: []),
        players={ROYAL: Traveller(uuid4(), ROYAL, here, 10), "Lark": other},
    )
    seat = dict(entity=str(other.entity), recent_lines=[f"I'll join you at {target}."])
    save = dict(oil={}, seats={"Lark": seat})
    if ending != "words":
        seat["working"] = dict(trip=dict(name=target, x=x, y=y, z=0))
    if ending == "body":
        seat["entity"] = str(uuid4())
    elif ending == "elsewhere":
        seat["working"]["trip"]["y"] += 1
    args = Mock(), Mock(), threading.Event(), Mock()
    assert not travel.direction(save, scene, 100, *args)
    if ending in ("words", "body", "elsewhere"):
        assert save["oil"]["closing"] == 100
        return
    assert "closing" not in save["oil"]
    if ending == "arrival":
        scene.players["Lark"] = Traveller(other.entity, "Lark", Site("road", x, y - 1), 10)
    elif ending == "change":
        seat["working"].pop("trip")
    assert not travel.direction(save, scene, 190 if ending == "timeout" else 105, *args)
    assert save["oil"]["assembled_at_end"] is (ending != "timeout")
    args[1].command.assert_not_called()


@pytest.mark.parametrize("wait_out", [False, True])
def test_only_volunteers_matter_and_no_straggler_can_trap_the_group(wait_out):
    from cognition.outing import Site, Traveller
    from kernel.lantern import travel
    from kernel.lantern.game import EAST, ROYAL, SITES

    here = Site("road", *SITES[EAST])
    far = Site("road", 0, 0)
    lead = Traveller(uuid4(), "Lark", here, 10)
    other = Traveller(uuid4(), "Nera", far, 10)
    job = SimpleNamespace(
        stage="crossing",
        hold_until=0,
        revision=7,
        members=lambda deed: [lead.entity] if deed == "rally" else [lead.entity, other.entity],
    )
    scene = SimpleNamespace(
        seconds=20,
        convoy=job,
        recovering=set(),
        players={
            ROYAL: Traveller(uuid4(), ROYAL, here, 10),
            "Lark": lead,
            "Nera": other,
            "Serev": Traveller(uuid4(), "Serev", far, 10),
        },
    )
    save = {"oil": {}, "history": [], "id": uuid4().hex}
    api = Mock()
    args = Mock(), api, threading.Event(), Mock()
    assert not travel.direction(save, scene, 20, *args)
    api.command.assert_not_called()
    if not wait_out:
        scene.players["Nera"] = Traveller(other.entity, "Nera", here, 10)
    assert travel.direction(save, scene, 111 if wait_out else 21, *args)
    assert save["oil"]["assembled_at_crossing"] is not wait_out
    job.stage = "safe"
    assert not travel.direction(save, scene, 120, *args)
    assert ("closing" in save["oil"]) is not wait_out
    assert not travel.direction(save, scene, 211, *args)
    assert save["oil"]["assembled_at_end"] is not wait_out
    api.command.assert_called_once()


@pytest.mark.parametrize("changed", [False, True])
def test_revalidate_one_definite_refusal_without_repeating_observation(monkeypatch, changed):
    before = briefing()
    fresh = deepcopy(before)
    fresh["turn"] = "two"
    if changed:
        fresh["scene"]["escort"]["stage"] = "standoff"
    execute = Mock(side_effect=[ChangedView(fresh), True])
    observe = Mock(side_effect=AssertionError)
    monkeypatch.setattr(company, "execute", execute)
    monkeypatch.setattr(company, "observe", observe)
    s = {"oil": {}}
    assert (
        company.dispatch(
            s, Mock(), "Lark", before, before["actions"][0], "", True, threading.Event()
        )
        is not changed
    )
    assert execute.call_count == (1 if changed else 2)
    assert not observe.called


def test_ambiguous_refusal_is_never_replayed(monkeypatch):
    execute = Mock(side_effect=Pending)
    monkeypatch.setattr(company, "execute", execute)
    with pytest.raises(Pending):
        company.dispatch(
            {"oil": {}}, Mock(), "Lark", briefing(), "say", "Hello", True, threading.Event()
        )
    execute.assert_called_once()


def test_wall_time_never_overrides_world_readiness():
    from cognition.outing import Site, Traveller
    from kernel.lantern import travel
    from kernel.lantern.game import ROYAL

    pos = Site("road", 1, 0)
    person = Traveller(uuid4(), "Lark", pos, 10)
    princess = Traveller(uuid4(), ROYAL, pos, 10)
    job = SimpleNamespace(
        stage="outbound", hold_until=0, revision=7, members=lambda deed: [person.entity]
    )
    scene = SimpleNamespace(
        seconds=3, convoy=job, recovering={ROYAL}, players={ROYAL: princess, "Lark": person}
    )
    save = {"oil": {"step_due": 25}, "history": ["escort-outbound"], "id": uuid4().hex}
    api = Mock()
    args = save, scene, 170, Mock(), api, threading.Event(), Mock()
    assert not travel.direction(*args)
    api.command.assert_not_called()
    scene.recovering.clear()
    assert travel.direction(*args)
    api.command.assert_called_once()


def test_busy_seat_does_not_block_an_unrelated_ready_actor(monkeypatch):
    from kernel.lantern.game import CAST

    scene = SimpleNamespace(
        shipment=SimpleNamespace(delivered=0, paid=False),
        witnesses={},
        recovering=set(CAST) - {"Vesper"},
    )
    stop = threading.Event()
    ran = []
    for fn in ("validate", "refresh", "direction", "check_host"):
        monkeypatch.setattr(company, fn, lambda *args: None)

    def ready(local, name, *args):
        ran.append(name)
        stop.set()
        return company.Result(local, 0)

    monkeypatch.setattr(company, "work", ready)
    state = dict(oil={}, turn=0, seats={n: {} for n in CAST}, models=dict.fromkeys(CAST, "hosted"))
    company.play(state, Mock(), lambda: scene, Mock(), Mock(), stop, Mock())
    assert ran == ["Vesper"]


def test_projection_check_is_cancellable_and_releases_transaction(monkeypatch):
    from contextlib import contextmanager

    from kernel.lantern import records

    stop = threading.Event()
    opened = []

    @contextmanager
    def transaction(**kwargs):
        opened.append(True)
        try:
            yield MockDatabase()
        finally:
            opened.pop()

    class MockDatabase:
        @contextmanager
        def cursor(self):
            yield "cursor"

    def wait(seconds):
        assert not opened and seconds > 0

    monkeypatch.setattr(stop, "wait", wait)
    monkeypatch.setattr(records, "transaction", transaction)
    pending = Mock(side_effect=[{"body"}, set()])
    monkeypatch.setattr(records, "pending_observers", pending)
    state = {"actor": str(uuid4()), "scope": dict(world_id="world", branch_id="branch")}
    assert records.await_projection(state, "db", "body", stop)
    pending.assert_called_with("cursor", "world", "branch", ["body"])
    stop.set()
    assert not records.await_projection(state, "db", "body", stop)
    assert pending.call_count == 2
