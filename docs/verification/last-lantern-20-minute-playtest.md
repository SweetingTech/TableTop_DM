# The Last Lantern 20-minute playtest

On December 5, 2026, four separately authenticated Chromium sessions played for
1,200.016 wall-clock seconds on the local Docker stack with PostgreSQL and Redis.
The player intents were scripted. All four characters began at the pub and walked
to the quay, smithy, and clinic within one city map. The app image used the
[reviewed Library revision](https://github.com/SweetingTech/TableTop_DM/pull/176).

| Character | Browser actions accepted | Attempts | Observed outcome |
| --- | ---: | ---: | --- |
| Nera | 29 | 31 | Accepted the crew quest. A missed browser action left her a square short. A typed operator recovery moved her to the clue, selected the boat route, and defeated the pursuer. |
| Torren | 23 | 29 | Asked the smith to reinforce the axe and guarded. Six equipment commands were rejected. |
| Lark | 29 | 29 | Sought a healer, posted three buy offers, and spoke with Serev in the clinic. |
| Serev | 29 | 29 | Healed Lark from 5 to 9 HP. His stand-in spoke once, then the player resumed control. |

## Verified behavior

- The clock reached game second 1,199 during the measured window. The gardener
  completed a 600-second offscreen activity.
- The first raid completed at second 180. The recovered boat choice set
  **Harbor abandoned** at second 422 and enabled a follow-up raid at second 540.
  Salt stocks fell from 8 to 6 to 4.
- The clinic pair received each other's dialogue. The smithy and quay viewpoints
  did not receive it.
- DM Books and Lore each returned a private citation to printed page 15.
  A player request to search the private Library returned HTTP 403.
- The 110 accepted browser actions had unique event IDs. Median command round
  trip was 656 ms and p95 was 2.46 s. Durable replay verified, and an exact retry
  returned its original event with one ledger occurrence.

## Follow-up work

- AI DM planning blocked with `operator_provider_unavailable` when using
  both LM Studio Bonsai and Ollama Gemma. Both tasks retained zero execution
  receipts. The world clock and player actions continued through the failures.
- Mend applied immediately. The 15-second casting rule remains open.
- The original quest fixture omitted the movement objective's city zone, so
  the objective stayed at 0/1. A separate corrected browser run completed it
  and claimed the 7-gold reward.
- The typed operator recovery and the quest retest are outside the browser
  totals above. The authored story and scripted player choices supplied the
  plot direction for this run.
