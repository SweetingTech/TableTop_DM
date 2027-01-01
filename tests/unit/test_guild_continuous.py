"""A–G. No network, no authorship over live characters. Real typed TTDM receipts."""

import json
import os
import secrets
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from domains.tabletop.continuity import MENU, Intent
from experiments.guild_continuous import Choice, Continuous, restore
from experiments.guild_report import parallel_time
from experiments.guild_table import Table
from experiments.guild_trial import point
from tests.unit.test_guild_table import grant as grant
from tests.unit.test_guild_table import table as table

pytestmark = pytest.mark.unit


def advance(t, seconds):
    for _ in range(seconds):
        t.g.runner.run_once(t.g.clock().next_due)
    assert t.g.sim.replay(t.g.branch).state_hash == t.g.state().state_hash


def seat_ready(t, n):
    end = time.monotonic() + 5
    while not t.g.ready(n):
        assert time.monotonic() < end
        time.sleep(0.03)


def controlled(g, tmp_path):
    trial = Continuous(
        g, {k: ["fake", "backup"] for k in [*g.seats, "Zero", "DM"]}, {"fake"}, tmp_path, span=8
    )
    g.configure(False, continuous=True)
    for role in trial.roles.values():
        role.send = lambda *a: pytest.fail("unexpected provider request")
    return trial


def decide(t, n, **data):
    seat_ready(t, n)
    t.choose(n, t.observe(n), Choice.model_validate(data), secrets.token_hex(6))


@pytest.mark.parametrize("grant", [2])
def test_suspended_receipts_and_repeating_jobs(table, tmp_path):
    t = controlled(table, tmp_path)
    seat = table.seats["Red"]
    job = Intent(kind="watch", seconds=2, recurring=True)
    first = t.commit("Red", seat.view(), MENU, "a", activity=job)
    advance(t, 7)
    seat_ready(t, "Red")
    pause = Intent(kind="watch", op="pause")
    last = t.commit("Red", seat.view(), MENU, "b", activity=pause)
    assert first["fields"]["recurring"] and first["fields"]["interruptible"]
    assert parallel_time([first, last], [(first["world"], t.now, "Red")], t.now) == 7
    assert seat.confirmed == {first["event"]} and seat.pending
    assert table.controller("Red").mode != "AUTONOMOUS"
    table.seats["Blue"].pending = seat.pending
    with pytest.raises(RuntimeError, match="suspended receipt"):
        table.reconcile_suspended("Blue")
    table.seats["Blue"].pending = None
    t.verify()
    assert not seat.pending and seat.confirmed == t.events == {first["event"], last["event"]}


def test_a_secret_never_leaves_voice_and_listener_can_interrupt(table, tmp_path):
    t = controlled(table, tmp_path)
    secret = secrets.token_hex(16)
    words = " ".join(["A", "forge"] + ["iron"] * 74 + ["rent", "must", "equal", secret])
    decide(t, "Red", action="say", text=words)
    assert t.minds["Red"].voice.end(80) == t.now + 30
    assert secret not in json.dumps(t.observe("Blue").context)
    advance(t, 3)
    t.body_tick("Red")
    inv = t.observe("Blue")
    assert inv.context["open"] == ["L1"] and "forge" in json.dumps(inv.context)
    assert secret not in json.dumps(inv.context)
    assert not t.observe("Absent").links
    t.choose("Blue", inv, Choice(action="interrupt", reply="L1", text="Wait!"), "cut")
    assert t.minds["Blue"].voice.cut_in
    advance(t, 1)
    t.body_tick("Blue")
    decide(t, "Red", action="hold", thought="reconsider")
    assert t.minds["Red"].voice.pause_at
    decide(t, "Red", action="drop")
    advance(t, 38)
    t.body_tick("Red")
    assert secret not in json.dumps(t.observe("Blue").context)
    assert secret not in json.dumps(t.mem["Blue"].private())
    assert secret not in str(t.g.sim.command_history)
    assert secret not in (tmp_path / "ledger.jsonl").read_text()
    assert len(t.events) == 2


def test_open_drink_wakes_owner_once_without_finishing_or_losing_words(table, tmp_path):
    t = controlled(table, tmp_path)
    m = t.minds["Red"]
    t.commit("Red", table.seats["Red"].view(), MENU, "mock", activity=Intent(kind="drink"))
    decide(t, "Red", action="say", text="First thought.")
    m.waiting.clear()
    t.body_tick("Red")
    assert m.voice.pause_at is not None and m.waiting == {"speech blocked"}
    m.waiting.clear()
    advance(t, 15)
    t.body_tick("Red")
    context = t.observe("Red").context
    assert not m.waiting and context["own_jobs"][0]["elapsed"] == 15
    assert context["my_voice"]["paused_seconds"] == 15
    with pytest.raises(ValueError, match="chosen duration"):
        Choice(action="listen", wake="own time")
    decide(t, "Red", action="say", text="Second thought.")
    assert t.observe("Red").context["held"] == "Second thought."
    assert not t.observe("Blue").links
    decide(t, "Red", action="do", activity=dict(kind="drink", op="finish"))
    t.body_tick("Red")
    assert "resource released" in m.waiting
    decide(t, "Red", action="resume")
    advance(t, 1)
    t.body_tick("Red")
    heard = t.observe("Blue").context
    assert "First thought." in str(heard)
    assert "Second thought." not in str(heard)
    assert "Second thought." not in (tmp_path / "ledger.jsonl").read_text()
    assert len(t.events) == 3


def test_long_quiet_listener_keeps_early_words_without_model_requests(table, tmp_path):
    t = controlled(table, tmp_path)
    t.aux_due.clear()
    for m in t.minds.values():
        m.waiting.clear()
        m.quiet(t.now, 300, "own time")
    terms = [secrets.token_hex(6) + "." for _ in range(18)]
    with ThreadPoolExecutor(max_workers=1) as pool:
        for word in terms:
            seat_ready(t, "Red")
            t.commit(
                "Red",
                table.seats["Red"].view(),
                "Say assert in a normal voice",
                "mock",
                text=word,
                first=True,
                final=True,
                sequence=word,
            )
            t.pulse(pool)
            advance(t, 1)
    t.observe("Blue")
    assert not t.pending and not t.minds["Blue"].decisions
    assert all(word in str(t.minds["Blue"].remembered) for word in terms)
    assert not t.minds["Absent"].remembered


def test_efg_silence_other_room_late_arrival_and_new_process(table, tmp_path):
    t = controlled(table, tmp_path)
    for n, kind in [("Red", "eat"), ("Blue", "read"), ("Absent", "craft")]:
        v = table.seats[n].view()
        t.commit(n, v, MENU, "mock", activity=Intent(kind=kind, seconds=65))
        t.minds[n].waiting.clear()
        t.minds[n].quiet(t.now, 30, "own time")
    seat_ready(t, "Red")
    t.commit(
        "Red", table.seats["Red"].view(), MENU, "mock", activity=Intent(kind="watch", seconds=48)
    )
    t.minds["Red"].commitments.append("come back tomorrow")
    decide(t, "Red", action="hold", thought="meet after breakfast", seconds=30, wake="own time")
    t.mem["Red"].thought = "private"
    advance(t, 15)
    assert all(not m.due(t.now) for m in t.minds.values())
    assert all(t.body(n).visible(t.now)[0]["elapsed"] == 15 for n in t.minds)
    seat_ready(t, "Blue")
    view = t.observe("Blue")
    red = next(x for x in view.view["scene"]["surroundings"] if x.get("name") == "Red")
    assert {a["kind"] for a in red["activities"]} == {"eat", "watch"}
    assert "craft" not in str(view.view["scene"]["surroundings"])
    t.stimulus("Blue", "threat", important=True)
    assert t.minds["Blue"].due(t.now)
    path = t.checkpoint()
    state, _, meta = restore(path)
    assert meta["ties"]["Red"] == [["friend", "Blue"]]
    code = """
import sys,uuid,os,json
from pathlib import Path
from experiments.guild_continuous import restore
from domains.tabletop.continuity import occupations
from domains.tabletop.world_time import read_clock
from kernel.api.app import create_app
app=create_app(artifact_root=Path(sys.argv[1]).parent/'restarted')
state,minds,meta=restore(Path(sys.argv[1]))
now=read_clock(state).seconds
b=occupations(state,uuid.UUID(meta["ids"]["Red"]))
assert b.jobs['eat'].elapsed(now)==15
assert b.jobs['eat'].intent.seconds-b.jobs['eat'].elapsed(now)==50
assert b.jobs['watch'].elapsed(now)==15
assert minds['Red'].commitments==['come back tomorrow']
assert minds["Red"].journal.items["T1"].memory.original=="meet after breakfast"
assert minds["Red"].journal.items["T1"].open
assert meta['memories']['Red']['thought']=='private'
assert meta['ties']['Red']==[['friend','Blue']]
assert state.state_hash==sys.argv[2]
print("restored")
"""
    r = subprocess.run(
        [sys.executable, "-c", code, str(path), state.state_hash],
        text=True,
        capture_output=True,
        timeout=45,
        check=True,
    )
    assert "restored" in r.stdout
    advance(t, 50)
    assert all(not t.body(n).current(t.now) for n in t.minds)


@pytest.mark.parametrize("table", [3], indirect=True)
def test_two_steps_at_normal_volume_partial_overlap_hides_only_middle(table, tmp_path):
    t = controlled(table, tmp_path)
    decide(t, "Red", action="move", direction="west")
    t.body_tick("Red")
    advance(t, 1)

    def speak(n, text):
        seat_ready(t, n)
        action = "Say assert in a normal voice"
        return t.commit(n, table.seats[n].view(), action, "mock", text=text, first=True, final=True)

    speak("Absent", "First fragment.")
    advance(t, 2)
    speak("Red", "A different voice.")
    hidden = "middle-" + secrets.token_hex(10)
    middle = speak("Absent", hidden)
    assert "SOUND" in middle["perceived"]["Blue"]
    advance(t, 1)
    speak("Absent", "Last fragment.")
    view = t.observe("Blue").context
    assert "First fragment." in str(view) and "Last fragment." in str(view)
    assert "A different voice." in str(view)
    assert hidden not in str(view)
    assert hidden not in str(t.minds["Blue"].remembered)


@pytest.mark.parametrize("table", [3], indirect=True)
def test_new_arrival_sees_elapsed_work_without_private_associations(table, tmp_path):
    t = controlled(table, tmp_path)
    t.commit(
        "Red", table.seats["Red"].view(), MENU, "mock", activity=Intent(kind="eat", seconds=200)
    )
    t.minds["Red"].signals["raise fist"] = "only known privately"

    def observed():
        v = t.observe("Absent")
        assert "only known privately" not in str(v.context)
        return next(s for s in v.view["scene"]["surroundings"] if s.get("name") == "Red")

    assert not observed().get("activities")
    advance(t, 15)
    decide(t, "Absent", action="move", direction="west", steps=1)
    t.body_tick("Absent")
    seat_ready(t, "Absent")
    assert observed()["activities"][0]["elapsed"] == 15
    assert t.g.sim.replay(t.g.branch).state_hash == t.g.state().state_hash


def test_visible_step_wakes_any_listener_but_respects_other_wakes(table, tmp_path):
    t = controlled(table, tmp_path)
    for name in ("Blue", "Absent"):
        t.minds[name].waiting.clear()
        decide(t, name, action="listen")
    decide(t, "Red", action="move", direction="west", steps=2)
    t.body_tick("Red")
    blue = t.minds["Blue"]
    assert blue.waiting == {"movement"} and blue.due(t.now)
    assert not t.minds["Absent"].due(t.now)
    blue.waiting.clear()
    decide(t, "Blue", action="listen", wake="question")
    advance(t, 4)
    seat_ready(t, "Red")
    t.body_tick("Red")
    assert not t.minds["Red"].route and not blue.due(t.now)


def test_d_scoped_during_motion_revalidate_unrelated_and_hazard(table, tmp_path):
    t = controlled(table, tmp_path)
    inv = t.observe("Red")
    t.commit(
        "Absent",
        table.seats["Absent"].view(),
        MENU,
        "remote",
        activity=Intent(kind="work", seconds=30),
    )
    t.choose("Red", inv, Choice(action="move", direction="west", steps=4), "formation")
    t.body_tick("Red")
    decide(t, "Red", action="say", text="All along the road we watch the trees and the sky.")
    advance(t, 3)
    t.body_tick("Red")
    assert t.minds["Red"].voice.sent == 8 and t.minds["Red"].route.left == 3
    advance(t, 1)
    seat_ready(t, "Red")
    t.body_tick("Red")
    seat_ready(t, "Red")
    inv = t.observe("Red")
    assert point(inv.view) == (-2, 0)
    t.invites["Red"] = inv
    t.stimulus("Red", "threat", important=True)
    t.choose("Red", inv, Choice(action="move", direction="west"), "obsolete")
    assert not t.minds["Red"].route and t.minds["Red"].voice.pause_at
    assert t.body("Absent").visible(t.now)[0]["elapsed"] == 4
    assert "obsolete" in (tmp_path / "ledger.jsonl").read_text()


@pytest.mark.parametrize("kind,count", [("fixed", 8), ("home", 8), ("caravan", 9)])
def test_bcd_private_archive_with_injected_roles(kind, count, tmp_path, monkeypatch):
    src = os.getenv("TTDM_GUILD_SCENES")
    if not src:
        pytest.skip("Requires private Guild Master JSON, no LLM credentials")
    for name in ("DATABASE_URL", "REDIS_URL", "QDRANT_URL", "OPENROUTER_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("TTDM_OPERATOR_TOKEN", secrets.token_urlsafe(32))
    monkeypatch.setenv("TTDM_A2A_PUBLIC_URL", "http://127.0.0.1:8093")
    g = Table(Path(src), kind, tmp_path, max_steps=1000, story_scale=3600)
    t = controlled(g, tmp_path)
    assert len(g.seats) == count
    assert ("Zero" in t.roles) == (kind != "fixed")
    if kind != "fixed":
        assert {"Honey", "Tobin", "Rowan"} <= g.seats.keys()
    advance(t, 1)
    with ThreadPoolExecutor(max_workers=8) as pool:
        for n in g.seats:
            t.roles[n].send = lambda *args: '{"action":"listen","seconds":15,"wake":"own time"}'
            t.dispatch_mind(n, pool)
    t.collect()
    advance(t, 15)
    if kind == "fixed":
        assert t.observe("Dane").view["scene"]["story_opportunities"][0]["title"] == "A year or two"
    assert all(m.due(t.now) for m in t.minds.values())
    assert not t.events
    if kind == "home":
        t.aux_due.discard("DM")
        t.mem["Rowan"].thought = "private marker"
        payloads = []

        def bonded(model, system, data, *args):
            payloads.append(data)
            return json.dumps({"message": "Here." if len(payloads) == 2 else ""})

        t.roles["Zero"].send = bonded

        def check():
            with ThreadPoolExecutor(max_workers=1) as pool:
                t.background(pool)
            t.collect()

        check()
        seat_ready(t, "Rowan")
        t.commit("Rowan", g.seats["Rowan"].view(), MENU, "job", activity=Intent(kind="watch"))
        seat_ready(t, "Rowan")
        check()
        assert len(payloads) == 2 and t.mem["Rowan"].bond == ["Here."]
        assert "private marker" not in str(payloads)
        advance(t, 3)
        t.aux_due.add("Zero")
        check()
        assert len(payloads) == 2
    if kind == "fixed":
        secret = secrets.token_hex(16)
        line = " ".join(["forge"] + ["iron"] * 76 + ["rental", "condition", secret])
        decide(t, "Titus", action="say", volume="shout", text=line)
        assert t.minds["Titus"].voice.end(80) == t.now + 30
        advance(t, 3)
        t.body_tick("Titus")
        view = t.observe("Dane")
        assert "forge" in str(view.context["scene"]["heard_speech"])
        assert secret not in str(view.context)
        t.choose("Dane", view, Choice(action="interrupt", reply="L1", text="Wait!"), "cut")
        advance(t, 1)
        t.body_tick("Dane")
        decide(t, "Titus", action="drop")
        advance(t, 30)
        assert secret not in str(t.observe("Dane").context)
        assert secret not in str(t.minds["Dane"].remembered)
        assert secret not in str(t.mem["Dane"].private())
        assert secret not in (tmp_path / "ledger.jsonl").read_text()
        assert len(t.events) == 2
