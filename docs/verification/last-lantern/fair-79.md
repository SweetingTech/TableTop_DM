# Speaking opportunities and walking dialogue

30 December 2026 · Fresh activity escort · Same six players

Elara reached Wardens’ Quay safely. Lark negotiated passage and the party regrouped at both checkpoints. Every player spoke at least twice. A question survived travel and intervening remarks, but the answer came after the respondent reached the destination. Faster models still had an advantage.

## What changed

Start a fresh Princess Escort on a host running `TTDM_LANTERN_RUNTIME=activities`. The default scheduler and older saved escorts keep their previous behavior. No migration is required.

A player who recently yielded to someone in earshot can get a short opportunity to finish a new proposal. A shared deadline limits the wait to 700 ms before scheduling overhead. A deterministic draw breaks ties. There is no model preference, next speaker reservation or minimum line count. A movement decision releases the player’s interest in a speaking turn. Urgent speech skips the grace period. A player can choose to listen while moving, then reconsider after a confirmed step. A compatible change in a companion’s position can pass fresh validation. A protected traveller losing coverage, a lost listener or a changed question still matters.

## Controlled checks

The [previous speaking turn protocol](speaking-78.md) used the first ready response. For a timing control, the earlier lab proposals were replayed with their recorded relative times, including retries, using concurrent contenders and simulated reading intervals. No new words were generated in that control.

- With fixed seats, GLM and DeepSeek together went from 15 of 18 wins to 10. Each model won at least once. Nine winners changed. On average, the winning proposal was ready 173 ms later than the earliest one.
- With rotated seats, GLM went from five of six wins to one. Four winners changed. The corresponding mean difference was 310 ms. Those figures measure proposal availability, not total dispatch time.
- In 60 separate scheduling checks, a controlled player step through the company turn handler and a disjoint pair’s speech both completed while a competing bid was still waiting. A fresh higher-priority proposal then won. These checks used test adapters and made no provider or database calls.

## Fresh Scenario Lab comparison

An operator harness used the Scenario Lab runner with six parallel clients. Three inn trials and three walking trials used seeds 1701 through 1703 with three rounds per trial. A seventh trial used six rotations of the models through the characters at seed 1701. The rotation covered all 36 pairings. Each prompt remained free to choose silence. The lab used the primary routes with one retry. The escort used the full fallback chain.

An earlier harness used different audience identifiers for the reading interval and the bids. The second round began too early. Its 12 partial records were retained separately and excluded. The corrected harness waited for the same audience and checked for a single winner in each round with a spoken proposal.

| Condition | Choices | Usable actions | Proposed lines | Speaking turns | Paired proposals | Paired winners |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Inn | 54 | 49 | 43 | 9 | 0 | 0 |
| Road | 54 | 50 | 35 | 9 | 12 | 1 |
| Rotated | 36 | 36 | 21 | 6 | 10 | 1 |

The earliest spoken bid lost 10 of 18 fixed contests and three of six rotated contests, measured by elapsed proposal time. GLM and DeepSeek still won 13 of 18 fixed contests and five of six rotated contests. For fixed seats alone, GPT-OSS had six unusable actions and Qwen had three. The lab recorded a mean wait of 240 ms for winning bids.

| Model | Fixed wins | Rotation wins | Live lines by actual provider |
| --- | ---: | ---: | ---: |
| GLM 5.3 Flash | 6 | 2 | 7 |
| DeepSeek V4 Flash | 7 | 3 | 3 |
| Muse Ember 1.1 | 2 | 0 | 3 |
| Qwen3 30B A3B Instruct | 3 | 0 | 3 |
| Tencent HY4.1 Flash | 0 | 1 | 1 |
| GPT-OSS 20B | 0 | 0 | 0 |
| Local Gemma 3 4B | — | — | 2 |

## Visible escort

The eighth trial observed a fresh autonomous game on an isolated PostgreSQL host. All six primary and secondary assignments matched the previous run. The characters selected their own words and actions. The map remained visible throughout the sampled playthrough. The spectator recorded 23 distinct dialogue bubbles and no browser errors.

| Measure | Previous | This run |
| --- | ---: | ---: |
| Entry count | 118 | 122 |
| Time from first event to arrival | 157.7 s | 134.0 s |
| Director time to full regroup | 187.5 s | 185.2 s |
| Closing scene | 49.2 s | 75.0 s |
| Full session | 236.7 s | 260.2 s |
| Player moves | 65 | 73 |
| Median interval between a player's moves | 8.01 s | 6.69 s |
| Mean scheduler delay | 179 ms | 208 ms |
| Mean observation | 296 ms | 346 ms |
| Mean model time | 1,553 ms | 1,501 ms |
| Mean dispatch | 260 ms | 379 ms |
| Delivered player lines | 24 of 56 | 19 of 57 |
| Yielded / stale / repeated | 17 / 9 / 6 | 23 / 5 / 10 |
| Step lines selected / queued / heard | 11 / 2 / 1 | 18 / 11 / 3 |
| Explicit links to a heard remark | 8 | 6 |
| Speech provider failures | 14 | 22 |

Movement intervals pool consecutive moves by the same player, including other activity between moves. Cinder, Nera and Torren had shorter median intervals. The others had longer ones. The new competition timer averaged 186 ms over 34 checks with a 719 ms maximum. Timers overlap. Two stochastic games cannot establish causation or guarantee unchanged latency.

Torren spoke six times, Nera four, Vesper three and the other three twice each. Five lines used fallbacks. Qwen delivered both of Cinder’s lines, Gemma delivered one each for Serev and Lark, and GLM delivered one for Nera. GLM’s share fell from 14 of 24 to seven of 19.

## What listeners actually heard

- Vesper spoke to Cinder at entry 24. Cinder picked that original remark at 52, Vesper heard the answer and Cinder joined at 54.
- Serev spoke on the move at 32. Torren asked Nera to take the rear at 60 while travelling. She heard the request. There is no verified reply to that question.
- Lark rolled 10 and 15 in the negotiation at 69. The recorded total of 16 beat 8. Elara reached the quay at 94.
- Nera asked Cinder to travel together during movement at 95. Both moved. Cinder selected that original question at 114, after reaching the quay at 111. Nera heard the answer 34.8 seconds after asking. The answer was a separate speech action. No explicitly linked reply was itself paired with a step.
- Six delivered player lines matched a specific earlier utterance through the selected speaker, normalized text digest and event-time listener lists in both directions. Four answered another player and two addressed Elara. A match shows the selected source. It does not establish comprehension.

Three walking choices went stale, two after coverage changed and one after the conversation changed. Two other stale choices involved coverage and the escort stage. Five stale choices, 23 yields, ten repeats and 19 deliveries account for all 57 decisions. Step attempts and provider failures overlap other stages and must not be added to that total.

The closing timer expired with five players recorded as having reflected. Cinder lost four GPT-OSS attempts to other speakers. Across the closing scene Cinder recorded five yields, seven repeats and seven provider failures. No closing line or decision to stay silent was invented. The group arrived sooner, but the complete session took 23.5 seconds longer.

## Verification

The authenticated host and the offline replay agreed on all 122 unique frames, names, text, positions and 131 event-time listener records. Chromium displayed every frame, the walking jump, the dialogue filter and name search. All eight Scenario Lab trial hashes matched. The lab reported its base snapshot unchanged. The separate live game retained its own ledger. Private trials, local credentials and save files stay outside the repository.

1,769 Python unit and contract tests passed. Three opt-in inference tests were skipped. All 17 focused PostgreSQL tests passed for agent creation, play, escort and transaction reuse. Ruff, formatting, mypy and three deterministic activity trials passed. The hosted comparison checked 144 choices, 36 rotated pairings and a separate 122-entry browser replay. No GitHub Actions reruns. No frontend, schema or packaging files changed. The full integration matrix and frontend and wheel builds were outside this run.

To reproduce the repository checks, run the following from the project root.

```powershell
uv run python -m experiments.activity_lab
uv run pytest tests/unit/kernel/test_lantern_fairness.py tests/unit/kernel/test_lantern_moving_speech.py tests/unit/kernel/test_lantern_speaking.py tests/unit/kernel/test_lantern_step_checks.py
uv run pytest -m "unit or contracts"
```

The activity lab command runs deterministic controls. The separate hosted model trials used a local operator harness and saved inputs. Those private data files and the local harness are outside this change. A fresh live run can produce different model choices, timings and rolls.
