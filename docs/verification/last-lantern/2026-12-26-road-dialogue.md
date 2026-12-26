# Talking on the road during the princess escort

Each playthrough used a separate empty local database with the same six
hosted characters and provider order. A fresh table recreates the preset.
It does not copy a previous save, RNG history or decisions. No human picked
a move, wrote a reply or directed a regroup. Serev used Tencent HY4.1 Flash.
The [live observations and browser checks](road-dialogue-browser.json)
include the other routes, provider errors, speech counts by seat, timing
and hearing checks. Private saves and transcripts stay local.

## Why the [previous escort](2026-12-25-moving-speech.md) lost dialogue

Of 68 player speech choices, 37 landed, one repeated an earlier line and
30 went stale. Twelve of those 30 were walking lines. Three lost their
escort context, two each lost coverage, audience or conversation, and one
each reached a destination, paused or missed its expected step. Of the
other 18, seven lost the conversation, five lost coverage, three lost
the audience, two lost the escort context and one lost range. These are
the first failed checks. More than one change can affect a draft.

A discussion used to narrow the player's menu to speaking or passing.
There were 52 discussion offers but only five background offers while
following a route. A player who wanted to answer could lose the chance
to move at the same time. And a line proposed with a step that failed
before the speech queue never entered the old speech count.

## What changed between games

1. `1e4131d34d9ea9c530ddf099ca60951710d023a4` let a player choose a line with a legal
   step during an ordinary exchange. A direct reply must still match the
   question and speaker. A personal aside has a narrow exception for
   changes in formation. A live player answered a question while moving.
2. `a2009187eed455bdcf890aebaede913682b96180` kept the intended listener through a failed
   step and shortened the delay before observing again on the road.
   Of 56 combined proposals, 41 fell away before a confirmed step. They
   included 16 changes of conversation, 12 local scene changes, seven
   coverage changes, four escort changes and two route or detour checks.
   Two of Lark's lines only reached Mira. One of Cinder's opening
   addresses missed Lark. The median player interval also rose.
3. `f2a6ba4ef742ef7c2faeafebc1038a037c6915d2` kept movement and calls available to
   distant travellers, retained direct questions, clarified voice range
   and allowed an already authorized journey to narrow a visible gap.
   Single moves still require a new choice. The full test suite was
   kept off the machine during this game to reduce CPU contention.
4. `f5ed6c3e28d7772d921b5d7a837b395764798570` let a player on a busy step express an
   intention to listen before choosing words. Two of seven requests
   reached a confirmed step. Neither recorded a fresh opportunity to
   speak in place. A focused reproduction showed that a simultaneous
   unpublished draft could remove that option a second time.
5. `6d3639e2a7d9162429988125a193d7b2a2f9d194` retains the player's voluntary menu
   through that overlap. Ordinary audience reservations, action
   authorization and freshness checks still govern delivery. Tests
   cover another player speaking before the decision or before dispatch,
   staying silent, moving again and speaking in place.

   Torren declined the escort and later reunited with the others.
   Fifteen ordinary speech checks failed on audience changes. A local
   reproduction showed that losing sight of a distant person could
   cancel a conversation even when that person was beyond voice range.
   The aggregate counters cannot identify how many were that exact case.
6. `02bdc7ddfc3767ed1311621820aa02fa32a7a6fa` checks potential listeners at the
   chosen volume when an unrelated visual contact changes. A companion
   must remain clearly reachable, and the current authorized menu still
   governs. This version also clarifies the empty-text listening option.
7. The seventh game repeated F on the exact same revision after the local
   gates. It used the same cast and models with another fresh database.
   The test was planned after F's mixed timing and delivery results.

The final five games ran without the full test suite in the background.
Live models, route choices, waiting and service latency vary. These are
seven individual playthroughs across six revisions. They cannot
isolate the effect of a single change.

## Results

| Game | Seconds | Median gap (s) | Player events/min | Player lines | Stale / choices | Walking lines | Heard by a teammate |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Previous | 271.25 | 8.396 | 28.53 | 37 | 30 / 68 | 3 | 35 |
| A | 293.02 | 6.619 | 25.19 | 35 | 19 / 54 | 10 | 34 |
| B | 304.03 | 8.876 | 24.47 | 35 | 20 / 57 | 5 | 33 |
| C | 263.28 | 7.43 | 26.66 | 28 | 31 / 60 | 10 | 24 |
| D | 232.83 | 6.561 | 26.8 | 22 | 21 / 44 | 7 | 22 |
| E | 336.08 | 5.657 | 29.99 | 24 | 32 / 57 | 4 | 24 |
| F | 245.12 | 8.963 | 26.19 | 19 | 21 / 43 | 4 | 19 |
| G | 228.75 | 7.154 | 27.8 | 22 | 18 / 41 | 6 | 22 |

Median gap measures the interval between consecutive receipts for the same
player. The rate uses the six players' combined receipts over the entire
game. The two statistics can move in opposite directions when a player
waits for a companion. "Heard by a teammate" counts player lines with
at least one direct grant to a different player.

### Where combined proposals went

| Game | Proposed | Queued | No queue | Paired lines | In discussion | Direct replies | Listen requests | After step | Offered | Delivered in place |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| A | 68 | 17 | 51 | 10 | 2 | 1 | 0 | 0 | 0 | 0 |
| B | 56 | 15 | 41 | 5 | 1 | 0 | 0 | 0 | 0 | 0 |
| C | 98 | 26 | 72 | 10 | 1 | 0 | 0 | 0 | 0 | 0 |
| D | 73 | 17 | 56 | 7 | 2 | 0 | 7 | 2 | 0 | 0 |
| E | 58 | 14 | 44 | 4 | 1 | 0 | 0 | 0 | 0 | 0 |
| F | 45 | 13 | 32 | 4 | 1 | 0 | 21 | 10 | 10 | 2 |
| G | 33 | 15 | 18 | 6 | 0 | 0 | 24 | 7 | 6 | 1 |

A combined proposal needs a movement receipt before its line can enter
the queue. A failed move, an opportunity to reconsider a detour or
a departure check can all prevent that. Adding these to the headline
stale count would mix unlike decisions. A paired line within a discussion
can also be a direct reply. An offer after listening can end with silence
or further action. The listening option began in D. Only a receipt for
a new spoken line in place contributes to the last column.

## Same-build check

F and G produced 10 walking lines in total. Of 84 player speech attempts,
39 went stale (46.4%, compared with 44.1% previously).
Of 45 listen requests, 17 followed a confirmed step.
The game offered a fresh speaking option 16 times. 11 overlapped
another draft. Players chose to speak in place 4 times and
3 reached the ledger. A changed scene can still stop an unsafe
or obsolete action. None of the old rejected lines were inserted into the game.

| Mean milliseconds | Previous | F | G |
| --- | ---: | ---: | ---: |
| Scheduler wait | 210.6 | 181 | 202.7 |
| Observation | 351.5 | 336 | 368.5 |
| Model | 1492.4 | 1853.4 | 1525.9 |
| Shared resource wait | 173 | 157.4 | 133.2 |
| Dispatch | 364.1 | 324 | 327.9 |
| Commit request | 466.8 | 452.2 | 483.2 |

Timing spans overlap. In F, provider time rose even as observation,
scheduler, dispatch and commit times fell. Timing the model, host and
world separately avoids attributing all time between actions to one
of them. We cannot claim a throughput improvement across games.

### Checks against the saved play

The princess reached safety in all seven games. Every frame in
the 953 events and all 1,159 direct grants were checked. The
recorded Tencent route had 0 failures over 403 attempts across
the seven games. These counts measure service availability. They
do not grade roleplaying quality.

In F, eight walking drafts went stale after five audience changes,
two conversation changes and one coverage change. The other 13
consisted of five conversation changes, three changes each in coverage
and escort state and two audience changes. The two repeated remarks
and one obsolete line were tracked separately. The narrower sight
check has a positive regression test. It did not produce a measured
recovery in either F or G.

In G, six walking drafts went stale after five audience changes
and one conversation change. The other twelve followed six
conversation changes, four changes to coverage, one to escort state
and one to the audience. All eight remarks opening with a player's
name reached that player. All 22 player lines reached a teammate.
The players still spoke less than in the earlier 37-line baseline.
There were no retries in G.

The final two games both finished sooner than the previous run.
Only G improved the median per-player gap. The combined stale fraction
did not improve. Walking dialogue is available and more frequent in
these two tests, but fewer attempts also account for some of the fall
in the raw stale count. Avoid suppressing changes of audience, guard
coverage or new questions to improve that statistic.

## Local verification

- [Focused JUnit](road-dialogue-tests.xml) covers the road, hearing,
  attendance, journey and interrupted reply cases. The broader gameplay
  selection overlaps these tests.
- [Local gates](road-dialogue-checks.txt) include type checks, the fast
  suite, frontend checks and selected PostgreSQL integration tests for
  the convoy, peer actions, transaction reuse, witnesses and conversation.
  The integration selection is narrower than a full database run.
- The browser checks compare the saved direct-hearing grants with the chat
  map and inspect every exported replay frame. They include keyboard
  selection and mobile overflow. A link means the listener received clear
  speech at event time. It cannot establish that the listener understood
  the message or acted on it.
- The tested application commit precedes the documentation and captured
  results. No database migration, frontend edit, GitHub test rerun or
  upgrade of a regular campaign save was required.
