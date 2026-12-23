# Princess escort decisions at the quay

## What the earlier game recorded

The [previous report](2026-12-23-freshness.md) counted 70 speech choices.
Three were blocked on pending observations. Of the other 67, 33 lines
were delivered, one repeated and 33 went stale. These are first failures.
A draft can have more than one reason to reconsider.

| First failed check | Drafts | What the check protects |
| --- | ---: | --- |
| Conversation | 16 | The speaker's masked speech history changed. |
| Audience | 8 | A listener, status, position or audibility changed. |
| Coverage | 5 | The companions within escort range changed. |
| Escort | 4 | The observed state of the job changed. |

I reconstructed rolling windows from the prior six players' validated
observations in event-time order. The peer keeps the latest 80 observations
of all kinds, then takes up to 16 speech entries. A movement can expel
the oldest line without adding a new one. The old speech check rejected
that difference. In the reconstruction, a move shortened the speech
window while leaving its latest occurrence unchanged 10 times for Torren,
eight for Vesper, five for Lark, four each for Cinder and Nera and twice
for Serev. Those are observer transitions, not submitted drafts. The
earlier save lacks paired draft snapshots. It cannot identify which of
the 16 conversation refusals were expiration alone or how many drafts
were safe to keep.

I matched accepted spatial commands to character proposal receipts by
world, branch, run, actor, body and idempotency key. The replay frames
below refer to the earlier 166-entry game.

| Player | Quay arrival | Recorded trip to Tide Stair | Return toward the quay |
| --- | ---: | --- | --- |
| Lark | 113 | 137, 140, 142, 143, 144 | 147, 150, 152, 154, 156 |
| Cinder | 136 | 151, 153, 155, 157, 158 | 161 |

Both took the same route. Each outward receipt named Tide Stair. Cinder
spent about 33 seconds at the quay and ended four steps away. The
receipts establish the destination. They cannot tell us why the player
chose it or which subsequent steps required new model decisions.

## What the host changed

- A quiet menu previously replaced the escort guide with travel advice.
  The safe-stage goal also overwrote the invitation to wait. At the quay,
  every available route led elsewhere. A new route to Tide Stair bypassed
  the old check for revisiting known places. The new guide keeps the goal
  visible and treats staying as a normal choice.
- A hosted player can reconsider a trip that leaves a completed gathering.
  The check is local to that player. It compares the origin, leg and actual
  target across observations, even when a route key changes. Waiting,
  speaking or switching destinations cannot confirm the old trip. A
  confirmed trip can keep going. The game never assigns a destination.
- A private observation revision distinguishes the latest occurrence
  from a repetition of the same words. Only a retained suffix with that
  same occurrence qualifies for history expiry. The host still checks
  danger, audience, handoff, action availability and the current turn.
  A stale draft leaves a chance to reconsider with current evidence.
  No uncommitted sentence is sent as a reply.
- A new warning can interrupt the next automatic step or a spoken plan.
  The player can keep going. A player who saw the ending remembers it
  without gaining knowledge of anyone's current position.

The [regression cases](../../../tests/unit/kernel/test_lantern_decisions.py)
exercise these decisions from controlled views. The [peer tests](../../../tests/integration/test_agent_play.py)
check the revision across observers and application restart. Live
choices come from the configured providers.

## What happened on the watched table

| Measure | Previous | This run |
| --- | ---: | ---: |
| Committed entries | 166 | 165 |
| Speech choices | 70 | 66 |
| Stale drafts per choice | 33 (47.1%) | 25 (37.9%) |
| Stale drafts per dispatch | 33/67 | 25/65 |
| Blocked repeats | 1 | 7 |
| Speech waiting on a projection before dispatch | 3 | 1 |
| Player lines delivered | 33 | 33 |
| Lines with at least one other player granted the text | 31 | 31 |
| Other player recipients summed across those lines | 98 | 91 |
| Commitments carried out | 10/13 | 14/16 |
| All stale decisions per dispatch attempt | 158/311 | 160/319 |
| Players within one step of Elara at the end | 5 | 5 |

The 25 stale drafts had 13 conversation, nine audience, one coverage
and two escort refusals. The 135 other refusals included 72 steps,
47 routes and 16 job actions. Of the 33 delivered lines, 21 survived
turn changes. The host offered 22 fresh chances after an interruption.
Four produced a new delivered line and six led to a different choice.
The rest cannot be assigned to unique earlier drafts. Offers can be
interrupted again or fail at the provider. No line was sent solely
because one of the oldest lines expired. Three routes and one step
survived that specific change. The controlled tests cover speech expiry.
The live difference cannot be attributed to that fix alone.

Players chose speech on 19 of 109 mixed menus, down from 30 of 107.
There were 56 dedicated offers, five passes and four provider failures
in dedicated exchanges. All 345 usable selections including the DM
were hosted. Nera and Vesper each switched once. There were no ordinary
retries, 13 projection waits and three projection rechecks. The host
rechecked 16 automatic journeys and one proposed departure from a
completed gathering. No departure was confirmed. The counters do not
identify the player who considered leaving.

### Group decisions and grounding

- Torren, Serev, Nera and Cinder volunteered. Lark spoke about joining
  at frame 36. Only the four formal volunteers acquired that role.
  Torren rolled a 3 for evasion at 69, total 4 against 10. Nera rolled
  14 against 10 for negotiation at 72. She gained safe passage.
- All six were within two steps immediately before Elara left at 108.
  When she stepped forward at 122, Lark and Vesper were nearby, but no
  formal volunteer was within two steps until Torren moved at 124,
  2.5 seconds later. Lark and Vesper arrived first. They were beside
  Elara at 127. Torren came back within two steps at 128, 0.2 seconds
  after arrival. The prior game kept uninterrupted volunteer coverage.
- Cinder proposed going to the quay at 131. Nera heard him and addressed
  him at 133. Cinder received her line. They both took the route.
  Cinder stayed one step from Elara from 151 to the end. The receipt
  for each of his last four steps named Wardens' Quay.
- Serev took two steps targeting the quay at 137 and 141. He proposed
  meeting there at 140. Frames 144 and 150 were individual northward
  steps with no named journey. At 160 and 161 he took a route to East
  Causeway. He ended five steps from Elara. He never reached the final
  gathering, so the departure check did not apply. His spoken suggestion
  was not a typed commitment. His only tracked commitment was to East
  Causeway. Thirteen commitments executed directly and one was reselected.
  Torren changed plans once and Lark chose to wait once.
- Nera's line at 155 implied everyone had gathered. Serev was seven steps
  from Elara. At 88 Vesper addressed Lark without Lark receiving a direct
  text grant. The witness counts exclude speakers and partial perceptions.
  Neither a spoken claim nor an intended listener proves a world fact.

### Timing

| Measurement | Previous | This run |
| --- | ---: | ---: |
| Mean scheduler delay | 242 ms | 257 ms |
| Mean observation | 398 ms | 397 ms |
| Mean interaction wait | 209 ms | 197 ms |
| Mean dispatch | 399 ms | 381 ms |
| Mean model call | 1,873 ms | 1,564 ms |
| Arrival | 188.27 s | 192.92 s |
| Closing remarks | 20.27 s | 38.31 s |
| Total active session | 298.89 s | 321.56 s |

Both games used the full 90-second gathering allowance. Closing accounted
for 18.05 of the extra 22.67 seconds. The live counters showed no repeats
at the start of closing and seven by the end. These were rejected drafts,
not seven extra spoken lines. The counters cannot isolate their cost.
Delivered player dialogue fell from 6.6 to 6.2 lines per active minute.
These overlapping operation timings have different sample sizes. One
unscripted run shows fewer stale speech choices, similar observation time
and a longer ending. It does not establish a speed improvement or a
solution to group cohesion.

## Reproduction and checks

I ran [the princess escort](../../LAST_LANTERN.md#the-princess-escort)
once on `8211baf` in a fresh PostgreSQL database with the Windows API,
world and projection workers. The [six players and model assignments](2026-12-23-commitments.md#verification-and-reproduction)
matched the earlier run. Each new table rolls its own characters. OpenRouter
was first, with a second hosted choice and Gemma 3 4B available locally.
The operator started play and expanded the map. No one supplied a player
choice or advanced the story manually.

The [local gates](../../TESTING.md#portable-last-lantern) passed. The fast
suite ran 1,252 Python tests and 104 frontend tests plus lint, formatting
and production build. The 262 overlapping focused tests included the
three opt-in skips from the fast suite with a warm local model. Mypy
checked 229 files. Fourteen PostgreSQL tests covered convoy, agent play
including restart, transaction reuse, witnesses and conversation.
I skipped the full integration suite because no durable repository,
worker or migration changed. GitHub Actions were left out under the
local verification plan.

The expanded browser feed and map reached 165 entries without page
errors. Every sequential replay ID was unique. All speakers and texts
matched the saved scene and both final rosters agreed. I reconciled
the private speech, commitment and dispatch counts and tested eight
frames, navigation and roll search in an offline browser. The raw
transcript and replay remain local.
