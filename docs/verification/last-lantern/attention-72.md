# Walking and talking during the princess escort

Six players escorted Elara safely twice. They chose their own routes, words and silences. In the final run at least one other player heard each of the 24 delivered player lines. Six arrived during travel. The [previous run](escort-conversations-71.md) on the parent branch had 17 delivered lines and three during travel. The share of stale choices fell by 7.1 percentage points, although the count rose by one. One replay per revision cannot establish a repeatable improvement.

## What changed between runs

The hosted escort now keeps a private, short-lived reminder of a speaker’s intended listener, purpose, subject and relevant question. The speaker can pick up the subject in fresh words, change direction, defer or drop it. A queued movement line and a speech receipt remain separate. A blocked step can lead to speech only when the player independently chose a safe aside and a fresh check still permits it.

The first rebuild offered 47 reminders. Once passage was settled, the director stopped offering even new mission subjects. The final revision checks the observed stage, mustering and scouting state. It still expires an obsolete toll discussion. During the second escort it offered 23 reminders about current mission subjects after the crossing agreement. These are opportunities, which can repeat, and do not count as messages.

| Measure | Previous · 2f944e2 | First rebuild · b2f4ac4 | Revised · 5d51b32 |
| --- | ---: | ---: | ---: |
| Elapsed seconds | 203.42 | 226.22 | 221.94 |
| Players within one tile at the end | 6 | 6 | 6 |
| Player events per minute | 28.91 | 30.5 | 30.82 |
| Median seconds between one player's events | 8.67 | 7.53 | 7.67 |
| Mean scheduler delay in ms | 175.7 | 162.1 | 156.3 |
| Mean observation in ms | 336.5 | 288.4 | 268 |
| Mean model decision in ms | 1425.8 | 1552.2 | 1691.1 |
| Mean interaction wait in ms | 154.1 | 90.7 | 59.5 |
| Movement lines queued / chosen | 10 / 19 | 18 / 46 | 13 / 41 |
| Lines spoken while walking | 3 | 5 | 6 |
| Lines delivered / chosen | 17 / 35 | 26 / 51 | 24 / 44 |
| Stale speech / chosen | 16 / 35 | 22 / 51 | 17 / 44 |
| Stale rate | 45.7% | 43.1% | 38.6% |
| Lines heard by another player | 16 / 17 | 26 / 26 | 24 / 24 |
| Named opening addresses heard | 6 / 6 | 11 / 12 | 9 / 9 |
| Matched unfinished topics | — | 3 | 5 |
| Current mission reminders offered after passage | — | 0 | 23 |
| Trips preserved across a line | — | 4 | 2 |
| Controller retries | 0 | 2 | 1 |
| Median seconds until that speaker’s next event | 8.39 | 3.87 | 3.63 |
| Median seconds between consecutive moves by one player | 7.38 | 6.55 | 5.99 |

The final adventure took 18.52 seconds longer than the previous one, with 114 player events versus 98. Median intervals exclude a character’s final event when there was no next event. There were 12, 20 and 18 intervals following speech, respectively. Actor decisions can overlap.

## Which lines reached someone

- The last run recorded 44 speech choices. The kernel accepted 24, 17 went stale and three repeated earlier speech. No primary provider failure was recorded in either live game.
- Of the 17 stale choices, nine were walking lines, four encountered a changed conversation, two a coverage change and two a changed escort state. Of those nine walking lines, seven failed the audience check, one hit a pause and one hit a coverage change. It would be unsafe to deliver them based only on an earlier position.
- At an earlier point, players proposed 41 lines alongside movement. Only 13 reached the queue. Of the other 28, 16 encountered local scene changes, five conversation changes, four coverage changes and three escort changes. These are separate stages. Adding 28 to 17 would misrepresent the denominator.
- All nine opening addresses to named teammates reached the named player. We checked the recorded hearing grants for all 28 spoken events, including four non-player lines. We also checked all 129 replay frames. The first rebuild had 130 frames and 30 spoken events.
- Five accepted lines matched unfinished thoughts. The check requires the same listener, including an unaddressed audience, and either the same pending question or a shared subject word. Word overlap can overcount, and a paraphrase can be missed. Hearing proves access. Neither measure establishes understanding.
- No player used the independent aside after a blocked step in the two live runs. That path has positive and negative unit coverage. One observation retry in the last run was separate from model inference.

## Replay checks worth inspecting

Frames 126 and 127 contain consecutive addresses between two players. Each received the other's line. These show a two-way exchange. The nearby replay frames also reveal the limits of counting names and words.

At frame 23 a player used their own name in the middle of a line. The opening-name counter skips this. At frame 121 the same player used wording similar to a line from frame 107 despite having no clear hearing grant for it. The speaker was still three tiles from Elara. A line can be awkward or misleading even when the speaker and listeners pass the physical checks. A shared phrase alone does not establish who learned what from whom.

## Scenario Lab and verification

Both suites used Torren, Vesper, Lark, Serev, Cinder and Nera. The live games kept the original cards and provider profiles, including Tencent for Serev. Models selected all the live actions. The lab varied conditions in isolated observations, including model rotation and temporary style descriptions. The lab also includes deterministic checks of what the engine permits. Those checks do not measure spontaneous conversation.

| Condition | First run with text | Revised run with text | Revised with text and movement |
| --- | ---: | ---: | ---: |
| Inn | 31/36 | 33/36 | 0/36 |
| Quiet road | 32/36 | 30/36 | 11/36 |
| Model rotation | 31/36 | 31/36 | 12/36 |
| Reserved wording | 1/18 | 2/18 | 0/18 |
| Outgoing wording | 18/18 | 18/18 | 0/18 |

We used the Python Scenario Lab interface for isolated comparisons and the live hosted director for the escort. Each suite covered the eight comparisons and three extra controls. All 17 trial records per suite matched their observation hashes and retained the original snapshot. Each produced 144 valid choices. The final personality comparison took two extra requests. All 18 independent choices survived an unrelated exchange. A direct warning interrupted all 18. All six pending personal questions survived a stage transition. The NPC checks allowed 12 eligible questions and excluded 36 unheard, absent or ambiguous cases.

The [local results](attention-72.json) include revisions, test commands, named test output, model assignments, lab totals and hashes, timing, browser checks and separate outcome counts. Private saves and transcripts stay local.

| Check | Evidence |
| --- | --- |
| Private attention, choice and expiry | [Attention tests](../../../tests/unit/kernel/test_lantern_attention.py) exercise original speaker, listener, danger, age, provider failure, refusal, stale orders and a new subject after passage. |
| Movement and speech | The slow decision test lets two steps commit before the line returns. Other tests cover a named aside after a blocked step, unrelated speech and actual interruption. |
| Local gates | Ruff, format and mypy passed. The final focused suite passed 587 tests with two opt-in local inference skips. The 56 individually listed cases, including 30 attention cases, are a subset. The broader local unit and contract suite passed 1,595 tests with three opt-in local inference skips. |
| Live and replay | Two fresh local PostgreSQL worlds, visible board, all frames, event-time hearing, keyboard selection and a 390-pixel viewport. Each save hash remained unchanged across host shutdown. |

The first browser check matched an earlier occurrence of a short remark. We repeated it using the selected frame, speaker, exact remark and listener list. The application needed no UI change. Full database integration, frontend build and hosted CI were outside this local controller verification. See [testing instructions](../../TESTING.md) and [Last Lantern](../../LAST_LANTERN.md).
