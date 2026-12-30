# Who needs to hear the line?

30 December 2026 · Last Lantern · Scenario Lab and Princess Escort

## Where the extra refusals came from

The [first escort](fair-79.md) lost 5 of 57 selected speech actions (8.8%).
The [Gemini comparison](models-80.md) lost 21 of 54 (38.9%).
The speech checks were identical. The two games reached different situations.

| First failed check | First escort | Gemini comparison | Difference |
| --- | ---: | ---: | ---: |
| Audience | 0 | 11 | +11 |
| Guard coverage | 3 | 5 | +2 |
| Escort state | 1 | 2 | +1 |
| Speaking range | 0 | 2 | +2 |
| Arrival | 0 | 1 | +1 |
| Changed conversation | 1 | 0 | −1 |
| Total | 5 | 21 | +16 |

Six of the eleven audience failures happened after a step. Each involved
an unidentified presence. The older records did not distinguish a lost
listener from an expanded resource reservation on ordinary speech. Cinder
had zero stale choices in the Gemini comparison. Serev also used Gemini
as a backup. These games cannot isolate a model effect.

The controller compared the whole potential audience. In a controlled
case Lark picked a public line for Torren. A different silhouette appeared
while Torren stayed in range. The old code rejected the words after a
confirmed step and again in a separate stationary test before submission.
Rechecking the intended listener preserved both opportunities. The test
also changes the listener on a final retry and expects rejection.

## What changed

An activity player chooses how much change is acceptable in a single
response. They can require the same crowd, accept changes among known
companions, or permit passersby. Private asides and replies tied to a
question retain their stricter checks. An open group still needs a known
companion in clear range. A named call requires that same identity.
The game never connects two anonymous observations. Danger, tactical
handoffs, lost control and actual hearing remain separate checks.

The host records a successful use of the new check only after the
speech action commits. Ordinary audience failures now distinguish a
scene change, an unreachable listener and a new required reservation.
No extra inference, observation, sleep or floor reservation was added.
No character, route, line or outcome is supplied by this change.

## Live results

All five runs ended with Elara safe and the six gathered. Each used
unscripted player choices. The first two rows are earlier comparisons.
The next three include both intermediate candidates and the final code.

| Run | Stale / chosen | Delivered | Walking | Two-way links | Moving replies | Gathered | End |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Before Gemini | 5/57 (8.8%) | 19 | 3 | 6 | 0 | 185.2 s | 260.2 s |
| Gemini reference | 21/54 (38.9%) | 16 | 3 | 4 | 1 | 199.7 s | 242.8 s |
| Listener check alone | 15/47 (31.9%) | 13 | 0 | 6 | 0 | 180.2 s | 217.1 s |
| Single audience choice | 8/38 (21.1%) | 16 | 4 | 7 | 2 | 203.4 s | 246.8 s |
| With proximity recheck | 13/53 (24.5%) | 17 | 5 | 7 | 3 | 194.2 s | 262.6 s |

In the second candidate both halves of an exchange happened while
moving. Nera stepped at 70 and asked Serev to take the opposite side
at 71. He moved at 76 and answered that occurrence at 78. Each heard
the other. He offered to meet Nera at a place he had just reached.
A real response can still be unhelpful.

In the final game all six volunteered. Torren answered Elara's invitation
while walking at 26. Nera called to Elara at 35. The audience changed
and the new check kept that line. Elara actually heard it. Lark replied
to Torren on the move at 56. Vesper promised protection at 67 and the
guard action was recorded at 68. Lark negotiated passage at 72 and
Elara arrived at the quay at 87. All 113 entries and 122 hearing
records matched the served game. The two intermediate replays also
matched, with 104 and 114 entries.

The final 53 choices included 17 committed lines, 20 lost speaking turns,
three repeats and 13 stale lines. Six stale lines involved the escort
state, two involved guard coverage, two lost the intended listener,
one involved a changed crowd, one arrived at the destination and one
exhausted a turn retry. One public line passed the crowd check but
failed the job check. Only one committed line used the new audience
exception. We cannot credit it with all eight fewer stale choices.

There was a second source of loss. Of 23 combined movement and speech
proposals, 12 reached the speech queue. Seven failed local scene checks,
three saw a changed conversation and one lost coverage before queueing.
Four queued remarks committed. A separate background draft accounted for
the fifth moving line. Counting only the stale percentage misses both
the movement losses and contention for the speaking turn.

## Speed and reliability

Mean observation time fell from 402 to 368 ms. Mean scheduler wait rose
from 273 to 282 ms and mean model time rose from 1.76 to 2.23 s.
Arrival took 141.2 s from the first entry, compared with 148.4 s. The
party gathered 5.5 s sooner. Closing took 68.4 s, compared with 43.1 s.
Serev had failed Tencent and Gemini attempts, then yielded the floor
twice after Glimmer took 12.7 and 12.1 s. Another Tencent request failed
after 14.9 s. A 10.7 s Glimmer response closed the game at 113.
The final session took 19.7 s longer. These are individual games and do
not establish a speed guarantee.

A local comparison with `4e075cb` alternated eight batches per version.
Each batch repeated three decisions 1,000 times each using the same
views for an unchanged audience, new danger and a step. All three
verdicts agreed. Median thread CPU time was about 102 and 104 µs per
decision respectively. This small check excludes inference, scheduling
and storage. On the separate changed-crowd case the older version
refused the line and the new one accepted it for submission.

| Lab sample | Usable choices | Proposed lines | Wins after earliest bid | Wins paired with steps |
| --- | ---: | ---: | ---: | ---: |
| Listener check | 134/144 | 106 | 17/24 | 1/24 |
| Single audience choice | 128/144 | 101 | 16/24 | 7/24 |
| Final comparison | 130/144 | 101 | 15/24 | 7/24 |

Gemini accounted for nine of the final 14 unusable lab decisions,
Qwen three, GLM one and DeepSeek one. Those validation failures are
separate from stale speech. The live game recorded 28 usable Gemini
responses in 33 attempts. The meter reported $0.0722 for 238 priced
hosted responses in that escort. It excludes lab calls and local power.

## How we checked

Each comparison used an isolated PostgreSQL database, 39 migrations,
an empty world and zero opening ledger events. The six were Nera,
Torren, Lark, Serev, Cinder and Vesper. The primary and secondary
model maps, including the DM, matched the Gemini reference. Gemini
2.5 Flash-Lite remained Cinder's primary and Serev's backup. Glimmer
remained the last local route. The default Step 76 path stayed available.

For each candidate a local Scenario Lab harness ran nine inn and nine
road rounds, with three beats each on seeds 1701, 1702 and 1703. Six
rotation rounds on seed 1701 covered all 36 player/model pairings.
The six players proposed their own actions concurrently. A winning
bid here is a lab result. It does not establish an in-game command,
movement receipt or hearing. The eighth trial observed the separate
live escort. We checked the saved trial hashes and canonical isolation.

For the live test we enabled `TTDM_LANTERN_RUNTIME=activities`, prepared
the [same roster](models-80.md), chose **Play the princess escort** and
expanded the board. No one selected player actions or wrote lines.
The replay check compared the ordered events, names, words, positions
and hearing lists with the authenticated host. A response counted as
linked only when its chosen source matched a line that the responder
heard and the source speaker received the response. A walking line
required a confirmed movement and speech receipt.

Reproduce the two-step failure locally with
`uv run pytest tests/unit/kernel/test_lantern_speech_continuity.py`.
The combined case changes a bystander as the speaker steps from three
tiles to two tiles from a stationary traveller. The intermediate predictor
rechecked the crowd without carrying over the player's consent. It
now adjusts only the expected proximity and reuses the original
speech checks. A real handoff, changed job, private remark, warning or
missing listener still interrupts the line.
