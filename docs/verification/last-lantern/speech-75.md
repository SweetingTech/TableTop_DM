# Speech while the company moves

[Measured results](speech-75.json) · [Previous two escorts](activity-74.md) · [Scenario Lab](../../../experiments/activity_lab.py) · [Dispatch tests](../../../tests/unit/kernel/test_lantern_conversation_check.py)

## Why the rate went up

The first two games recorded 21 of 53 and 26 of 48 speech choices as
stale. More choices expired in the second game and the denominator
also shrank. These counts start when a line is eligible for delivery.
A remark proposed alongside an unconfirmed step has a separate counter.

| First failed check | First game | Second game |
| --- | ---: | ---: |
| Walking draft | 11 | 8 |
| Other speech changed the exchange | 3 | 5 |
| Protection near Elara changed | 2 | 5 |
| Potential listeners changed | 3 | 5 |
| Escort state changed | 2 | 2 |
| Addressee left clear range | 0 | 1 |

Failures outside the walking draft check rose from 10 to 18. The previous
controller offered the public choice only with a possible move. Even when
someone chose ordinary speech on that menu, it reduced public permission
to an inferred personal target or discarded it. An unrelated guard taking
a step could therefore invalidate a remark about a song. The original
counters do not preserve rejected text. They cannot establish which of
the 26 individual lines could have been saved safely.

## Controlled comparisons

With the original validation from `3c07e55`, a named social remark
survived zero of 18 changes in guard coverage, zero of 18 familiar
bystanders entering earshot and zero of 18 leaving. With explicit public
permission each case survived 18 of 18. A general remark to the company
also survived 18 of 18 guard changes. The same guard change without
permission preserved zero lines. The tests also reject a stranger, a
handoff, a formation report, a changed listener, lost contact, a different
controller, movement by a stationary speaker and an intervening warning
or question. Controls use fixed stimuli. Live dialogue remains voluntary.

The matched model probes used the original six player cards and model
assignments. Each character saw two observations for each of three seeds
in the inn and on the road. All 72 proposals were valid. Speech accompanied
29 of 36 inn choices and 28 of 36 road choices. On the road 10 of 18
proposed moves included words. No proposal changed the live game.

## What changed in the live tests

Each run started with a new world, an empty ledger, the same six cards,
the same model assignments and the same escort. Players could pass,
speak, change their mind or move. The tests supplied no dialogue,
destinations or player commands during the adventure. The local replays
contain the full transcript. Only counts and timings are published here.

The first revision restored ordinary public speech. Five walking failures
still involved a mix of listeners appearing and disappearing. The second
revision applied the same policy to a question asked while walking and
counted which kinds of listeners changed. All three of its walking
audience refusals involved at least one unidentified presence. This does
not establish that the original 26 failures had the same cause.

The final revision added a separate choice for a remark that distant
strangers may overhear. It never equates an unidentified shape with a
later name. Across 18 controlled changes in a distant onlooker, all 18
lines survived with explicit permission. Zero survived with permission
for familiar company alone, or when the stranger came close. Every
decision still depends on the original audience reservation and a current
kernel receipt. A rejected move does not grant permission to speak.

| Version | Stale | Delivered | Heard by another player | While walking | Median gap per player | Party actions per minute |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Previous game | 26/48 (54.2%) | 22 | 22 | 7 | 7.74 s | 30.82 |
| Public permission `48dcf01` | 22/47 (46.8%) | 22 | 21 | 3 | 9.08 s | 29.97 |
| Shared checks `1633ae4` | 17/46 (37.0%) | 24 | 24 | 7 | 7.34 s | 23.74 |
| Distant bystanders `1e5d30f` | 12/36 (33.3%) | 23 | 23 | 3 | 11.16 s | 22.9 |

All six joined and regrouped at the crossing and the destination in
each replay. Elara arrived safely each time. The final run lasted
298.67 seconds and recorded 129 events, including 27 lines with 143
hearing grants. Vesper failed negotiation and then succeeded at evasion.
All six opening addresses reached their intended player clearly. The
server used 2.61 percent CPU on average during the final sample.

The final three-seed model probes returned 72 valid decisions without a
provider error. The players included words in 31 of 36 inn decisions
and 27 of 36 road decisions, including 14 of 23 moves. The probes are
separate from the escort and measure a willingness to speak.

### What the stale rate leaves out

In the final escort, five lines encountered a changed conversation,
three met a changed escort state, and one encountered a changed
audience outside the walking check. Two walking lines encountered
unidentified onlookers and one lost range. Torren accounted for six
of the twelve refusals, Cinder three, Nera two and Lark one. The
36 choices reconcile to 23 speech receipts, 12 stale and one repeat.

The host recorded 35 proposals to pair words with a move. Before the
speech check, 13 lost the local step, 11 encountered a changed escort,
three encountered new speech and one met a change of guard. Seven
confirmed steps queued speech. Three lines reached the ledger.
These earlier interruptions are separate from the 12 stale lines.
The original run queued 12 of 46 such proposals and delivered seven.

The controls prove the host can preserve an eligible line. The final
game recorded one ordinary public recheck and no confirmed case where
the comparison counter proved the previous check would have discarded
a delivered line. The changing mix of player choices and timing means
the drop in percentage cannot be attributed solely to this patch.

## Pace

A local comparison used seven batches of 500 calls per condition to
`review_choice`, with the original and revised modules loaded at their
recorded commits. With a fresh turn and an otherwise identical view the
median was 45.09 and 45.72 microseconds per call respectively. A social
remark across a guard change previously took 10.40 microseconds to
reject and took 140.36 microseconds to validate with permission. These
measurements exclude model, network and storage time. They estimate the
cost of the local check only.

The feature adds no sleep, model turn, observation request or global
speech lock. Provider time, observation time, the path chosen, dice and
the closing scene all vary. These runs cannot establish a speed guarantee.

Compared with the 54.2% run, the final game had 314 model decisions
instead of 286. Mean model latency rose from 1.62 to 2.31 seconds.
Observations rose from 299 to 400 ms on average. Dispatch dropped
from 386 to 330 ms. The optional dialogue beat occupied 297 ms in the
whole final session. Worker times overlap and cannot be added to
estimate elapsed time. The final run was slower overall.

A separate comparison sent the same six cards and identical observations
to the original and current decision prompts in alternating order. Each
version went first 18 times. Across 36 valid pairs, median paired latency
rose 55 ms, with a 149 ms increase for the 18 walking pairs. An
experimental single audience field reduced the paired walking median
by 63 ms relative to its own baseline. Its overall mean increased
123 ms and its stationary paired median increased 102 ms. The experiment
remained in memory. Neither small comparison isolates provider load.
No generated decisions from these probes were submitted to the game.

## Verification

1681 unit and contract tests passed. The targeted PostgreSQL and Redis run passed 14 integration tests. 4 opt-in local inference tests were skipped. Ruff lint, formatting and mypy passed. The three browser runs checked 375 replay frames and 422 hearing grants in total. Local tests used isolated saves. GitHub Actions was skipped. No migrations, durable schema, API authorization or frontend assets changed.
