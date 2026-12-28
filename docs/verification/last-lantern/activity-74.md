# Six-player activity rebuild

The [counts and input hashes](activity-74.json) separate the initial probes,
the deterministic controls and two later live games. The baseline probes
took no canonical player turns. The temporary database started with zero worlds, used
the same six cards and original model assignments, and was stopped after the run.

## Proposals on f5cd0f0

Each probe produced 36 valid proposals without retries. Trials 1 and 2 used
three seeds (1701–1703) and two observations per seat. The second observation
included the other proposed lines in a fixed order. In the inn, 33 choices
included speech. On the road, 22 were speech alone and 9 of 14 moves included
speech. These counts cannot establish who actually heard a line.

Probe 5 rotated the six models across the six cards with one matched seed.
Probe 6 varied a temporary communication style with Tencent held fixed.
Neither diagnostic changed a saved card. The proposal log stays local.

## Reproducible controls

Run `uv run python -m experiments.activity_lab` from the repository root.
The lab rotates the six seats through three pairings, checks snapshot isolation
and evaluates possible actions without asking a model to select one.
The input lines are test stimuli. No real player choices are scripted.

All 18 idle menus allowed replies and none of the 18 busy menus did.
A named aside between others preserved all 18 steps and replies.
An ordinary background remark invalidated all of them. Warnings
and unexplained changes also required reconsideration, as intended.

In the new version all 18 busy menus offered speech, none offered physical
actions, and 18 of 18 steps and replies survived a verified unrelated social
aside. The same words without a classification, a warning and a missing
piece of history each preserved zero steps and zero replies. The three
trials left the canonical world unchanged. These are mechanical controls,
not a measure of how talkative a player is.

## What the checks exercise

| Phase | Evidence | Boundary |
| --- | --- | --- |
| 0 | [Scenario Lab](../../../experiments/activity_lab.py) and [controls](../../../tests/unit/test_activity_lab.py) | Six fixed roles rotate through three pairings. Live rolls and inference are stochastic. |
| 1 | [Physical time](../../../tests/unit/kernel/test_action_time_api.py) and [delegated actions](../../../tests/unit/kernel/test_agent_play.py) | Speech during recovery gives no extra physical turn. Control and initiative still apply. |
| 2 | [Personal routes](../../../tests/unit/kernel/test_lantern_memory.py) and [durable journeys](../../../tests/integration/test_agent_play.py) | Two separate journeys survive speech and restart. A remembered place alone never authorizes a move. |
| 3 | [Freshness](../../../tests/unit/kernel/test_lantern_freshness.py) and [final recheck](../../../tests/unit/kernel/test_lantern_conversation_check.py) | The chosen words, listener and scope must still match. A replaced controller cannot inherit a draft. |
| 4 | [Observer memory](../../../tests/unit/kernel/test_lantern_activities.py), [provider recovery](../../../tests/unit/kernel/test_lantern_conversation.py) and [sound](../../../tests/unit/tabletop/test_spatial_epistemics.py) | Distinct questions with matching text, temporary separation, repeat suppression, partial hearing and voluntary silence are separate cases. |
| 5 | [Formation and regroup](../../../tests/unit/kernel/test_lantern_activities.py) and [party choices](../../../tests/unit/kernel/test_agent_play.py) | The player selects a formation. Threats, lost contact, a fork and a changed plan return control. An incapacitated companion cannot provide coverage. |
| 6 | [Checkpoint and controller change](../../../tests/unit/kernel/test_lantern_activities.py) | The same character keeps bounded outcomes and questions. A new controller must choose again. A new character loses access to the old character's memories. No persona is rewritten. |
| 7 | [Independent rulings](../../../tests/unit/kernel/test_live_adjudication.py), [exploration](../../../tests/unit/kernel/test_lantern_story.py) and [private references](../../../tests/integration/test_live_adjudication.py) | Independent requests overlap. Shared targets serialize. Changed evidence invalidates a ruling. The worker can propose a cue while players continue. |
| 8 | [Activity rules](../../../cognition/activities.py), [ordinary actions](../../../domains/tabletop/character_actions.py) and [host scheduler](../../../kernel/lantern/company.py) | Both use the shared availability policy. Scenario objectives and presentation remain adapters. Retain the existing rollback path while comparing live behavior. |

## First fresh escort

On `b5d8345`, all six volunteered, regrouped at the crossing and finished
within one tile of Elara in 245.53 seconds. Torren's negotiation missed
the target of 10 with a 9. Nera's 16 succeeded. The replay contains
132 events. Another player heard all 25 player lines, four spoken on
the move. Of 53 speech choices, 21 expired, six repeated earlier words
and one waited on projection. The 11 expired walking lines comprise
five audience changes, four coverage changes, a job change and a range
change. No stale line was counted as a delivered one.

This exposed a difference between checking a queued remark and its last
dispatch check. The second build retains the original chosen audience and
step through dispatch. A public personal remark can survive an unrelated
guard change only on explicit consent with the same recognized listener.
The regression tests cover changed authority, a different listener, danger,
an actual handoff and a speaker who withheld consent.

## Second fresh escort

The same six cards, providers and secondary choices started in a fresh
database on `abb99e3`. Nera tried negotiation and rolled a 5. Torren
chose evasion, rolling 12 for a total of 13 against 10. The crossing
cleared. All six regrouped there and ended within one tile of Elara.
Serev walked 11 steps without reversing. No human selected an action.

| Observed result | First escort | Second escort |
| --- | ---: | ---: |
| Session through closure | 245.53 s | 202.48 s |
| Replay frames | 132 | 118 |
| Player actions per minute, including speech | 28.84 | 30.82 |
| Median gap between one player's actions | 8.40 s | 7.74 s |
| Mean observation time | 286 ms | 299 ms |
| Mean scheduler wait | 135 ms | 165 ms |
| Mean submission time | 382 ms | 433 ms |
| Mean model time | 1,611 ms | 1,619 ms |
| Spoken player lines heard by another player | 25 of 25 | 22 of 22 |
| Clear named openings heard by addressee | 11 of 11 | 7 of 7 |
| Lines while walking | 4 | 7 |
| Stale walking lines | 11 | 8 |
| All stale speech choices | 21 of 53 (39.6%) | 26 of 48 (54.2%) |
| Self-addresses detected in replay | 0 | 0 |
| Provider failures | 0 of 346 | 0 of 290 |
| Mean host process CPU, share of machine | 2.34% | 2.44% |
| Peak host process CPU | 4.33% | 3.68% |
| Mean whole-machine CPU | 25.34% | 23.72% |
| Peak whole-machine CPU | 80.42% | 36.43% |

**Walking improved in this sample. Overall dialogue regressed.** In the
second game, eight expired walking choices came from three audience
changes and one each for step, pause, coverage, conversation and arrival.
The other 18 were five changed exchanges, five changed sets of companions
in reach, five audience changes, two changes to the escort and one range
change. These are first failed checks. They do not prove all 26 were
avoidable. Six reconsidered lines were delivered and six reconsiderations
ended in silence. Those six deliveries are already in the 22 lines.

The second game retained four trips through speech and four steps through
unrelated asides. The specific social exception for a change of guard was
covered by controlled tests and did not trigger in either game. The
shorter session also contained fewer actions. These are two independent
stories with different decisions, rolls and timing. They cannot establish
a causal performance improvement or justify removing the rollback path.

### Who got a chance to talk

The fractions count committed player lines over speech choices. They omit
silent moves and voluntary passes. A line considered before a move that
never committed has its own counter and is outside this denominator.

| Character | First escort | Second escort | Second while walking | Second stale |
| --- | ---: | ---: | ---: | ---: |
| Nera | 9 / 13 | 6 / 11 | 3 | 5 |
| Torren | 4 / 7 | 4 / 11 | 2 | 7 |
| Lark | 6 / 18 | 4 / 7 | 2 | 3 |
| Serev | 3 / 11 | 1 / 6 | 0 | 5 |
| Cinder | 2 / 2 | 3 / 9 | 0 | 6 |
| Vesper | 1 / 2 | 4 / 4 | 0 | 0 |

Serev chose to speak six times during the second escort. Three efforts
lost their coverage assumptions, one lost its audience and one walking
line also lost coverage. The single line in the replay gives a misleading picture
of his willingness to speak. Torren and Cinder together accounted for
13 of the 26 stale choices. No card was rewritten to raise the line count.

An isolated test monitor summed the usage fields of 290 OpenRouter
responses during the second game. All 290 reported a cost. The total was
0.074242 in OpenRouter's reported units for 800,745 input and 41,143
completion tokens. This excludes the baseline probes and first game.
No price was inferred for the first game. No provider prompt, key or raw
response was retained by this monitor.

## Verification

The live board, chat map, selected frame, mobile layout at 390 px and
offline replay were checked in Chromium. All 132 and 118 frames matched.
Event-time speech grants matched 28 lines with 161 listener grants in
the first game and 25 lines with 151 in the second, including NPCs.
Both temporary hosts and viewers shut down without changing the final
checkpoint hashes. The private HTML files and saves remain local.

Run the [local checks](../../TESTING.md#reproduce-the-activity-comparison)
with a disposable database. No hosted CI reruns or migrations were needed.

Two isolated PostgreSQL and Redis selections passed 40 tests. One
additional live Ollama ruling was skipped. The first selection covered
agent play, the projector, convoy, transaction reuse, adjudication and
conversation. The second covered controller races, party coordination,
the resident runner, timed actions and general checks. The remainder of
the repository-wide integration suite was outside these selections.

The final focused selection passed 654 tests and skipped two optional
local inference cases. Frontend lint, 105 UI tests and the production
build to a temporary output directory passed. Ruff checked formatting on
611 Python files and mypy checked 239 source files. The existing compiled
frontend was unchanged. No packaging changes required a wheel rebuild.

On the final implementation, `python -m pytest -m "unit or contracts"`
passed 1655 tests and skipped three optional local model cases.
The report totals were reconciled with both local replays. All 226
relative links across the changed documents resolved.
