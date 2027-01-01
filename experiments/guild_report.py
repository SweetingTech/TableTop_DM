"""Audit a private continuous game from committed events. Never reads private minds."""

from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path
from statistics import mean
from typing import Any

from domains.tabletop.continuity import Body, Intent
from experiments.guild_timeline import playback

Data = dict[str, Any]


def load(path: Path) -> list[Data]:
    return [json.loads(line) for line in path.read_text("utf8").splitlines()]


def parallel_time(actions: list[Data], intervals: list[tuple[int, int, str]], end: int) -> int:
    """Actor-seconds with two or more ongoing jobs, including scheduled speech."""
    active: Counter[tuple[str, int]] = Counter()
    for a, b, name in intervals:
        active.update((name, t) for t in range(a, b))
    bodies: dict[str, Body] = {}
    last: dict[str, int] = {}

    def advance(n: str, now: int) -> None:
        for t in range(last.get(n, now), now):
            active[n, t] += sum(not j.paused for j in bodies[n].current(t).values())
        last[n] = now

    for r in actions:
        if "kind" in r["fields"]:
            n, t = r["actor"], r["world"]
            advance(n, t)
            bodies[n] = bodies.get(n, Body()).change(t, Intent.model_validate(r["fields"]))
    for n in bodies:
        advance(n, end)
    return sum(v > 1 for v in active.values())


def report(rows: list[Data]) -> Data:
    group: dict[str, list[Data]] = defaultdict(list)
    for event in rows:
        group[event["kind"]].append(event)
    (start,) = group["start"]
    (close,) = group["close"]
    (check,) = group["verified"]
    actions = group["action"]
    events = {r["event"]: r for r in actions}
    if (
        not check["replay"]
        or not check["checkpoint"]
        or check["confirmed"] != len(actions)
        or len(events) != len(actions)
        or len({r["operation"] for r in actions}) != len(actions)
    ):
        raise ValueError("unverified, missing or duplicate effects")
    heard: dict[tuple[str, str], int] = {}
    pending = {}
    preparation = {}
    delays = []
    departures = []
    errors = []
    for row in rows:
        if row["kind"] == "preparing":
            pending[row["actor"]] = row["world"]
        if row["kind"] == "proposal" and row["actor"] in pending:
            preparation[row["call"]] = pending.pop(row["actor"])
        if row["kind"] == "action" and "due" in row and row["world"] < row["due"]:
            errors.append(row["event"])
        if row["kind"] == "received":
            source = events[row["source"]]
            if row["actor"] not in source["perceived"] or row["world"] < source["world"]:
                errors.append(row["source"])
            if "text" in row:
                if row["text"] != source["fields"]["text"]:
                    errors.append(row["source"])
                heard.setdefault((row["actor"], row["source"]), row["world"])
        if row["kind"] == "began" and row.get("reply"):
            when = heard.get((row["actor"], row["reply"]))
            if when is None or preparation[row["call"]] < when:
                errors.append(row["reply"])
            else:
                delays.append(preparation[row["call"]] - when)
                departures.append(row["world"] - preparation[row["call"]])
    if errors:
        raise ValueError("unverified perception or reply")
    calls = group["call"]
    per = {}
    for n in start["routes"]:
        c = [x for x in calls if x["role"] == n]
        if any(x["model"] != start["routes"][n][x["tier"]] for x in c):
            raise ValueError("unexpected model route")
        per[n] = dict(
            calls=len(c),
            input=sum(x.get("input") or 0 for x in c),
            output=sum(x.get("output") or 0 for x in c),
            cost=sum(x.get("cost") or 0 for x in c),
            unknown=sum(x.get("cost") is None for x in c),
            latency=mean(x["elapsed"] for x in c) if c else None,
            fallback=sum(x["tier"] for x in c),
            turns=sum(x["actor"] == n for x in group["began"]),
        )
    real = close["elapsed"]
    elapsed = close["world"] - start["world"]
    cost = sum(x["cost"] for x in per.values())
    starts = {x["sequence"]: x for x in group["began"]}
    words = [x for x in actions if "sequence" in x]
    speech = defaultdict(list)
    for r in words:
        speech[r["sequence"]].append(r)
    steps = [x for x in actions if "dx" in x["fields"]]
    questions = {x["event"] for x in words if "?" in x["fields"]["text"]}
    linked = {x["reply"] for x in words if x.get("reply")}
    completed = {x["sequence"]: x["world"] for x in group["finished"] if "sequence" in x}
    intervals = []
    active_seconds: Counter[str] = Counter()
    for seq, x in starts.items():
        # Exclude voices with no receipts. Never count an indefinitely blocked mouth
        # or abandoned tail as seconds of speech after its last released fragment.
        if not speech[seq]:
            continue
        end = speech[seq][-1]["world"]
        scheduled = x.get("start", x["world"])
        on = scheduled
        for y in rows:
            if y.get("sequence") != seq or y["world"] > end:
                continue
            if y["kind"] == "paused" and on is not None:
                if y["world"] > on:
                    intervals.append((on, y["world"], x["actor"]))
                    active_seconds[seq] += y["world"] - on
                on = None
            if y["kind"] == "resumed" and on is None:
                on = max(scheduled, y["world"])
        if on is not None and end > on:
            intervals.append((on, end, x["actor"]))
            active_seconds[seq] += end - on
    busy = Counter(i for a, b, _ in intervals for i in range(a, b))
    overlap = sum(v > 1 for v in busy.values())
    reply_starts = [x for x in starts.values() if x["reply"] and speech[x["sequence"]]]
    reply_deltas = [
        x.get("start", x["world"]) - completed[events[x["reply"]]["sequence"]]
        for x in reply_starts
        if events[x["reply"]]["sequence"] in completed
    ]
    return dict(
        scenario=start["scenario"],
        world=elapsed,
        wall=real,
        throughput=elapsed / real,
        accepted=len(actions),
        replay=True,
        duplicate_effects=0,
        perception_audit_errors=len(errors),
        speeches=sum(bool(v) for v in speech.values()),
        unreleased=sum(not v for v in speech.values()),
        fragments=len(words),
        completed_speeches=len(completed),
        speech_seconds=[
            end - starts[seq].get("start", starts[seq]["world"]) for seq, end in completed.items()
        ],
        active_speech_seconds=[active_seconds[seq] for seq in completed],
        concurrent_actor_seconds=parallel_time(actions, intervals, close["world"]),
        response_vs_source_end=reply_deltas,
        preparation_after_hearing=delays,
        preparation_to_start=departures,
        audible_responses=len(reply_starts),
        response_gaps=[
            x.get("start", x["world"]) - events[x["reply"]]["world"] for x in reply_starts
        ],
        preparation=[x["world"] for x in group["preparing"]],
        overlap_seconds=overlap,
        interruptions=sum(x["interrupt"] for x in starts.values()),
        pauses=len(group["paused"]),
        resumes=len(group["resumed"]),
        silence=len(group["silence"]),
        physical=Counter(x["fields"]["kind"] for x in actions if "kind" in x["fields"]),
        steps=len(steps),
        concurrent_steps=sum(busy[x["world"]] > 0 for x in steps),
        own_concurrent_steps=sum(
            any(n == x["actor"] and a <= x["world"] < b for a, b, n in intervals) for x in steps
        ),
        completed=Counter(x["activity"] for x in group["finished"]),
        abandoned=len(group["abandoned"]),
        deferred=len(group["deferred"]),
        cancelled=sum(x["fields"].get("op") == "cancel" for x in actions),
        ended=sum(x["fields"].get("op") == "finish" for x in actions),
        discarded=len(group["discarded"]),
        discard_reasons=Counter(x["reason"] for x in group["discarded"]),
        repeated_rejections=sum(bool(x.get("repeated")) for x in group["discarded"]),
        partially_accepted=len(
            {x["call"] for x in group["discarded"] if "call" in x}
            & {x["call"] for x in actions if "call" in x}
        ),
        reconsiderations=len(group["reconsider"]),
        decisions_about_thoughts=Counter(x["decision"] for x in group["assessment"]),
        thought_ages=[x["age"] for x in group["assessment"]],
        masked=len(group["masked"]),
        missing_receipts=sum(map(len, check.get("undelivered", {}).values())),
        peak_requests=close.get("peak_requests"),
        attention_actor_seconds=Counter(
            v for r in group["tick"] for v in r.get("attention", {}).values()
        ),
        open_requests=close.get("outstanding", []),
        late=len(group["expired"]),
        answered_by_link=len(questions & linked),
        no_explicit_link=len(questions - linked),
        settled=len(group["settled"]),
        linked=len(linked),
        bond=len(group["bond"]),
        calls=len(calls),
        call_phases=Counter(x.get("phase", "decision") for x in calls),
        provider_wait_seconds=sum(x["seconds"] for x in group["provider_wait"]),
        cost=cost,
        cost_per_simulated_hour=cost * 3600 / elapsed,
        per_role=per,
        status=Counter(x["status"] for x in calls),
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("log", type=Path)
    parser.add_argument("--observer")
    parser.add_argument("--speed", type=float, default=1)
    args = parser.parse_args()
    rows = load(args.log)
    if args.observer:
        for row in playback(rows, args.speed, args.observer):
            print(json.dumps(row))
    else:
        print(json.dumps(report(rows), indent=2))


if __name__ == "__main__":
    main()
