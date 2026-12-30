# Can an escort keep talking while it moves?

[Step 76 measurements](steps-76.md) · [Activity measurements](activities-77.json) · [Host configuration](../../OPERATIONS.md#last-lantern-host)

## Scope and rollout

The comparison pins Step 76 at `feef2a9`. The original live baseline was
recorded on `9024b14`, before the Step 76 report commit. Its saved world
and observations were left intact. The new host selects the activity path
only when starting a fresh Princess Escort with `TTDM_LANTERN_RUNTIME=activities`.
The activity path shares the kernel, physical checks and existing commands.
Other games and old saves keep the previous behavior.

The old rest check could miss a line heard while a decision was still in
flight. The new scheduler keeps an event-time signal until the seat's next
dispatch. It coalesces signals, respects model backoff and waits on worker
completion as well as deadlines. An overlapping audience gives priority to
a waiting discussion. Independent audiences can proceed at the same time.

When a choice is interrupted the controller can retain its purpose, listener
and subject without retaining a line to play back later. The next choice
can resume, defer, withdraw or change the subject. A reply needs the same
question occurrence and source. A speaker can also respond socially to a
statement. The model supplies any new words. Speech, movement and hearing
still require separate checks. No player action or outcome was prescribed.

## Scenario Lab

Each controlled condition uses Torren, Vesper, Lark, Serev, Cinder and Nera
with seeds 1, 2 and 3. Run
`uv run python -m experiments.activity_lab` for the deterministic controls.
The experiment checks isolated branches against their starting state.

- Across two dispatch intervals and three decision delays the activity path
  preserved 108/108 matching hearing signals and woke 0/108 unrelated seats.
  The Step 76 rest predicate matched 18/108. These counts measure a timing fixture with
  a grant at 1.2 seconds. Live dialogue losses are measured separately.
- All 18 original questions remained eligible after contact returned.
  None of the 18 replacement occurrences or 18 same-name substitutes qualified.
- 54/54 compatible movement changes remained valid. All 108 unsafe changes
  were refused.

The separate hosted comparison used the same primary models at a quiet inn
and on a quiet road with seeds 1701, 1702 and 1703. Each character saw two observations per seed. The second
included the other players' first proposals in stable order. There was one
retry per invalid output. The road also allowed a step east with optional
speech. The lab does not commit these proposals to the escort.

| Run | Inn valid | Inn with words | Road valid | Road with words | Steps with words / steps |
| --- | ---: | ---: | ---: | ---: | ---: |
| Step 76 | 36/36 | 30 | 36/36 | 28 | 12/20 |
| A · `4fe4959` | 32/36 | 24 | 36/36 | 23 | 9/20 |
| B · `a105564` | 35/36 | 28 | 35/36 | 26 | 7/12 |

In A all four failed inn choices were on the second observation. Repeating
the four contexts reproduced an attempt to answer a statement using the
question-only reply type. B offered that type only for pending questions,
allowed ordinary comments and kept optional words available during a step
even when another speaker was drafting. Lark at the inn and Serev on the road
still had one unusable choice each. These are distinct from silence or a
stale action. Hosted samples vary even when the supplied seed is fixed.

## Visible escort comparison

Each activity run used a fresh isolated world. The host checked the primary
and secondary assignments against the prior table. GLM, Muse Ember, Qwen,
Tencent, GPT-OSS and DeepSeek remained assigned to Torren, Vesper, Lark,
Serev, Cinder and Nera respectively. Muse Spark ran the DM with the same
fallback configuration and Gemma 3 4B available locally. There was no
mid-session intervention. The raw saves and transcripts remain local.

| Observation | Step 76 | A | B |
| --- | ---: | ---: | ---: |
| Elara | Safe | Taken | Safe |
| Seconds until close | 239.50 | 185.75 | 200.86 |
| Frames | 142 | 68 | 112 |
| Party receipts/min | 31.82 | 19.38 | 28.98 |
| Median seconds between receipts for the same player | 6.144 | 6.088 | 9.435 |
| Mean scheduler delay in ms | 140.1 | 160.5 | 182.7 |
| Mean observation time in ms | 310.4 | 235.2 | 291.5 |
| Mean model time in ms | 1685.3 | 1944.8 | 1600.1 |
| Speech choices | 59 | 15 | 58 |
| Committed and heard by a companion | 30 | 9 | 17 |
| Stale | 28 (47.5%) | 6 (40.0%) | 35 (60.3%) |
| Selected words with a step | 32 | 2 | 46 |
| Queued after the step | 15 | 0 | 19 |
| Spoken while walking | 8 | 0 | 6 |
| Mean server CPU | 2.36% | 1.71% | 2.43% |

In A the negotiations failed on rolls of 4, 3 and 3 against 10. The
escort lost Elara. Only four players completed a reflection before the
closing timeout. Speech availability also suffered from provider errors.
The short loss cannot be used as evidence of faster play.

In B Nera asked Serev about waiting for companions. Serev answered her
specific question and moved east. All six joined and regrouped at the
crossing. Nera's 4 failed the negotiation. Cinder's distraction scored 17
against 10 and secured passage. All six gathered again within one tile of
Elara at the destination and completed their closing turns. Serev took
12 steps with no reversal. A remark about a sensor and an outdated gate
instruction illustrate that a successful delivery can still be ungrounded.

## Where the lines went

- Of 58 speech choices in B, 17 committed, 35 became stale, five repeated
  and one failed the projection check. The 35 stale decisions break down
  into 15 changed conversations, 12 walking changes, four escort changes,
  three audience changes and one coverage change. Of the 12 walking losses,
  seven involved audience changes, three coverage, one range and one arrival.
- The step counters start earlier. Of 46 steps proposed with words, 27 failed
  before the line could be queued. Local scene changes accounted for 12,
  escort changes six, coverage five and conversation changes four. Nineteen
  lines entered the queue and six landed while walking. These stages overlap
  the speech counters and must not be added to them.
- In A all 23 accepted purposes have a final state. Nine were delivered,
  four superseded and ten expired. In B the 76 purposes ended in 17 deliveries,
  33 supersessions, 17 expirations, five cancellations and four retirements
  at shutdown. Of nine explicit resumptions, five led to speech receipts.
  A purpose may be interrupted more than once. Its delivery establishes
  neither understanding nor agreement.
- In B the scheduler observed 44 hearing signals during ongoing work,
  coalesced seven signals and woke 15 resting controllers early. These
  counts describe scheduler activity. The all-frame replay check
  verified 64 listener grants across 11 utterances in A and 112 grants
  across 21 utterances in B, including NPCs. In B all 12 lines opening
  with a recognized companion's name reached that companion.

## Closing exchange control

A separate, in-memory check used the actual `discussion_partners`,
`Interactions.discussion`, `spoke` and `speech_change` functions on B.
It rotated the six seats through the first speaker position. For each
rotation hold all six closing contexts open at the safe stage with
`optional=True`, `mixed=False` and `coordinated=True`. Record the snapshot
for each, signal the first speaker's audience once and add a new ordinary
heard line and revision only for those listeners. Recheck the other five
untargeted drafts without changing their bodies, control or location.

| Audience | Ready | Already occupied | Changed conversation | Unchanged |
| --- | ---: | ---: | ---: | ---: |
| All six together | 6 | 30 | 30 | 0 |
| Three independent pairs | 18 | 18 | 6 | 24 |

The first two columns count 36 attempts. The last two count the 30
non-speakers. Closing allows an occupied seat to keep drafting. In this
worst-case overlap, a single line invalidated every other ordinary draft
in the shared group. Separate conversations stayed valid. No model, save
or real player action was involved. This reproduces a mechanism without
attributing every live loss to it.

## Decision

Keep Step 76 as the default. B ended sooner than the baseline, yet the
median same-player gap grew and fewer lines reached the party. The live
samples are stochastic and the rules and dice affected the routes. They
do not establish a speed or reliability improvement.

Closing dialogue accounted for a large part of the increase in stale choices. From the
first sampled safe status after gathering to the final counters, B added
five delivered lines and 12 stale choices. Step 76 added six and two
respectively. B allowed overlapping reflection drafts 13 times. The
association merits a controlled comparison of who may draft for the
same audience before changing movement speed or relaxing hearing checks.
An old gate instruction after arrival also warrants checking whether the
subject still applies even if its listener is reachable.

## Local verification

1,724 unit and contract tests passed. Three tests requiring an explicit
local inference opt-in were skipped. The 17 PostgreSQL tests covered agent
creation, play, escort and transaction reuse. This was a focused database
run. No schema or durable repository changed. Ruff lint, format and mypy
passed. Frontend lint and all 105 tests passed. All 36 isolated build files
matched the served bundle. Playwright checked the live desktop map, all
frames of each offline replay, listener labels, keyboard interaction and
mobile layout at 390 pixels. GitHub Actions was not rerun.
