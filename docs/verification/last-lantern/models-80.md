# Last Lantern model comparison

30 December 2026 · Scenario Lab and Princess Escort · Six autonomous players

The [previous escort](fair-79.md) used GPT-OSS 20B for Cinder and as Serev’s backup. This run used Gemini 2.5 Flash-Lite in those slots and Muse Glimmer 1.5 30B through LM Studio as the final local route. All other primary and secondary choices matched. The baseline save remained intact.

**Elara reached the quay safely.** The crossing and final assembly checks passed and the six seats finished the closing scene. Cinder explicitly declined at entry 15 and later came within one tile of the group. Meeting at the destination does not imply accepting the assignment.

## Model selection

I compared three new OpenRouter routes with the director’s real proposal parser, Cinder and Serev’s cards, two seeds and both inn and road menus. There were eight independent proposals per model. The small screen measured speed and usable decisions. It did not establish conversational quality.

| Candidate | Valid | Median time for valid decisions |
| --- | ---: | ---: |
| Gemini 2.5 Flash-Lite | 8/8 | 0.53 s |
| Mistral 5 Nano | 6/8 | 1.47 s |
| Mistral 5 Flash | 8/8 | 2.88 s |

The [OpenRouter listing for Gemini 2.5 Flash-Lite](https://openrouter.ai/google/gemini-2.5-flash-lite) quoted $0.10 per million input tokens and $0.40 per million output tokens at the time of the run. The server selected `google/gemini-2.5-flash-lite`. The user can change the preset choices.

## Local fallback

The RTX 5070 Ti Laptop GPU reported 12,227 MiB of VRAM in total, 11,738 MiB used and 207 MiB free before testing. The driver accounts for the remaining space. LM Studio already had the 10.74 GB 3.1 bpw Glimmer file loaded with a context of 216,576 tokens and four parallel slots. No models were loaded or unloaded by the test and no global LM Studio settings were changed.

Short chat probes returned no usable answer at the generation limit with seven configurations, including no effort, zero reasoning tokens and low effort with a small budget. The loaded template did not honor these controls as expected. The LM Studio adapter for this family requests the final answer directly through the local completions endpoint. It escapes reserved delimiters and preserves the director’s schema. Partial generations and responses containing channel markers fail closed.

Three separate full player prompts returned valid decisions in 4.78, 7.08 and 7.20 seconds. A separate recovery check marked both hosted choices as cooling down in memory and verified a real local result after 1.61 seconds. The live escort used ordinary provider responses throughout. No live failures, player actions, rolls or outcomes were scripted.

## Scenario Lab

The operator harness used six concurrent proposals per round. The first six trials used seeds 1701–1703 with three rounds per seed in each setting. The seventh rotated models through all 36 player and model pairings using seed 1701. An unusable proposal could retry once in these controlled trials. The eighth trial observed the separate disposable live game. All eight trial hashes matched the retained data and the base snapshots remained unchanged.

| Condition | Valid actions | Lines proposed | Winners | Walking winners |
| --- | ---: | ---: | ---: | ---: |
| Inn | 49/54 | 41 | 9 | 0 |
| Road | 49/54 | 30 | 9 | 3 |
| Rotation | 36/36 | 24 | 6 | 2 |

Gemini won two of the fixed road contests. In the fixed seats Gemini returned only 11 usable decisions out of 18, compared with 6 of 6 in rotation. Of the ten unusable decisions overall, Gemini accounted for seven, Qwen two and Tencent one. In 18 of 24 rounds a later bid beat the earliest spoken bid. The hosted lab used primary routes only. Its words did not enter the escort.

## Live results

The six started a new game in a new world with the activity scheduler and fair speaking turns enabled. Each player chose independently. The spectator expanded the map and recorded the feed. The provider observations below count attempts including fallbacks, separately from dialogue delivery.

| Route | Usable calls | Median of usable calls | Player lines heard |
| --- | ---: | ---: | ---: |
| Gemini 2.5 Flash-Lite | 51/56 | 0.53 s | 1 |
| DeepSeek V4 Flash | 48/48 | 1.17 s | 3 |
| GLM 5.3 Flash | 45/46 | 0.98 s | 6 |
| Muse Ember 1.1 | 41/42 | 1.64 s | 1 |
| Qwen3 30B | 47/53 | 1.70 s | 2 |
| Tencent HY4.1 Flash | 9/11 | 1.66 s | 1 |
| Muse Glimmer 1.5 30B | 9/12 | 11.42 s | 2 |
| Muse Spark 1.3 for the DM | 5/5 | 1.47 s | — |

There were no GPT-OSS or Gemma calls in this game. In the previous escort, 18 of 23 GPT-OSS calls succeeded at a median of 2.16 seconds and 24 of 33 Gemma requests succeeded at 1.24 seconds. Glimmer took up to 17.78 seconds during the new game. It produced three invalid decisions with no recorded token-limit failures. The slow local path is a real tradeoff.

All 261 hosted escort responses reported cost, totaling $0.07874 compared with $0.07116 for the prior escort. The sum excludes the lab, model selection probes and local power. Whole-game cost increased even though Gemini itself is inexpensive. Workload, choices, retries and model mix varied.

| Game metric | Previous | This run |
| --- | ---: | ---: |
| Time from first entry to Elara's arrival | 134.0 s | 148.4 s |
| Director time to regroup | 185.2 s | 199.7 s |
| Full game with closing scene | 260.2 s | 242.8 s |
| Player lines delivered | 19/57 | 16/54 |
| Stale choices | 5/57 | 21/54 |
| Yielded / repeated | 23 / 10 | 15 / 2 |
| Lines delivered during movement | 3 | 3 |
| Explicitly linked replies during movement | 0 | 1 |
| Mean observation / scheduler delay | 346 / 208 ms | 402 / 273 ms |
| Mean host process CPU / whole machine CPU | 2.4% / 26.8% | 2.6% / 42.4% |

The closing scene finished in 43.1 seconds. The prior run reached its 75-second closing limit. Travel and regrouping both took longer this time. Neither the total duration nor the machine CPU difference isolates a model effect.

Of 21 stale choices, ten were walking remarks. Six lost audience compatibility, two encountered range changes, one lost coverage and one encountered arrival. The remaining eleven broke down into five audience changes, four coverage changes and two changes to the escort. A fast response can still go stale. The same run recorded 15 yields and two repeated choices, bringing the total with 16 delivered lines to 54. These counts are distinct from invalid model responses.

## Replay landmarks

- Cinder spoke via Gemini at 12 and declined the job at 15. Vesper heard the remark and joined the escort later.
- Glimmer supplied Serev’s line to Lark at 26. Lark heard it. Serev joined at 32.
- Nera spoke at 56. Torren answered that line at 60, Nera guarded Elara at 61 and Torren’s evasion roll of 16 produced 17 against 10 at 63. The encounter ended without requiring combat.
- Elara invited companions to gather at 65. Lark answered that invitation during movement at 85, about 35 seconds later. Elara heard her and arrived at 88.
- Cinder answered Lark’s remark at 112 with a Qwen line at 113. Vesper spoke through local Glimmer at 114 and Cinder heard her.

All four explicitly linked remarks matched the earlier speaker and line digest and had hearing records in both directions. Speaker intent and understanding cannot be inferred from matching text alone.

## Verification

The browser and authenticated host agreed on 114 unique entries and 95 listener records. All 19 spoken lines appeared on the live map. Chromium checked every replay frame, the walking shortcut, dialogue filtering, search and all 24 lab rounds at 390 and 1,440 pixel widths. The 36 served UI files matched the isolated production build byte for byte. Private transcripts, trial inputs, credentials and model traces are outside version control.

1,780 Python unit and contract tests passed with three opt-in inference skips. All 17 focused PostgreSQL integration tests and 108 frontend tests passed. Ruff, formatting, mypy, ESLint, the production build and Compose configuration validation passed. Verified 114 replay entries, 95 hearing records and all eight trial hashes. No GitHub Actions reruns. No storage or packaging contracts changed. The full database matrix and wheel checks were outside this run.

### Repeat the checks

- Run `uv run pytest tests/unit/kernel/test_lantern_glimmer.py tests/unit/kernel/test_lantern_routing.py` and `npm --prefix frontend run test -- LanternRouting`.
- Load the local model and check the exact ID with `lms ps`. Set `TTDM_LM_STUDIO_FALLBACK_MODEL` in your [private settings](../../OPERATIONS.md#openrouter-defaults-and-artwork). Use the server on port 1234.
- On a new host with `TTDM_LANTERN_RUNTIME=activities`, open **Last Lantern**, choose **Use six different models** and review the primary and secondary choices before preparing the six. To match the measured overrides, select Muse Spark 1.3 for the DM, GLM 5.3 Flash as backup for the DM, Lark and Nera, Gemini for Serev and Qwen for all remaining secondaries.
- Start **Play the princess escort** and use **Expand map**. The **Company** panel identifies the last provider. A live run may spend credits. The separate hosted lab used a local observation harness and retained private data. Neither exact model output nor identical timings are guaranteed.
