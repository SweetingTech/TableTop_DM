"""A real in-memory A2A exchange. No external routes or private scene files."""

import json
import secrets
import time
import uuid

import pytest

from experiments.guild_table import Table
from experiments.guild_trial import Trial, duration
from kernel.lantern.speaking import Turn

pytestmark = pytest.mark.unit


@pytest.fixture
def grant():
    return 128


@pytest.fixture
def table(tmp_path, monkeypatch, request, grant):
    for key in ("DATABASE_URL", "QDRANT_URL", "REDIS_URL"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("TTDM_OPERATOR_TOKEN", secrets.token_urlsafe(32))
    monkeypatch.setenv("TTDM_A2A_PUBLIC_URL", "http://127.0.0.1:8093")
    zone = str(uuid.uuid4())
    people = ["Red", "Blue", "Absent"]
    spacing = getattr(request, "param", 40)
    positions = [0, 1, spacing]
    if isinstance(spacing, dict):
        people = ["Red", "Blue", "Absent"] + [f"Guest{i}" for i in range(spacing["listeners"] - 2)]
        positions = [0] + [1] * (len(people) - 1)
    world = dict(
        schema_version=1,
        campaign_id=str(uuid.uuid4()),
        title="Test evening",
        locations=[dict(zone_id=zone, name="At home", ambient_light=1.0)],
        residents=[
            dict(entity_id=str(uuid.uuid4()), name=name, zone_id=zone, x=x, y=0)
            for name, x in zip(people, positions, strict=True)
        ],
        factions=[],
    )
    cast = [
        dict(
            name=n,
            species="Human",
            class_name="Fighter",
            authored_identity=dict(backstory="private memory of " + n),
        )
        for n in people
    ]
    world["relationships"] = [
        dict(
            subject_id=world["residents"][0]["entity_id"],
            target_id=world["residents"][1]["entity_id"],
            kind="friend",
        )
    ]
    for key, name, data in [("1-17", "world", world), ("linked", "cast", cast)]:
        (tmp_path / key).mkdir()
        (tmp_path / key / (name + ".json")).write_text(json.dumps(data))
    g = Table(tmp_path, "house", tmp_path, max_steps=grant)
    g.configure(False)
    g.runner.run_once(g.clock().next_due)
    return g


def test_full_line_lost_ack_hearing_boundary_and_clock_cap(table, tmp_path):
    g = table
    t = Trial(g, {k: ["a", "b"] for k in [*g.seats, "DM"]}, set(), tmp_path)
    text = " ".join(f"word{i}" for i in range(40))
    start = len(g.sim.command_history[g.branch])
    row = g.commit(
        "Red", g.seats["Red"].view(), "Say assert in a normal voice", text, lose_ack=True
    )
    assert len(g.sim.command_history[g.branch]) == start + 1
    inv = t.invite("Blue", g.seats["Blue"].view())
    assert inv.links == {"L1": row["event"]}
    assert inv.context["scene"]["heard_speech"][0]["text"] == text
    assert "private memory of Red" not in json.dumps(inv.context)
    assert row["event"] not in json.dumps(inv.context)
    other = t.invite("Absent", g.seats["Absent"].view())
    assert not other.links and text not in json.dumps(other.context)
    assert row["world"] == g.clock().seconds
    assert duration(text) == 4 and len(text.split()) * 60 / 160 == 15
    assert g.clock().conversation_until == row["world"] + 12
    for i in range(1, 49):
        g.runner.run_once(g.clock().next_due)
        assert g.clock().seconds == row["world"] + i // 4
    assert g.clock().conversation_until == 0
    assert g.sim.replay(g.branch).state_hash == g.state().state_hash


def test_refuse_durable_service(monkeypatch, tmp_path):
    monkeypatch.setenv("DATABASE_URL", "must-not-connect")
    with pytest.raises(ValueError, match="reference"):
        Table(tmp_path, "house", tmp_path)


def test_same_actor_can_speak_between_steps_and_keep_the_selected_route(table, tmp_path):
    g = table
    trial = Trial(g, {k: ["a", "b"] for k in [*g.seats, "DM"]}, set(), tmp_path)

    def observe():
        deadline = time.monotonic() + 4
        while not g.ready("Red"):
            assert time.monotonic() < deadline
            time.sleep(0.02)
        return g.seats["Red"].view()

    v = observe()
    trial.apply(
        "Red", trial.invite("Red", v), dict(action="move", direction="west", steps=2), "walk"
    )
    inv = trial.invite("Red", observe())
    assert inv.context["walking"] == ["west", 1]
    inv.turn = Turn(speaker="Red")
    trial.apply("Red", inv, dict(action="say", text="Still walking.", unfinished=True), "voice")
    assert trial.mem["Red"].fragment.spoken == "Still walking."
    for _ in range(16):
        if not g.recovering("Red"):
            break
        g.runner.run_once(g.clock().next_due)
    trial.step("Red", observe())
    observe()
    assert not trial.mem["Red"].walk
    assert g.seats["Red"].confirmed == trial.events
    rows = [json.loads(x) for x in (tmp_path / "ledger.jsonl").read_text().splitlines()]
    actions = [x for x in rows if x["kind"] == "action"]
    assert [x["call"] for x in actions] == ["walk", "voice", "walk"]
    assert actions[1]["walking"] and actions[2]["origin"] == [-1, 0]
    assert g.sim.replay(g.branch).state_hash == g.state().state_hash
