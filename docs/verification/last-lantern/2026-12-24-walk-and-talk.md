# Princess escort, walking conversation and voluntary regrouping

Four fresh runs used Torren, Vesper, Lark, Serev, Cinder and Nera in the same
harbor with the same model selections and backups. Each started from an empty
database, ran in the expanded map, and used the in-game director. No operator
chose a move, line, assignment, rally, outcome or ending. These are independent
model decisions and dice rolls. They do not measure a fixed-seed speedup.

## What failed

The old adapter ignored words attached to a movement choice. The separate
social prompt ran on only some continuing steps. Allowing an explicit remark
with a movement choice exposed three other causes of discarded lines.

- The comparison included scenery and bystanders beyond normal speech range.
  A change in inspection detail could also look like a change of listener.
- In Vesper's observation, a single step changed Rusk's scene reference from
  `subject-8` to `subject-7`. The same thing happened to the companions.
  A scoped comparison key now follows a visible, identified person across
  those changes without linking unidentified figures.
- The scheduler treated someone composing a reply as if they had spoken.
  A ready line now goes through normal audience reservation and turn checks
  even while another player thinks. An actual intervening warning still
  invalidates it. Arriving on the first step retires a pending route remark.

## Results

A player counts as gathered only on Elara's tile or one cardinal step away
at her level and in her zone. Guard membership, verbal claims and travel
plans do not count as attendance. The host allows time for people who chose
to meet without giving anyone else their private plans.

| Build | Active seconds | Elara safe at | Gathered at end | Player lines | Stale speech | Walking lines | Ledger entries |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| [Previous test](2026-12-23-speech.md) | 233.91 | 164 s | 5/6 | 30 | 24 | 0 | 136 |
| `c7618f3` paired choices and meeting plans | 288.24 | 220 s | 6/6 | 36 | 47 | 0 | 171 |
| `c021479` classified scenery | 261.61 | 172 s | 6/6 | 28 | 38 | 1† | 155 |
| `1ac21f2` stable listener keys and arrival check | 240.52 | 146 s | 6/6 | 32 | 42 | 2 | 145 |
| `9248e26` ready remarks and meeting rechecks | 330.06 | 214 s | 6/6 | 39 | 46 | 7 | 153 |

† The one paired line in the scenery run came **after arrival** and announced
a departure for the place already reached. This was a failure. The later
builds check for that transition.

In the third run, only four formally volunteered. All six gathered. The
ledger and live walking counters agreed on these two exchanges.

| Player | Step | Speech | Next step | Other player present in listener grants |
| --- | ---: | ---: | ---: | --- |
| Lark | 129 | 131 | 133 | Torren |
| Torren | 132 | 134 | 135 | Lark |

Lark continued 6.3 seconds after speaking and Torren continued 2.2 seconds
after speaking. Both were heading toward the quay. The two remarks and
the steps have separate receipts. All 36 speech events in this run matched
160 listener links. The first two runs matched 40 lines to 209 links and
33 lines to 170 links respectively.

## Final game

Torren negotiated passage at entry 63 with a 13 against 10. The group
waited at the causeway. Elara reached Wardens' Quay at entry 114. The
first frame with **all six within one step** was 147. Nera, Torren,
Serev and Vesper finished on her tile. Lark and Cinder finished one
tile north. The director ended the game without intervention.

The final ledger had 83 player moves, 43 spoken lines including four
from NPCs, 16 escort actions and 11 guide events. All 213 direct listener
links matched. Of the seven delivered walking lines, six were selected
alongside a step and one came from the continuing-journey worker. Each
has movement on either side in that speaker's own sequence.

| Speaker | Step | Remark | Next step | Listeners with direct text |
| --- | ---: | ---: | ---: | ---: |
| Torren | 40 | 42 | 44 | 2 |
| Nera | 45 | 46 | 49 | 1 |
| Torren | 51 | 54 | 56 | 5 |
| Lark | 78 | 79 | 95 | 1 |
| Cinder | 123 | 125 | 126 | 5 |
| Nera | 130 | 131 | 133 | 3 |
| Lark | 143 | 144 | 145 | 2 |

Talking during a trip still takes separate submissions. The next step
followed six of those lines within 4.5 seconds. Lark took 47 seconds
to move after entry 79. At entry 42 Torren addressed Lark, but only
Elara and Serev received direct text. Lark had offered to cover the other
flank at 31, went back to the hearth and then came via the causeway.
At 125 Serev did receive Cinder's warning. A name in the sentence
does not guarantee delivery. One line at 144 implied arrival too early.
No spoken claim moved anyone or counted as attendance.

The ending was successful but slower than the previous test. Mean
scheduler wait was 220 ms and private observation averaged 376 ms.
The host recorded 175 discarded choices out of 316, including 46 stale
speech choices. Seven successful walking lines do not establish reliable
conversation on every trip. The three earlier games had different
decisions and outcomes. The tests do not isolate model or prompt effects.

Across 162 samples during play, whole-machine CPU averaged 19.7%
and peaked at 30.58%. The game host process averaged 2.33% and peaked
at 4.75%. The full release suites ran after play. The host recovered
from a filtered DM response, an output limit for Serev and an invalid
decision for Cinder using backup routes.

## Verification and scope

The live browser displayed the map and chat. For each game the offline
replay was checked against every committed record. Direct listeners were
compared against the event-time grants. Browser checks covered replay
selection, step navigation, dice search and the narrow mobile layout.
Private saves, replay files and credentials stay outside the repository.

On the final source, the fast suite passed 1,344 Python tests and 105
frontend tests. Three Python cases were skipped. The frontend build,
lint and mypy checks passed. The focused run passed 384 tests with two
skips. No GitHub Actions reruns were requested.

The local gates exposed a restart failure when multiple sessions started
within a single clock tick. The regression freezes time through successive
continuations, then adds an unrelated session with that same timestamp.
Only the verified parent chain can disambiguate a tie. No migration is
required.

The release also incorporates the earlier A2A card, operator header,
Qdrant readiness, reference cookie and pytest path changes from #208–212.
Cleanup removed 33 stopped test containers, four retired test networks
and eight superseded TTDM image tags. All 148 Docker volume names and all
13 other container IDs were retained at cleanup time.
