# Checking speakers, listeners and delivery during the escort

[Raw local results, control hashes and seat totals](conversation-73.json) · [Earlier escort](attention-72.md) · [Conversation tests](../../../tests/unit/kernel/test_lantern_conversation_check.py) · [PostgreSQL regression](../../../tests/integration/test_projector_ordering.py)

## Why the earlier game lost 17 lines

The [previous game](attention-72.md) recorded 44 speech choices. The ledger contains 24 spoken lines. Three more choices repeated a previous line. The first failed dependency for each of the other 17 was recorded by the hosted director.

| First failed check | Lines | Context |
| --- | ---: | --- |
| Potential listeners changed | 7 | All during travel, including four by Lark |
| Other speech changed the conversation | 4 | All outside the walking queue |
| People near the traveller changed | 3 | Two ordinary lines and one walking line |
| Escort facts changed | 2 | Ordinary lines |
| Paused or no longer eligible | 1 | Walking line |

These counters identify the first check that failed. The discarded words and paired private views were never saved. That prevents a retrospective judgment about the validity of each individual rejection. The replay cannot recover an unspoken sentence.

In frame 23 Lark called herself by name in the middle of a sentence. The old address hint only examined the opening phrase and excluded the speaker. No validation caught the error before submission. The baseline median gap for adjacent lines in the same exchange was 6.77 seconds. No such pair was less than 1.2 seconds apart. Fast replies alone cannot explain the losses.

## What changed

- The hosted director checks a proposed line for a direct call to its speaker. A rejected aside leaves an independently chosen step intact. The same player gets a private prompt to check the intended listener and can rephrase or stay quiet. These English language checks are conservative heuristics.
- After an accepted player line, a quick response can use a 1.2 to 2.5 second interval based on length. Thinking time counts toward the interval. The speaker releases the discussion slot during a wait and checks the new observation afterwards. Other groups and movement have no added timer. Warnings and danger bypass the wait.
- A player can opt into an open remark that tolerates visible companions crossing earshot. The controller requires continuous identity, a remaining clear listener and the other safety checks. Unidentified arrivals, lost addressees, changed warnings and guard handoffs still matter. The simulation determines actual hearing at the time of the event.
- The first revision yielded the discussion slot before every broadcast. It lost eight ordinary lines to changed conversations. The next revision kept the slot until receipt except during an actual pause, and restricted corrective prompting to a detected error. Both revisions leave the words, silence, travel and duties to the players.

## What the second game uncovered

The party reached safety after 186.72 seconds. The closing scene ran out of time with two of the six near the destination. All six were physically able to act and had outstanding observations. The worker had claimed event 337, but 336 was the last published event. No attempt or error was recorded on that claim. The ordered queue reached 201 unpublished events and cleared at the five-minute lease boundary. I observed 541 of 541 events published without editing the game or resetting the lease.

A separate PostgreSQL test held the claimed row for a quarter second. The original worker skipped its own event and left it claimed and unpublished. This reproduces the failure mode. The original session had no lock trace identifying what first interrupted event 337.

Discovery still skips busy rows. Once a worker owns an event it waits on its own row, verifies the owner and expiry under lock, then processes the event. The same regression now confirms publication and exactly one observation for the listener. A worker that actually dies still requires lease recovery. The fix makes no change to grants, campaign data or the schema.

## Watched comparisons

The earlier game used 5d51b32. The next three used 19baa0f, e95d06d, 8e33971 respectively. Each ran in its own PostgreSQL world with the same six cards and routing, including Tencent for Serev. The blocked and final games used the same conversation code. Only the observation worker changed between them. Each used the hosted director and a visible browser with no human-selected player actions.

| Metric | Earlier | First | Blocked | Final |
| --- | ---: | ---: | ---: | ---: |
| Elapsed seconds | 221.94 | 248.97 | 352.17 | 292.47 |
| Players within one tile at the end | 6 | 6 | 2 | 6 |
| Player events per minute | 30.82 | 24.1 | 15.33 | 25.44 |
| Median seconds between one player's events | 7.67 | 8.54 | 8.09 | 9.30 |
| Mean scheduler delay in ms | 156.3 | 144.8 | 132.4 | 159.2 |
| Mean observation in ms | 268 | 266.9 | 263.3 | 274.4 |
| Mean model decision in ms | 1691.1 | 2181.1 | 2196.3 | 1924.2 |
| Mean interaction wait in ms | 59.5 | 76.2 | 28.6 | 32.6 |
| Movement lines queued / chosen | 13 / 41 | 11 / 28 | 16 / 50 | 17 / 61 |
| Lines spoken while walking | 6 | 6 | 6 | 6 |
| Lines delivered / chosen | 24 / 44 | 23 / 43 | 12 / 30 | 33 / 51 |
| Stale speech / chosen | 17 / 44 | 19 / 43 | 18 / 30 | 18 / 51 |
| Stale rate | 38.6% | 44.2% | 60.0% | 35.3% |
| Lines heard by another player | 24 / 24 | 23 / 23 | 12 / 12 | 32 / 33 |
| Named opening addresses heard | 9 / 9 | 10 / 10 | 3 / 3 | 21 / 21 |
| Matched unfinished topics | 5 | 8 | 5 | 7 |
| Trips preserved across a line | 2 | 2 | 3 | 0 |
| Controller retries | 1 | 0 | 0 | 1 |
| Opening through muster, seconds | 110.047 | 97.344 | 118.875 | 107.032 |
| Regroup at crossing, seconds | 14.578 | 7.015 | 10.812 | 44.484 |
| Last leg, seconds | 37.375 | 38.86 | 57.031 | 37.484 |
| Regroup at quay, seconds | 42.125 | 74.781 | 90.313 | 79.203 |
| Closing, seconds | 17.812 | 30.969 | 75.14 | 24.266 |
| Steps interrupted by speech | 25 | 24 | 21 | 44 |
| Routes interrupted by speech | 5 | 9 | 8 | 24 |
| Time between nearby player lines, median seconds | 6.77 | 8.70 | 8.28 | 7.39 |
| Mid-line or opening self-addresses | 1 | 0 | 0 | 0 |
| Quick replies given a pause | — | 1 | 0 | 4 |
| Total time added by pauses, seconds | — | 0.69 | 0.00 | 0.89 |

| Metric | Earlier | First | Blocked | Final |
| --- | ---: | ---: | ---: | ---: |
| Walking | 9 | 4 | 11 | 8 |
| ↳ Audience | 7 | 1 | 4 | 4 |
| ↳ Reached destination | 0 | 2 | 1 | 0 |
| ↳ Other changes | 2 | 1 | 6 | 4 |
| Conversation | 4 | 8 | 2 | 5 |
| Guard coverage | 2 | 5 | 4 | 1 |
| Escort state | 2 | 2 | 1 | 2 |
| Other | 0 | 0 | 0 | 2 |
| All stale choices | 17 | 19 | 18 | 18 |

Walking is a parent count. Its indented rows identify the checks inside it. Travel proposals that never became confirmed steps are counted separately in the raw results. A stale attempt and a later successful decision may refer to the same topic.

Elara reached the quay in 189 seconds. All six regrouped and completed a closing turn. Nobody called themselves by name in any of the three new games. The final game delivered 33 lines, up from 24, with all 21 explicit opening addresses heard. Eighteen choices went stale instead of 17. The share fell from 38.6% to 35.3%, and walking lines stayed at six. Median time between a player's actions rose from 7.67 to 9.30 seconds. This is a mixed result.

The final group spent 44.48 seconds gathering at the crossing and 79.20 seconds at the quay. The same windows previously lasted 14.58 and 42.13 seconds. Together they account for 66.98 of 70.53 extra seconds. These windows include movement, conversation and decisions. Four short waits added 0.89 seconds across all players. Six decision slots remained available. The game logged 68 pending movement choices invalidated by new conversation, up from 30. The counter does not establish which of those decisions would have been safe to reuse.

Thirty-two of 33 player lines had at least one other confirmed player listener. One unaddressed call at frame 126 had none. All 21 explicit opening addresses reached their intended listener. In frames 73 and 78 one character referenced another's request after actually hearing it. At frames 134 and 135 two companions spoke directly to one another. A later line can still contradict an earlier assignment.

Of 61 remarks paired with a proposed move, 44 stopped before entering the speech queue. Their first checks were local scene (17), conversation (13), escort (7), coverage (5), contention (1) and pending projection (1). Seventeen reached the queue and six were delivered. Eight went stale before speech dispatch and three were refused during dispatch. One observed retry came from a declined observation. All 397 events at the final database check were published, with a maximum observed delay of 1.25 seconds. All six closing turns completed.

The final 18 stale decisions comprised eight walking checks (four audience changes, two escort changes, one coverage and one range) and ten other checks (five conversation, two escort, one audience, one coverage and one range). Three walking audience checks saw both a disappearing and an appearing reference. One saw a new reference. Those changes alone do not establish who entered or left. No live line in these sessions used the narrow exception for a confirmed companion crossing earshot, even though the controlled regression exercised it.

No live draft hit the new self-address filter. The earlier example and alternatives were exercised directly in tests. The new pauses did not guarantee an improvement in overall pace. More speech still coincided with more movement retries during this game. The most useful next measurement is whether each interrupted action actually depended on a newly heard line. The present counters cannot establish that after the fact.

## Scenario Lab and live verification

Two complete runs each recorded 18 trials and 144 proposals from real models. Fixed observations and alternate style prompts are isolated controls. The escort uses the original characters. After the worker fix I repeated the database-backed escort trial only. The final comparison pairs it with the second set of 17 in-memory trials. It reuses their hashes without counting them as additional tests.

| Model comparison | First, lines / choices | Second, lines / choices | First with steps | Second with steps |
| --- | ---: | ---: | ---: | ---: |
| inn | 28 / 36 | 31 / 36 | 0 | 0 |
| road | 22 / 36 | 29 / 36 | 6 | 12 |
| rotation | 18 / 36 | 32 / 36 | 7 | 11 |
| reserved | 0 / 18 | 2 / 18 | 0 | 0 |
| outgoing | 6 / 18 | 16 / 18 | 1 | 1 |

All 18 independent choices survived a separate exchange. All 18 stopped on a warning. All six pending personal questions stayed eligible through a change of objective. Twelve directly perceived NPC questions were eligible. The 36 unheard, ambiguous or out-of-range controls were excluded. A bystander two tiles away and one tile across is outside the two-tile radius. The separate two-tile control passed for all six. These results measure the controls, not how often a live player decides to speak.

For each escort I checked every event against the replay, matched actual listeners to event-time grants, loaded the exported replay, and exercised the chat map with keyboard controls and at a mobile viewport. The private words, screenshots, credentials, saves and browser profiles stay local. Stochastic choices and rolls vary between games. One game per revision cannot establish the effect of a code change on delivery rate or speed.

## Local test gates

Ruff checks and formatting passed. Mypy checked 236 source files. The targeted suite passed 619 tests with two local-model opt-ins skipped, including 32 passing conversation checks. The full unit and contract suite passed 1,627 tests with three local-model opt-ins skipped. The focused PostgreSQL suite passed 14 tests.

An initial attempt to run integration groups on the same PostgreSQL server had concurrent migration failures. I stopped that attempt and used four isolated PostgreSQL 16 and Redis 7 pairs. The 97-file integration run had 321 passes, two skipped local-model tests and one failure. The quest-transfer restart test expected exactly one due controller in its shared database and found more. Both tests in that module passed on a clean database. This suggests a test isolation problem. It does not establish a clean combined run.

The test processes overlapped briefly and host CPU reached 97%. I stopped the duplicate jobs, ran the remaining groups at reduced priority and removed the temporary services. The final CPU sample was 13%. During the last live game, before the broader tests started, the host game process averaged 2.24% of machine CPU and peaked at 4.13%. The whole machine averaged 23.4% and peaked at 34.31% in the samples.

No hosted CI reruns were requested. No frontend or packaging source changed, so I used the existing bundle for the browser checks and did not rebuild the frontend or wheel.
