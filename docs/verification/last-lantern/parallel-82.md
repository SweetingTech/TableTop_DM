# Two conversations at Wardens’ Quay

30 December 2026 · Scenario Lab and Princess Escort · Orderly 82

## What the live game established

All six volunteers reached the quay with Elara in 3 minutes 31 seconds.
The game ended on its own after 116 entries. Nera scouted the roadblock
at 50. Lark rolled 11 for a negotiation total of 12 against 8 at 69,
which secured passage. Nobody chose a player action or wrote dialogue
during the game.

The two requests below overlapped for 1.375 seconds in the host's
submission path. The ledger orders the two receipts about 15 ms apart.
Each pair held its own speaking turn. Both listeners received the text.

| Entry | Speaker | Chosen listener | Other people who clearly heard the line |
| --- | --- | --- | --- |
| 100 | Lark | Elara | Cinder, Nera, Serev and Vesper |
| 101 | Nera | Serev | Cinder, Elara, Lark and Vesper |

Entry 101 encountered the sound of entry 100. The kernel recorded
five clear and four indistinct outcomes for the other nine characters
tracked by the host. These are outcomes with the noise present.
They do not establish how many people would have understood the line
in silence. Both remarks used normal volume. The earlier grants stayed
fixed when Nera started speaking. The map presents the ordered receipts.

Across 23 player and NPC lines, we checked 206 grants for those characters,
excluding each speaker. All 91 partial grants withheld the words and
substituted the indistinct sound summary. All 115 direct grants were
consistent with the map. The host's witness lists matched the ledger
on all 23 entries. Hearing grants establish access to words, never
agreement or understanding.

## What still failed

| Player | Delivered | Yielded a turn | Stale |
| --- | ---: | ---: | ---: |
| Nera | 6 | 3 | 4 |
| Torren | 4 | 2 | 4 |
| Lark | 4 | 1 | 1 |
| Serev | 0 | 3 | 4 |
| Cinder | 3 | 4 | 5 |
| Vesper | 2 | 0 | 0 |

Of 52 player speech choices, 19 landed, 14 yielded, 18 went stale
and one was a repeat. The stale rate rose to 34.6% from
[24.5% in the previous run](continuity-81.md). Two single games
cannot isolate a cause for the difference. All 12 directed lines
that landed reached their intended listeners. Five lines accompanied
confirmed steps. Six replies selected a source the speaker had heard
and reached the original speaker, including Lark's moving reply at 60.

Eleven stale choices followed movement. Five involved an unidentified
audience change, two intervening conversation, two guard coverage,
one range and one escort state. The other seven were two listener
checks, two coverage changes, two escort changes and one conversation
change. The count excludes proposed step remarks that never queued. Out of
45 proposed lines paired with a step, 25 reached the queue and five
received both movement and speech receipts.

Serev heard 17 lines and selected seven speech actions. Three yielded.
Two failed the walking audience check, one the conversation check and
one the escort check. His three yielded proposals were two group calls
and a coordination attempt addressed to Nera. His silence does not
show a character preference.
An ambiguous or sensitive line can still be interrupted by a changing
crowd. A separate pair can still hear a warning or a public call.

The host averaged 223 ms of scheduling delay, 395 ms per observation
and 1.76 seconds per model operation during this run. Local verification
ran concurrently. The hosted escort meter recorded $0.0724 across 221
priced responses, excluding the separate Lab runs and local power.

## Controlled comparison

The same six and [model routes](models-80.md) produced 131 usable
choices in 144 probes. Cinder used Gemini 2.5 Flash-Lite as primary,
Serev used Tencent with Gemini as backup, and LM Studio Glimmer was
available for local recovery. The Lab used parallel proposals with
real model responses and no prescribed listener or wording.

| Lab conditions | Valid | Speech bids | Admitted | Admitted with step |
| --- | ---: | ---: | ---: | ---: |
| Inn | 48/54 | 39 | 10 | 0 |
| Road | 47/54 | 31 | 9 | 1 |
| Rotating seats | 36/36 | 23 | 6 | 2 |

In the third inn round on seed 1702, Torren addressed Nera and Lark
addressed Cinder. Both pairs won in the same round. This was the only
two-pair round out of 24. A group call or a shared participant still
requires turn taking.

We replayed those two model proposals in a separate in-memory trial
with their measured response offsets, 0.703 and 0.953 seconds. At one
tile both normal voices were clear to the intended listeners. At two
tiles Cinder heard Lark indistinctly during the overlap. Removing the
first voice or raising Lark's voice to loud restored clear hearing.
Distance and volume were controlled test inputs only. All nine trial
hashes matched their results, and the initial snapshot hashes were
unchanged across the Lab trials.

## Verification

The checkout was `C:/Users/dougl/.codex/worktrees/ttdm-51-scenes/TableTop_DM`
on JazzyGo, based on `dc5fa7b`. The source in this change was tested
before adding this report. The host used a fresh isolated PostgreSQL
database, 39 migrations, an empty ledger and the activities scheduler.
Playwright opened the board and expanded the map. A local offline
replay check matched every entry's time, position, speaker, words and
listener list. Navigation checks covered the opening, both overlapping
remarks and the ending. Private transcripts and credentials stay local.

- `uv run python scripts/test.py fast` passed lint, formatting,
  1,837 Python tests with three skips, 108 frontend tests and the build.
- `uv run mypy kernel persona cognition population experiments domains identity infra main.py`
  passed on 244 files.
- 30 PostgreSQL integrations passed with `TTDM_INTEGRATION=1` across
  agent creation, agent play, escort restart, transaction reuse, spatial
  grants, conversation restart, sleeping observers, projector ordering
  and speech history. The full integration matrix was outside this run.
- The [parallel dispatch tests](../../../tests/unit/kernel/test_lantern_parallel.py)
  exercise concurrent entry to submission, shared participants, a moving
  bystander and retained speech intent.
- The [acoustic tests](../../../tests/unit/tabletop/test_live_acoustics.py)
  cover isolation, expiry, room noise, voice strength, frozen masking,
  replay and duplicate commands.

The multi-round provider harness and browser recordings are local.
The repository includes the deterministic regressions. No GitHub
Actions rerun was requested. Briarford remained on hold.
