# The Missing Shipment | Six-player repeat on 16 December 2026

[Draft PR #200](https://github.com/SweetingTech/TableTop_DM/pull/200) · [First run](2026-12-16-shipment.md) · [Host guide](../../LAST_LANTERN.md#the-missing-shipment)

## Live table

The company recovered all three intact crates in **20 minutes 39 seconds**.
The first run took 34 minutes 36 seconds. Both used the same six characters.
The largest time savings came on the return journey. The company still doubled
back and sometimes acted on outdated information.

I started a separate session on a copy of the same paused harbor. The campaign,
world, branch, run, body and owner bindings, health, six player profiles and DM
profile matched. The opening placed the company at its original hearth positions.
The map and feed were visible in a headed browser. The first 896 entries were preserved in the copy. The original saves and
first shipment replay were untouched.

Each hosted player made their own decisions. The director allowed two concurrent
deliberations, just as before. No operator supplied a player action, line of
dialogue or destination. Mira's opening and thanks were authored. The DM could
select witness lines or wait. The players generated their own words and could
pass. The negotiation was a supported game action. It did not simulate a
free-form conversation with the scavengers.

## What the ledger shows

| Eastern | Entry | Committed result |
| --- | ---: | --- |
| 17:13:21 | 897 | Mira opened the job. |
| 17:13:38–17:14:02 | 898–901 | Nera asked who would join her. Lark answered Nera. Cinder asked Lark to lead. |
| 17:15:08 | 909 | All six had volunteered. |
| 17:16:32 | 921 | Vesper questioned Rusk. |
| 17:19:37 | 949 | Rusk mentioned the culvert within Torren's hearing. Serev missed that line. |
| 17:20:56 | 961 | Vesper inspected the accident. |
| 17:22:11 | 973 | Vesper negotiated for the cargo. |
| 17:22:40 | 978 | Serev heard Rusk describe the turn to the culvert. |
| 17:23:18 | 982 | Torren inspected the accident without interviewing Rusk. |
| 17:24:39 | 996 | Torren held the cart steady. |
| 17:24:49–17:25:08 | 999–1002 | Lark addressed Cinder and Torren, then refitted the wheel. |
| 17:25:17 | 1004 | Serev inspected the cargo before asking Rusk. |
| 17:25:23 | 1005 | Lark heard Cinder suggest loading the crates. |
| 17:26:09 | 1010 | Torren loaded three crates on the repaired cart. |
| 17:28:08 | 1032 | Cinder repeated a request to load the cart after it had been loaded. |
| 17:28:41 | 1037 | Serev went back to question Rusk. |
| 17:34:00 | 1099 | Torren handed over all three crates. Mira paid one gold and lit the hearth. |

Six characters received supper and provisions. No combat was necessary.
The event-time listener index confirms which lines reached each character.
Torren and Serev received the lead as hearsay before their inspections. This
sequence shows they could act on the lead. It cannot establish which detail
caused a model to choose a route. Five ultimately interviewed Rusk.

A spoken plan sometimes ran ahead of the evidence. Torren said Cinder was
loading the cargo at entry 1007. The game recorded no transfer until Torren
loaded it at 1010. A speech receipt proves only that the speaker said it.

## From Mira's offer through payment

| Measurement | First run | Repeat |
| --- | ---: | ---: |
| Elapsed | 34:36 | 20:39 |
| Time from loading to handoff | 18:47 | 7:51 |
| Total entries | 174 | 203 |
| Movement entries | 145 | 169 |
| Committed player lines | 0 | 7 from 4 speakers |
| Rusk interviews | 6 | 5 |
| Median gap between a player's entries | 45.91 s | 16.09 s |
| 90th percentile gap | 109.00 s | 89.78 s |
| Longest gap | 681.23 s | 283.08 s |

These gaps include deliberate waits. The 90th percentile uses the entry at
the zero-based index equal to the floor of 0.9 times the gap count. The
loading interval uses precise receipt timestamps rounded once at the end.
There was more movement on this run despite faster decisions. Several
travellers went back and forth between the same two sites.

## Complete session including supper

All six made a closing choice. The director paused automatically after 25:47
with the underlying session still resumable. Four ended at the hearth. Cinder
was at (2, −1) and Vesper at (4, −1). No unrelated quest was accepted or
settled. The closing chat included unsupported speculation about a watcher.
No game event established a new threat.

| Measurement | First run | Repeat |
| --- | ---: | ---: |
| Total active time | 44:50 | 25:47 |
| Entries | 203 | 255 |
| Entries per minute | 4.5 | 9.9 |
| Movement | 169 (83.3%) | 215 (84.3%) |
| Player speech | 4 | 11, across all six |
| NPC speech | 7 | 6 |
| Median gap between one player's entries | 45.39 s | 15.93 s |
| Mean scheduler delay | 31.87 s | 7.95 s |
| Mean observation request | 3.31 s | 1.10 s |
| Mean submission request | 3.37 s | 1.31 s |
| Mean player deliberation | 1.86 s | 1.82 s |
| Mean dispatch delay | 4.57 s | 1.35 s |
| Observation requests | 485 | 684 |
| Submission requests | 221 | 258 |
| Already chosen journey steps | 130 | 166 |
| Discarded stale decisions | 54 | 24 |
| Retry counter | 48 | 263 |

The director avoided 64 extra observation requests on unchanged company
history. Total requests still grew. Repeated attempts during projection lag,
other unavailable turns and extra movement remain costly. The retry counter
combines several reasons and does not measure provider errors alone. Timings
overlap and should not be added to estimate wall time.

The host offered 25 dedicated conversation opportunities. Players could also
speak on regular turns. They chose speech 32 times, with 11 confirmed lines,
including one revalidated on a different turn. Of the 21 unconfirmed choices,
six were explicitly marked stale. The counters cannot isolate the cause of
the remaining 15. Attempts, committed lines and actual listeners are separate
measures. For example, Lark heard Nera at 898, but did not directly hear
Cinder at 901. At 1005 Lark did hear Cinder.

## Changes during this run and limits of the comparison

- Before launch, six scoped reads took 0.26–0.48 seconds each compared with
  4.02 seconds for an unscoped history read on the copy. All six matched
  their expected grants, source events and command histories. This is a
  component measurement, not an end-to-end observation time.
- After receipt 949 at about 6:25 elapsed, the idle background projector
  switched to reading only the relevant source observation, current mind and
  beliefs for each listener. A separate read check on all six showed 24–38 ms
  versus 261–332 ms for loading their full projections. The game server,
  director and seats kept running. No operator chose, cancelled or repeated
  any game action.
- The six original model selections were retained. Automatic hosted model
  switches occurred for Nera, Serev, Vesper and the DM. The loaded application
  did not use offline Rules substitutes for players. Local testing ran on the
  same machine. The two sessions are observational comparisons, not a controlled
  measurement of one change.
- Later hardening in [the source commit](https://github.com/SweetingTech/TableTop_DM/commit/88d6bc5ea1839f8fe81e2b4d67f98797d1f5e341)
  distinguishes an explicit pending observation from an unavailable turn,
  rechecks a delayed draft once and includes unnamed presences and changed
  job options in speech checks. It also reminds players to verify promises
  against the current job. The running director was left alone. The live
  counts above do not measure these final changes.

## Local verification

- Ruff, formatting and mypy passed. The fast gate passed 987 Python tests,
  100 frontend tests, frontend lint and the production build. All 64 focused
  tests passed again after the final speech checks.
- The A2A regression delivered a new question while the listener's observation
  was pending. The listener discarded the outdated draft after a fresh view.
  Restart, exact retry, conversation and bystander hearing checks passed.
- A separate disposable Rules table passed the browser shipment journey.
  The visible hosted run used an independent copy. The new session spans
  entries 897–1151. Both saved archives had identical opening positions and
  the same first 896 entries. Both offline replays passed playback, final
  roster and ledger search checks in Chromium.
- No GitHub Actions rerun was requested. The full transcripts and replays
  remain in the ignored local test folder.
