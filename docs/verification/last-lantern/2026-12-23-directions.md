# Hosting a six-player escort with named destinations

On 23 December 2026 all six hosted characters regrouped at the crossing
and again within one square of Elara at Wardens' Quay. The [previous
rehearsal](2026-12-23-memory.md) had ended with Serev eight columns west
of the quay. The unassisted run on `7ca6771` resolved the original wrong
destination example and exposed a separate compass error. The follow-up
on `7cbc59b` was tested against recorded lines and controlled cases.
The original transcript and movement receipts are unchanged.

## How the wrong trip started

The old model menu used temporary route numbers. A player could speak
about an unfamiliar meeting point while choosing a different route as a
follow-up. The old check rejected a conflict only if it could parse the
words into another visible route. A group suggestion about an unseen
place returned no match and allowed the unrelated trip through.

In a controlled comparison with the previous revision `93b133a`, the
original line “We’ll meet at the East Causeway” paired with Harbor Forge
scheduled the forge automatically. The updated host kept the words and
scheduled no trip. It returned the choice to the speaker. Across all 120
orderings of a five-place menu, 600 model-facing name selections mapped
to the expected peer keys.

A named route is still a proposal. Automatic follow-through in company
play needs an accepted speech receipt, a selected route, an unambiguous
personal commitment to the same place and fresh authorization. Unknown
stops can prompt a request for directions or an approach toward a
person's last observed position. Neither provides hidden coordinates.
Questions, group suggestions and ambiguous statements can still be heard.

## What the six did

The new database had zero worlds before initialization. Setup applied
39 migrations, checked the six starting positions, and reused all seven
primary and backup model assignments. Characters had fresh sheets and
histories. The live spectator opened the expanded chat map. The only
manual gameplay control was starting the escort.

| Replay entries | Observed events |
| --- | --- |
| 1–30 | Torren, Vesper, Serev, Nera and Cinder volunteered. Lark travelled independently. Torren asked Elara for directions. |
| 24–37 | Serev named East Causeway, then moved east on a journey bearing that name. Vesper also gave directions. |
| 62–67 | Vesper and Serev took protective positions. Torren rolled 20 against 10 on negotiation and secured passage. |
| 80–95 | Vesper asked Elara to wait. All six were within two steps at departure. Serev reached the crossing at entry 95. |
| 108–126 | Elara arrived with Lark nearby. Serev announced north to the quay from (5, 0), although the quay is at (5, 4). His next step went north to (5, −1). |
| 128–143 | Serev proposed meeting at the quay, selected the correct journey and travelled south four times. At close he was at (5, 3), with Elara and the other five at (5, 4). |

Serev’s configured Nemotron route was unavailable. The host switched to
GPT-OSS and used local Gemma for four successful decisions. The
controlled reproduction did not require a provider failure.

| Measurement | Result |
| --- | ---: |
| Arrival / session end | 3m 02s / 4m 18s |
| Movement / guidance / convoy actions / dialogue | 84 / 11 / 15 / 33 |
| Player / NPC remarks | 28 / 5 |
| Selected follow-ups executed directly / reselected | 3 / 1 |
| Unconfirmed travel pairings returned for a fresh choice | 10 |
| Stale dispatches | 185 of 315 |
| Speech delivered / stale / repeated | 28 / 39 / 2 |
| Mean scheduling / observation / model latency | 248 / 424 / 1,627 ms |

The four completed follow-ups were two joins, negotiation and protection.
They were not four verified trips. The ten unconfirmed travel pairings
include statements outside the narrow declaration grammar. They cannot
be counted as ten prevented wrong turns. A high stale rate remains.
Lark also moved between the causeway and culvert before regrouping.
These results do not establish reliable travel across a long campaign.

## CPU during play

The previous test stacks were stopped and the test suite finished
before Play. Every two seconds the isolated host read Windows system
times and its own process time. Process percentages are normalized by
logical processor count. The 126 samples cover 253 seconds of active
escort time. Setup, tests and replay export are excluded.

| CPU | Mean | Median | 95th percentile | Peak |
| --- | ---: | ---: | ---: | ---: |
| Whole PC | 26.22% | 25.35% | 36.64% | 43.61% |
| Game host Python process | 2.71% | 2.68% | 3.75% | 4.10% |

Whole-machine CPU includes unrelated activity. The host figure excludes
PostgreSQL, browser, local inference service and remote work. The
previous 8.25% reading was an idle sample. The earlier overloaded run
had a five-minute observation claim expiry and simultaneous workloads,
so elapsed times are not a controlled optimization comparison.

## Why Serev still said north

A correct destination and a correct compass direction are different
checks. The first change resolved route identity while leaving the model
to interpret signed coordinate differences. The second change shows the
relative bearing and asks the speaker to reconsider a direct personal
heading that contradicts a unique visible landmark. It never supplies
a movement command. An intentional repeated choice remains possible.

In a controlled reconstruction using the 28 player lines, speaker positions
and the characters' saved landmark lists, only entry 111 triggered a
second look. The southbound version passed. This uses end-of-run personal
knowledge as a fixture and does not reconstruct event-time visibility.
A separate test of 1,152 cardinal statements across 288 offsets checked
all four compass directions. The unit test for entry 111 verifies no
initial submission and a fresh choice of the legal southbound route.

## Verification and retirement

All 143 unique replay events matched the committed scene. All 84 movement
records had player proposal receipts. The 33 remarks matched 175 direct
listener links, including 156 on-map connections. The standalone replay
passed all 143 offline frame checks, navigation and search. Browser
monitoring captured 32 bubble states with no page error.

The outbox drained all 536 events. The viewer and HTTP host exited
normally, the database shut down cleanly, and the save hash matched.
Only the aggregate findings are in this repository. The private replay
and checkpoint remain local.

The final local gate passed lint, formatting, 1,292 Python unit and
contract tests, 105 frontend tests and the production build. Three
optional Python tests were skipped and 388 cases deselected. All 36
staged frontend files matched the tracked bundle. All 14 focused
PostgreSQL integration cases passed. Static typing covered 231 Python
source files. No API, schema, access control or packaging change was
needed. Hosted tests were not requested.
