# Why 170 decisions went stale

## What the two saved runs establish

The [previous comparison](2026-12-23-commitments.md) counted 170 discarded
choices on the final build. The host counted each decision once, even if
it rechecked a changed turn. I compared the private counters for the
156-entry baseline and the 154-entry run. Both games ended safely.

| Counter | Baseline | Previous build |
| --- | ---: | ---: |
| Decisions entering the submission path | 304 | 311 |
| Speech choices | 73 | 48 |
| Stale speech | 33 | 20 |
| Other choices | 231 | 263 |
| Other stale choices | 125 | 150 |
| Share of other choices discarded | 54.1% | 57.0% |
| All stale choices | 158 | 170 |
| Dedicated speech windows | 46 | 44 |
| Delivered player lines | 36 | 27 |
| Delivered fraction of speech choices | 49.3% | 56.3% |

The older denominator uses the count of interaction-wait samples, one
per decision reaching the submission reservation. Physical choices
increased by 32. Of those decisions, 25 more went stale. Speech accounted
for 13 fewer discarded decisions, giving a net rise of 12. The physical
refusal rate also rose. The saves do not identify the action or reason
for each of the 150. We cannot tell how many were avoidable.

The host offered almost as many dedicated exchanges. The previous build
reserved everyone's overlapping audience as soon as an ordinary menu
contained speech. On 191 occasions a different menu lost its speech option.
This counts lost opportunities. It cannot establish what the players
would have said. The players chose speech 25 fewer times and delivered
nine fewer lines despite a higher delivery rate.

## Controlled checks

I loaded the decision and conversation code from `f14a9c5` and `0d32b7d`
with the same small private views. The older movement check compared the
whole scene, including rolling experiences. In the test a companion four
squares east moved another square east while the player wanted to walk
north. The old build discarded the step. The new build retained the
direction and submitted only on a fresh turn. Both builds rejected a
lost action, a new warning, a nearby move, danger or a changed handoff.

With six concurrent ordinary menus for the same audience, one initially
had speech available under the prior reservation rule. All six had the
option under the new rule. Dedicated replies still get the floor.
Overlapping broadcasts still serialize and require fresh observations.
These are controlled fixtures. The live run used real providers.

See the [regression cases](../../../tests/unit/kernel/test_lantern_freshness.py)
and the [host counter guide](../../LAST_LANTERN.md).

## First watched run on `0d32b7d`

Six players volunteered. Nera scouted the roadblock at frame 36.
Torren negotiated passage at 46 with a 9 against 8. All six were in
range when Elara left the causeway at 81. Vesper invited Lark and Nera
to walk together at 87. Nera agreed at 88. Elara arrived at 102 with
Nera and Vesper within one step. A volunteer stayed in range throughout
the 38.8-second final leg.

| First failed check | Single step | Route | Other work | Speech |
| --- | ---: | ---: | ---: | ---: |
| Conversation changed | 24 | 16 | 10 | 11 |
| Possible handoff changed | 13 | 4 | 3 | 8 |
| Escort observation changed | 17 | 9 | 0 | 2 |
| Local evidence changed | 9 | 0 | 0 | 0 |
| Audience changed | 0 | 0 | 0 | 13 |
| Second turn change during dispatch | 1 | 0 | 1 | 0 |
| **Discarded / attempted** | **64/98** | **29/73** | **14/30** | **34/70** |

We can account for all 141 discarded choices. Conversation was the most
frequent reason. One broadcast can invalidate multiple players' earlier
views. The observation window can also change as older speech drops out.
The host recovered six independent steps that would have failed the old
full-scene comparison. The 141 total also reflects fewer physical attempts.
Of 201 physical choices 107 went stale (53.2%). Of 70 speech choices, 35
reached the ledger, 34 became stale and one repeated an earlier line.
Players chose speech on 26 of 108 ordinary menus offering it.

The session ended safely after 290.81 seconds. Elara arrived in 171.80
seconds, earlier than the previous 194.06. The party used the full
90-second gathering window. Serev remained at the crossing and Nera
left the quay after reaching it. Four others stayed with Elara. Serev
spoke as if he had arrived. Torren had also repeated a DM control label
during the crossing. The original 143 entries are preserved unchanged.

## Adjustments for the second run

The scheduler averaged 258 ms of ready-seat delay during the first run.
An idle host could wait a full 250 ms even for a 50 ms reply deadline.
Build `999be4c` caps its wait at the next eligible deadline without advancing
controller cooldowns or changing world time. The model sees the player's
distance from a visible traveller after arrival. It can still stay, leave
or join the gathering. A DM-only control appears in instructions only when
it is offered. A leaked `STAND_DOWN` in generated speech is invalid. The
ordinary words “stand down” remain available.

## Second watched run on `999be4c`

Torren chose evasion at frame 64 and rolled 19, total 20 against 10.
Lark and Torren exchanged lines at 85 and 87. The event-time grants
confirm they could hear each other. Lark joined at 91. Three volunteers
asked Elara to wait (76, 100, 102). All six were in reach at departure
(110). A volunteer stayed within two steps throughout the 29.6-second
final leg. Lark was beside Elara at arrival (124). Five ended within one
step. Serev finished four steps away. Serev used five local decisions
and recovered without an operator. No seat had an outstanding error.

Of 260 physical choices, 125 went stale. The first failed check was a
conversation change for 71, coverage for 19, escort state for 19 and
the local scene for 16. Of 79 speech choices, 28 reached the ledger, one
repeated and 50 went stale (23 audience, 18 conversation, 7 coverage,
2 escort). The 175 total exceeded the previous 170 even though a smaller
fraction went stale. The session took longer. Mean interaction wait rose
from 326 ms on the first run to 487 ms. Mean time from a model decision
to dispatch rose from 313 to 534 ms.

Player statements were sometimes wrong. At 132 Lark described everyone
as together. Several players were away and Vesper, whom Lark addressed,
had no direct grant for the text. At 152 Serev spoke to Cinder and only
Serev received the line. At 172 and 174 Vesper and Nera both heard their
exchange. An entry in the spectator feed does not imply everyone heard it.

## Testing for unnecessary blocking

In `999be4c` an outdated speech draft could reserve the listeners during
the entire observation request. Even a refusal advanced the reservation
counter and triggered more reads. I repeated one controlled check with a
300 ms private read on both builds. The listener waited 313 ms on the
second build and entered during the read on `e0aa889` (below timer
resolution). Both hosts discarded the draft after seeing the warning.
Only the earlier build marked the listener's resources changed. The
regression uses synchronization events instead of a latency threshold.

The last build also supplies distances for visible companions at the
gathering. It makes no claim about unseen companions. Each speaker
still chooses what to say. No extra player action or hearing grant is
created by this information.

## Final watched run on `e0aa889`

| Measurement | Previous | First | Second | Final |
| --- | ---: | ---: | ---: | ---: |
| Stale / dispatch attempts | 170/311 | 141/271 | 175/339 | 158/311 |
| Stale percentage | 54.7% | 52.0% | 51.6% | 50.8% |
| Stale physical choices / attempts | 150/263 | 107/201 | 125/260 | 125/244 |
| Stale speech / speech choices | 20/48 | 34/70 | 50/79 | 33/70 |
| Delivered player lines | 27 | 35 | 28 | 33 |
| Lines heard by another player | 26 | 34 | 26 | 31 |
| Other player listeners summed across lines | 100 | 102 | 68 | 98 |
| Ledger entries | 154 | 143 | 176 | 166 |
| Ready seat to worker | 216 ms | 258 ms | 274 ms | 242 ms |
| Observation | 375 ms | 376 ms | 489 ms | 398 ms |
| Player model | 1,406 ms | 1,498 ms | 1,445 ms | 1,873 ms |
| Interaction wait | 264 ms | 326 ms | 487 ms | 209 ms |
| Model choice to dispatch | 266 ms | 313 ms | 534 ms | 399 ms |
| Arrival in active time | 194.06 s | 171.80 s | 205.58 s | 188.27 s |
| Total active time | 270.61 s | 290.81 s | 317.56 s | 298.89 s |

The final host discarded 64 of 87 steps, 53 of 132 routes, 8 of 25
other actions and 33 of 67 speech dispatch attempts. Of the 125 physical
refusals, 67 followed a conversation change, 21 a local change, 20 a
changed escort state, 13 a possible handoff and four a second turn change.
Of the 33 speech refusals, 16 followed conversation changes, eight
audience changes, five coverage changes and four escort changes.
Six accepted independent steps survived the narrower movement check.

Players chose to speak on 30 of 107 ordinary menus with speech available.
The host offered 46 dedicated turns. Across all 70 speech choices,
three encountered a pending observation before dispatch. The remaining
67 produced 33 delivered lines, 33 stale drafts and one repetition.
There were zero ordinary retries, 14 projection waits and five projection
rechecks. The two provider failures in dedicated exchanges are separate.
All 316 usable model selections including the DM were hosted.

At the same 311 dispatch attempts, the final run discarded 25 fewer
physical decisions and 13 more speech drafts. Players delivered 22% more
lines, about 6.6 per active minute versus 6.0. A smaller fraction of
speech choices made it through. The results support more opportunity to
talk. They do not establish more reliable delivery of each draft.

The 122 private checks outside the queue caught 81 refusals. These 81
still count as stale and contribute zero queue wait. The mean time to
dispatch includes the advance read when needed. The timing rows are
means with different sample sizes. They overlap and cannot be summed.
The final party reached safety 5.8 seconds earlier, then used the full
90-second gathering period. Total play lasted 28.28 seconds longer.
Different player choices, machine load and provider latency limit any
claim about speed. The blocked-read test isolates the scheduling fix.

### What actually happened

- The same six volunteered by frame 36. Torren, Serev and Nera took
  protective positions at 13, 19 and 26. Torren failed negotiation at 62
  with 5 against 10. Nera chose evasion at 66, rolling 12 for a total of
  14 against 10. The party secured passage.
- Lark invited companions at 67. Serev heard the invitation and replied
  at 72. Cinder asked about waiting at 115 and heard Nera's answer at
  117. Vesper's earlier line to Cinder at 14 and Torren's invitation to
  Cinder at 159 did not reach Cinder. These checks use direct, unmasked
  event-time text grants. They establish access, not a model's reasoning.
- All six were within two steps immediately before departure at 98.
  At least one volunteer stayed in range throughout the 30.8-second
  final leg. Lark said Elara was waiting at the quay at 111. She was
  one step short until 112. The committed arrival is authoritative.
- Five finished on Elara's tile. Cinder reached the quay and later
  left, finishing four steps away. The six never gathered within one
  step there simultaneously. The session ended naturally at 166.
  Of 13 commitments, eight executed directly and two were reselected.
  Nera chose to wait, Serev changed plans and Lark's route expired at
  a leg change.

### Reproduction and verification

Use [the princess escort](../../LAST_LANTERN.md#the-princess-escort)
and the [previous model assignments](2026-12-23-commitments.md#verification-and-reproduction).
Each comparison used a fresh, empty PostgreSQL database, 39 migrations,
the Windows API, world and projection workers, and the expanded TTDM map.
The isolated process redirected the internal loopback port to its own
server. Each table prepared its characters independently. Initial positions,
six names, primary and alternate routes matched. OpenRouter came first
with Gemma 3 4B as the local fallback. No player choices were supplied.

The final startup stopped on an HTTP 500 before the first committed
entry. Four previous completed servers held 68 database connections at
one sample. I stopped the oldest two after confirming their saved endings
and replays, checked that the new scene had zero entries, and resumed
the same table. The error did not recur. Its cause remains unconfirmed.
Active times exclude the operator pause. No further intervention occurred.

The [local checks](../../TESTING.md#portable-last-lantern) passed on the
final code. The fast gate ran 1,220 Python tests and 104 frontend tests,
plus lint, formatting and production build. The three opt-in skips ran
with warm Gemma in the overlapping 230 focused checks. Mypy covered 229
files. The 14 PostgreSQL tests covered convoy, agent play, transaction
reuse, witnesses and conversation. The full integration suite and GitHub
Actions were skipped. No durable repository, worker or migration changed.

All three browser runs showed an updating feed and map without reported
page errors. I checked sequential unique replay IDs, every speaker and
entry text against the PostgreSQL scene, matching final rosters, and
reconciled private counters. Offline Chromium checked eight frames,
navigation and search in each local replay. Saves and raw replays remain
local.
