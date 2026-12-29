# Walking, speaking and turn speed during the Princess Escort

[Aggregate data](steps-76.json) · [Earlier three games](speech-75.md) · [Step checks](../../../kernel/lantern/step_checks.py) · [Regression tests](../../../tests/unit/kernel/test_lantern_step_checks.py)

## Where the 28 moves went

In the last game recorded in the earlier report, a player chose words
alongside a move 35 times. The host confirmed seven moves and could
then consider the associated speech. For the other 28, preflight or a fresh check after a turn
change refused the step before it could earn a receipt.
The counts do not establish 28 illegal moves or 28 rejected commands.
No per-choice snapshot of the old private observations survives.

| First check that stopped a movement with speech | Earlier game | New game |
| --- | ---: | ---: |
| Local scene | 13 | 6 |
| Escort state | 11 | 2 |
| Conversation | 3 | 4 |
| Protection around the traveller | 1 | 2 |
| Regrouping review | 0 | 2 |
| Waiting for an updated view | 0 | 1 |
| Total withheld before a line was queued | 28 | 17 |

The old check could drop a step when a companion walked alongside
the player. Health details appear or disappear at the edge of inspection
range. The travelling companion could therefore look like a changed
obstacle. A traveller moving one tile could also invalidate the entire
escort comparison even when the player was still catching up.
The new diagnostics split the six local changes into three involving
a party member and three other scene comparisons. Both escort changes
involved the waiting state. They do not establish that it was safe to
ignore any of the 17 remaining interruptions.

## What changed

The host already thinks for several players concurrently. Two techniques
fit that design. [Epic's parallel tasks and event observers](https://dev.epicgames.com/documentation/unreal-engine/behavior-tree-in-unreal-engine-overview?lang=en-US)
let one activity continue alongside another until a relevant change.
[Jeff Orkin's GDC presentation on planning](https://www.gamedevs.org/uploads/three-states-plan-ai-of-fear.pdf#page=5)
describes checking the preconditions of individual actions. Here the
model chooses the action, dialogue, audience permissions and whether to
listen. The host rechecks only the original proposed step and keeps
speech subject to a separate decision about delivery.

- A narrow second comparison can preserve a chosen step when a
  recognized companion walks alongside, or same-leg progress by a traveller the player
  is approaching. It runs only after a local-scene or escort refusal.
  The normal control, route, question, hearing, hazard and guard checks
  still apply. Only the current observation can authorize dispatch.
- A request to listen after stepping can wake the player during physical
  recovery. The player can speak or pass without waiting for the next
  physical turn. A busy conversational group cannot force a long wait.
- The reserving host selects a 250 ms controller interval on new Last
  Lantern model seats. The database showed six such seats. The physical
  recovery and combat rules still apply. Existing seats, ordinary A2A
  visitors and worker defaults are unchanged.

## Scenario Lab

Run `uv run python -m experiments.activity_lab` and the
[focused tests](../../TESTING.md#reproduce-the-activity-comparison).
For the comparison we ran the same three isolated rotations twice,
substituting the old `review_choice` from `04d0dcc` for one pass.
Both runs completed all three trials and verified unchanged canonical
state. Each condition has six players in each of three trials.

| Condition | Prior check retained | New check retained |
| --- | ---: | ---: |
| Companion crosses inspection threshold | 0/18 | 18/18 |
| Companion walks alongside | 0/18 | 18/18 |
| Traveller progresses along the same leg | 0/18 | 18/18 |
| Occupied step, handoff, warning, changed stage, new guard, changed control | 0/108 | 0/108 |

Separately, the same six live players made 72 valid choices in the inn
and on the road after one provider retry. They chose speech on 30/36
inn choices and 28/36 road choices. Twelve of 20 proposed moves on
the road included a line. These are voluntary proposals in a probe.
Only the live game below measures delivery.

## Fresh live game

The same six cards and primary models played on a new isolated table
at `9024b14`. No operator selected an action, chose a speaker or
overrode a roll. The reference game is the final run at `1e5d30f` in
the earlier report. Both games ended with Elara safe.

| Measurement | Earlier game | New game |
| --- | ---: | ---: |
| Elapsed including closing scene | 298.67 s | 239.50 s |
| Player receipts per minute | 22.90 | 31.82 |
| Median time between receipts for the same player | 11.159 s | 6.144 s |
| Mean time waiting for the scheduler | 209.9 ms | 140.1 ms |
| Mean observation time | 400.3 ms | 310.4 ms |
| Mean model time | 2311.1 ms | 1685.3 ms |
| Moves that queued a chosen line | 7/35 | 15/32 |
| Walking lines delivered | 3 | 8 |
| All player lines clearly heard by another player | 23/23 | 30/30 |
| Stale speech among eligible choices | 12/36 | 28/59 |
| Repeated speech withheld | 1 | 1 |

Ten committed moves passed the new comparison after the previous
check refused them on those same observations. Three of the ten had
a proposed line. All ten involved companions. This game supplies no
live example of the traveller exception. The lab exercised that case.
Five explicit requests to listen used physical recovery. Four lines
were delivered after listening across all windows. They are tracked
separately from the eight walking lines.

The group assembled at the crossing. Torren and Lark failed negotiation
rolls and Torren failed evasion. Serev's distraction met the target of
eight. Elara reached safety and all six finished within one tile.
Serev did retrace two steps. Nera spoke seven times, Torren and Cinder
six each, Lark five, and Vesper and Serev three each.

| Player | Moves with words | Lines queued | Walking lines delivered | Stale speech / eligible choices |
| --- | ---: | ---: | ---: | ---: |
| Cinder | 3 | 1 | 1 | 3/9 |
| Lark | 14 | 4 | 1 | 3/9 |
| Nera | 9 | 6 | 4 | 12/19 |
| Serev | 2 | 1 | 0 | 3/6 |
| Torren | 2 | 2 | 1 | 5/11 |
| Vesper | 2 | 1 | 1 | 2/5 |

Lark accounted for ten of the 17 moves that never queued a line.
Nera accounted for 12 of the 28 stale speech choices, up from two of
ten choices in the comparison game. Serev lost a walking remark after
a conversation change and spoke once after listening. One game gives
too little evidence to attribute either result to a player's model or
personality.

Speech still expires. Of 59 choices eligible for speech, 30 reached
the ledger and one repeated a line. The 28 stale choices were nine
conversation changes, seven escort changes, five walking interruptions,
four guard changes, two audience changes and one further change during
revalidation. The five walking interruptions included two escort changes,
two audience changes and one conversation change. The other 17 proposals
in the first table never entered the walking queue. These are separate
counts. The faster game had a higher stale fraction, 47.5% versus 33.3%.
The changed pace and faster provider responses make a single replay
insufficient to attribute the full speed change to one setting.

All 142 replay frames and 190 hearing grants for 34 spoken events matched.
The saved replay passed desktop and mobile checks. Over 117 samples,
mean machine CPU was 23.07% and the game host averaged 2.36%. The
local provider meter recorded $0.0791 across 305 priced responses.
The isolated service stopped with the save checksum unchanged. The
private save, raw dialogue and replay are excluded from the repository.
