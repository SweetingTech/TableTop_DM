# Independent conversations and the escort

The [measurements](escort-conversations-71.json) include three fresh live games, the prior ea218d7 baseline, per-seat speech counters, provider attempts, elapsed timings and browser checks. The six hosted companions kept their cards, default routes including Tencent for Serev, and secondary routes. No operator chose moves, speakers, words or outcomes.

## Controlled comparisons

The in-memory Scenario Lab Python interface ran the comparisons. The live escort used the normal director and the visible game board on an isolated PostgreSQL database. It was the only condition to commit game actions. The browser's generic Lab runner cannot start the six seats.

1. Inn. With no assigned task the six proposed speech in 31 of 36 decisions.
2. Quiet road. Of 36 decisions, 34 contained words, including 14 attached to a step. The two scenes used three seeds, two observations per seat and the other seats’ first proposed remarks as second-round input. They measure willingness under those menus.
3. Escort. See the live results below.
4. Separate conversations. All 18 choices across six seats, a reply, step and journey survived another pair talking. None survived a direct warning or a revision change with no supporting observation. In a separate replay, moving the prior inn's smith question from before to during a different pair's exchange no longer cancelled the reply. All six timing and address variants passed. A bystander stepping back preserved 6/6 steps. Occupying the destination preserved none.
5. Same card with six routes. A matched road observation for each character yielded 28 lines in 36 decisions, nine with movement. One sample per combination cannot rank models.
6. Same model with two temporary descriptions. Tencent proposed words in 6/18 reserved and 17/18 outgoing observations. These were prompt variations only. No saved personality was changed.
7. Unexpected NPC questions. The original prompt-only control produced no second cue. Adding the real event shape and a direct text grant offered 12/12 questions to Elara after her scheduled appearances, including arrival. Unheard, misdirected and departed-asker controls each offered 0/12. The first live game independently recorded a player question and a committed response outside a beat.
8. Quest milestones. Six out of six pending social questions survived a changed objective, up from zero. All six fresh questions still passed. Tests also cover retirement of obsolete requests.

All 144 primary-route comparisons validated after one same-route retry. All 17 trial observation hashes matched their reports. The model comparisons ran after the first game. The subsequent changes affect revalidation and scheduling. They do not change these isolated model inputs. The final revision reran the deterministic controls.

## Live results

| Measure | Baseline | First | Listen fix | Final |
| --- | ---: | ---: | ---: | ---: |
| Elapsed seconds | 215.91 | 234.97 | 261.17 | 203.42 |
| Player events per minute | 30.29 | 27.58 | 25.96 | 28.91 |
| Median seconds between a player's events | 7.498 | 8.248 | 8.319 | 8.668 |
| Mean scheduler delay, ms | 165 | 177 | 214.5 | 175.7 |
| Mean observation, ms | 313.4 | 325.3 | 331.1 | 336.5 |
| Mean model decision, ms | 1495.7 | 1556.1 | 1606.8 | 1425.8 |
| Mean interaction wait, ms | 149.2 | 55.4 | 78.9 | 154.1 |
| Mean dispatch, ms | 336.2 | 245.2 | 248.5 | 325.8 |
| Speech delivered / chosen | 27 / 40 | 23 / 45 | 29 / 50 | 17 / 35 |
| Speech stale / chosen | 11 / 40 | 18 / 45 | 18 / 50 | 16 / 35 |
| Paired lines queued / proposed | 6 / 32 | 10 / 38 | 13 / 41 | 10 / 19 |
| Delivered while walking | 4 | 3 | 3 | 3 |
| Speech reoffers | 11 | 56 | 23 | 17 |
| Clearly heard opening addresses | 12 / 12 | 9 / 10 | 11 / 11 | 6 / 6 |
| Player lines heard by a companion | 27 / 27 | 23 / 23 | 29 / 29 | 16 / 17 |
| NPC answers outside beats | 0 | 1 | 0 | 0 |
| Retries | 0 | 1 | 0 | 0 |
| Within one tile at end | 6 | 6 | 6 | 6 |

All six reached the quay and regrouped. The final game finished 12.49 seconds sooner than the baseline, but the median gap between turns for one character grew by 1.17 seconds. More movement lines made it into the queue (10 of 19 versus 6 of 32). Only three were delivered while walking, down from four. Across all speech, 17 of 35 choices were spoken, two were repeats and 16 went stale. The first failed check for those 16 involved four conversation changes, four audience changes, three escort coverage changes and five checks after walking. The latter comprised two audience changes, one conversation change and two arrivals. At event 13 nobody else heard Vesper announce a meeting place. A companion heard each of the other 16 spoken lines. Vesper switched to Qwen after Muse Ember hit its output limit. Matching explicit names and English phrases leaves indirect references uncertain. The controlled results explain which interruptions are avoidable. They do not show a higher live delivery rate or faster individual turns.

I also measured the gaps between consecutive events for the same character. The median gap between two moves was 6.71 seconds in the baseline (42 pairs) and 7.38 seconds in the final game (49 pairs). After speaking, the median gap to that character's next event was 3.19 seconds (21 pairs) and 8.39 seconds (12 pairs), respectively. These gaps include decisions to wait, rejected proposals and changes in the scene. They cannot isolate scheduler cost.

The first run reoffered chances to speak even when a player had only asked to listen after a move that never committed. The second kept opportunities for actual remarks and still let the model decline. It had about 140 seconds between starting the two gatherings and ending them, versus about 56 seconds previously. Cinder voluntarily caught up. The final run also distinguished a player walking closer from outside protection range from a guard changing a handoff. A newly blocked perception can receive one early scheduler wake. Existing normal idle and combat pacing remain.

Count each proposed step line once before it enters the queue. Later cancellations of queued lines are included in the speech numbers. A reconsidered line can be a new choice. The two kinds of loss cannot be added. The detailed JSON breaks down each first failing check. Actual receipts and event-time perception grants determine who heard the words.

This is a small live comparison with fresh rolls, different player choices, provider latency and a fallback to Qwen after two Cinder primary failures in the first run. The repository gate overlapped the first game. No other inference experiment or full checkout test ran during the second or final game. These runs do not establish a general improvement in delivery or pace. In separate same-input checks of the original and final review function, the median time per check stayed below 0.06 ms in all four scenes. Each measurement was the median of five batches of 150 repetitions of a reply, move and journey. These checks exclude model calls and storage.

## Verification

- The fast gate, including unit and contract checks and the frontend lanes, passed during the first attempt. After subsequent changes the focused command `uv run pytest tests/unit/kernel -k "lantern or shipment" -o addopts="" -q -rs` passed 557 tests, including 26 new regressions. The two skipped tests require opt-in local inference.
- Final repository Ruff checks and format check passed, as did mypy on 234 source files. No GitHub Actions tests were requested.
- Each fresh database started empty with 39 migrations. The real host, player workers, event projection, configured OpenRouter routes and visible board ran locally. Each replay was checked against the source game, all speech grants, desktop and phone layouts. The full integration suite was outside this change. The game saves and transcripts remain local.
