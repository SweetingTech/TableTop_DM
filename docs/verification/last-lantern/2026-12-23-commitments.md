# Princess escort follow-through review

## What the original nine mean

The [previous run](2026-12-23-escort.md) saved 20 accepted speeches with
a structured follow-up and 11 immediate executions. The difference is nine
**uncredited** plans. It cannot establish nine broken promises.

I matched the speaker and text of all 156 replay entries to the original
PostgreSQL scene. None of the 141 player proposal receipts kept the
director's optional follow-up field. The old private checkpoint contained
the counters but no history of consumed plans. The ledger records events,
including spoken words, separately from private intentions.

For each of the 36 player lines I located the speaker's next committed
event. In 30 cases that event was a physical or escort action, in one it
was another line, and in five the speaker had no later event. In eight of
the 30 action intervals, event-time witness grants showed the speaker
heard someone else before acting. The frame pairs below locate those
interruptions. They do not identify the nine missing plan records or
prove which messages were in a particular model observation.

| Speaker | Speech → next action | Intervening speech received |
| --- | --- | --- |
| Serev | 15 → 31 | 16 |
| Cinder | 60 → 63 | 61 |
| Torren | 66 → 68 | 67 |
| Cinder | 85 → 90 | 89 |
| Cinder | 101 → 116 | 104, 110, 112 |
| Nera | 109 → 114 | 110, 112 |
| Serev | 110 → 117 | 112 |
| Vesper | 112 → 125 | 118, 120 |

The old director removed a plan before checking the new view or receiving
an action receipt. A new voice, a change in escort spacing, a lost action,
a change of leg or a failed submission could interrupt the automatic path.
Choosing the identical action independently then earned no credit.
For example, Vesper spoke about closing the gap at frame 112. Elara arrived
at 115 before Vesper's step at 125. An obsolete plan can reasonably end.
An accepted negotiation can also fail its roll, as Cinder's did at 63.

### Reproducing the missed credit

I loaded the earlier `company.py` and `intent.py` from `b1d2f8a` and compared
them with `aab9816` using the same small test fixture. The speaker selected
the offered shield action alongside a spoken line. Each turn included a
JSON save and reload. A simulated peer accepted exactly one shield action
in each case. This is a controlled test, separate from the live campaigns.

| Interruption | Earlier credit | Current credit |
| --- | ---: | ---: |
| None | 1 | 1 |
| New companion speech, then the same choice | 0 | 1 |
| New speech, a provider failure and then the same choice | 0 | 1 |

In the last case, the older director dropped the reminder after the failure.
The new director offered the original plan and the alternatives on both
decisions. Neither the pending plan nor its history appeared in the public
table response.

## What changed in `3359481`

- A confirmed line can carry one self-selected, eligible follow-up. The
  automatic attempt is single use. A change in conversation or a definite
  pre-submission interruption allows a fresh choice. A missing receipt
  after dispatch ends the attempt as unconfirmed.
- A player can take a different action, wait or select the same action
  again. The private host records how each plan ended. Only a matching
  receipt counts, including the first step of a selected journey.
- A nearby speaker can draft a line while others consider ordinary actions.
  Direct replies and closing exchanges can wait for a fresh view. The host
  still discards speech that is unsafe to deliver after the scene changes.
- Recovering from a world action no longer cancels a seat's delay. The
  host also checks the controller's due time in its existing database
  snapshot. All eight old retries were declined observations. The old
  error code did not identify which readiness check rejected each one.

The regression suite covers these paths in
[test_lantern_commitments.py](../../../tests/unit/kernel/test_lantern_commitments.py).
The raw saves, authenticated traces and replay stay local.

## First watched rerun

On a new table, all six volunteered. Nera failed an evasion check at
frame 53 with a 2, total 4 against 8. At 55 Torren negotiated passage
with a natural 20. Everyone was in reach at departure (80). A volunteer
remained within two steps throughout the final leg to arrival (98).
Everyone gathered within one step by 136. Five ended on the quay with
Elara and Serev stood one step away. The session ended on its own at 142.

| Player | Immediate | Chosen again | Different action |
| --- | ---: | ---: | ---: |
| Torren | 1 | 0 | 0 |
| Vesper | 3 | 0 | 0 |
| Lark | 1 | 1 | 1 |
| Serev | 1 | 0 | 0 |
| Cinder | 1 | 0 | 1 |
| Nera | 0 | 1 | 0 |

Nera heard another voice and chose to join again. Lark reconfirmed a route
after a spacing check. On separate occasions, Lark and Cinder reconsidered
the East Causeway route at the escort boundary and chose something else.
These are the observed prompts for reconsideration. They cannot tell us
the players' private reasoning.

The first build had zero ordinary retries and seven projection waits.
Serev used the local fallback for seven decisions. The first build held
the speaking slot during silent submissions. It withheld fewer stale
drafts overall but the share rose from 33/73 to 20/42. Six reflected new
conversation, six changes in audience, six coverage changes and two
changes in the escort. The first build also included recovery in its
656 ms average scheduler figure. That figure is not comparable with the
older 430 ms reading.

The next build frees the speaking slot before a silent submission, checks
for an intervening line before drafting, keeps unsuccessful exchanges open,
and retires the handoff check at the end of the escort. Readiness time is
reported separately. A step can survive an unrelated change of turn only
on an identical private scene and action list.

## Final watched rerun

The second build, `aab9816`, ran for 270.61 seconds and stopped naturally
after the closing scene. No person selected a player action. All six
volunteered by frame 13. Elara was safe at 114. All six gathered within
one step by 149. The last entry was 154.

| Observation | Previous | First rerun | Final rerun |
| --- | ---: | ---: | ---: |
| Active time | 303.42 s | 281.73 s | 270.61 s |
| Arrival | 209.05 s | 182.95 s | 194.06 s |
| Ledger entries | 156 | 142 | 154 |
| Immediate actions / offers | 11/20 | 7/11 | 7/11 |
| Reconfirmed and executed | Unknown | 2 | 1 |
| Player lines delivered | 36 | 22 | 27 |
| Stale drafts / speech choices | 33/73 | 20/42 | 20/48 |
| Stale percentage | 45.2% | 47.6% | 41.7% |
| Stale decisions of all types | 158 | 164 | 170 |
| Ordinary retries | 8 | 0 | 0 |
| Projection waits | 12 | 7 | 10 |
| Mean time to observe | 374 ms | 362 ms | 375 ms |
| Mean observation request | 278 ms | 255 ms | 236 ms |
| Mean scheduler wait | 430 ms | Includes recovery | 216 ms |

The final host measured 103 waits for readiness averaging 1.56 seconds
separately from 367 scheduling samples. It recorded six concurrent seats,
37 changed-turn replies and four projection rechecks. The ten projection
waits were separate from ordinary retries. All 329 usable model decisions
were hosted. Nera's DeepSeek route hit an output limit and the host switched
to GLM without operator input. No seat had a pending error at the end.

### Coordination and limits

- Nera heard Torren offer healing at 11. She referred to it at 25 and
  announced a flank at 30. Torren heard 30 and confirmed both roles at 32.
  Nera took a protective position at 38. Torren scouted the roadblock at
  45. Nera negotiated passage at 52 with a 9 against 8. No healing was
  necessary to resolve that encounter.
- All six were within two steps at departure (76). During the 61.6-second
  last leg at least one volunteer was in range at every recorded frame.
  Vesper heard Nera request rear cover at 100 and answered at 107. This
  proves the exchange. The engine did not award a mechanical rear-guard role.
- Seven commitments executed directly. Lark chose the East Causeway route
  again after a spacing check. Nera changed an East Causeway plan and
  Lark changed a quay plan after spacing checks. Lark chose to wait instead
  of starting toward Tide Stair after new speech. All 11 plans have a
  recorded outcome and none remained pending.
- Of 48 speech choices, 27 reached the ledger, one repeated earlier speech
  and 20 were withheld. Eight had a changed conversation, eight a changed
  audience, three a changed escort and one a changed handoff. Fourteen
  committed lines survived a turn change. These checks cannot ensure
  that every sentence makes sense. At 123 Serev said he was awaiting
  arrival after hearing Elara and Torren confirm she was safe. Cinder
  was still five steps away. The line never named its subject.

The final run was 10.8% shorter than the original. It delivered fewer
lines than the original, although a larger fraction of choices succeeded.
Stale decisions outside speech increased. End-to-end observation time
was effectively flat. Different model decisions, provider load, trips and
readiness sampling prevent a controlled speed comparison.

## Verification and reproduction

Both reruns used separate, empty PostgreSQL databases with 39 migrations,
the same initial positions, and the same primary and secondary model
assignments as the original. Each table prepared its own characters.
The order was OpenRouter primary, hosted alternate, then Gemma 3 4B.
Run [the princess escort](../../LAST_LANTERN.md#the-princess-escort)
from **Ready**. Use the same model selections for a comparison. The
watched runs used the local Windows API with world and projection workers
and isolated loopback ports. Only the host's local transport port was
redirected. No model responses or player decisions were supplied.

| Seat | Primary | Alternate |
| --- | --- | --- |
| Torren | GLM 5.3 Flash | Qwen3 30B A3B Instruct 2507 |
| Vesper | Muse Ember 1.1 | Qwen3 30B A3B Instruct 2507 |
| Lark | Qwen3 30B A3B Instruct 2507 | GLM 5.3 Flash |
| Serev | Nemotron 3 Nano 30B A3B | GPT-OSS 20B |
| Cinder | GPT-OSS 20B | Qwen3 30B A3B Instruct 2507 |
| Nera | DeepSeek V4 Flash | GLM 5.3 Flash |
| DM | Muse Spark 1.3 | GLM 5.3 Flash |

The final [local checks](../../TESTING.md#portable-last-lantern) passed.
The fast gate ran 1,193 Python tests and 104 frontend tests, plus lint,
formatting and production build. The three opt-in skips passed in the
overlapping 203-test focused run with warm Gemma. Mypy covered 229 files.
The 14 PostgreSQL tests covered the convoy, agent play, transaction reuse,
four witnesses and conversation. This was a focused database lane. No
schema or durable worker changed. GitHub Actions was skipped.

For both games the expanded live map was visible and the feed updated
without browser errors. The replay API yielded unique sequential entries.
Each speaker and entry text matched the PostgreSQL scene, the final rosters
matched, and the private speech and commitment totals reconciled. Offline
Chromium verified eight sampled frames, roster labels, navigation and
roll search in each local replay.
