# The princess escort with Tencent HY4.1 Flash

The six delivered Princess Elara safely and regrouped twice. All ten
player lines opening with a companion's name reached the named person.
The previous run had one successful opening address out of two.
Serev's replacement primary completed 59 calls without a provider error.

## Where the 44 stale speech choices came from

The [previous pair of runs](2026-12-25-gathering.md) increased from 28 to 44
stale lines. Interruptions during walking checks rose from 12 to 31.
Other stale lines fell from 16 to 13. Those changes account for the
increase of 16. The number of lines queued alongside an accepted move
increased from 21 to 37. The checks also cover background drafts on an
existing journey, so the two counts do not measure the same set.

| First reason a speech choice expired | Previous | This run |
| --- | ---: | ---: |
| During the step check | 31 | 12 |
| New conversation | 8 | 7 |
| Changed guard coverage | 2 | 5 |
| Changed audience | 2 | 3 |
| Changed escort state | 1 | 2 |
| Call moved out of clear range | 0 | 1 |
| **Total** | **44** | **30** |

Of the 31 previous step interruptions, 13 involved a changed audience,
10 a changed escort, three guard coverage, two new conversation and one
each a pause, an arrival and an unexpected step. The earlier counters
recorded only the first failed check. They cannot tell how many were
predictable from the player's own step. A provider failure before a model
selects speech cannot itself be one of those 44 choices.

## What changed in the host

The prompt used to offer speech on most steps, including while another
player considered a reply. A remark could describe a minor progress
update. It then had to survive a comparison with the pre-step scene, even
when the expected move itself changed the speaker's distance to Elara.

The player can now weigh estimated changes in voice and proximity for
each first step and decide whether there is anything new to say. A
successful move makes the next observation due immediately. Only a fresh
view and a separate authorized receipt can deliver the remark. The host
can recognize a change of reach around a stationary visible traveller
or a step away from a stationary, continuously identified bystander.
A new listener, a warning, an injury or a lost addressee can still
interrupt. There is no extra inference call, group barrier or fixed line.

This run verified one predicted escort change and used no bystander
exception. Twelve step interruptions remained. They involved three
escort changes, two audience changes, two coverage changes, two
conversation changes and one each for an arrival, a pause and a
different step. Fewer attempted remarks explain part of the decrease.
The game queued 12 lines with movement. It delivered three walking
remarks and all three reached other players. The previous run delivered
five. The data do not establish improved walking conversation volume.

## Player pace and speech

| Measurement | Previous | This run |
| --- | ---: | ---: |
| Active seconds | 264.95 | 271.25 |
| Committed player events per minute | 26.50 | 28.53 |
| Median seconds between the same player's events | 9.25 | 8.40 |
| Mean observation time in milliseconds | 322 | 352 |
| Mean scheduler wait in milliseconds | 185 | 211 |
| Mean model time in milliseconds | 1,678 | 1,492 |
| Mean dispatch time in milliseconds | 196 | 364 |
| Selected speech | 76 | 68 |
| Delivered player lines | 31 | 37 |
| Clear to another player | 31 | 35 |
| Stale choices | 44 of 76 (57.9%) | 30 of 68 (44.1%) |
| Completed tracked commitments | 5 of 5 | 6 of 6 |

The 68 choices reconcile to 37 committed lines, 30 stale drafts and
one repeat. Both runs had zero submission retries. Observations and
dispatch took longer even though overall player throughput increased.
The median pools successive gaps within each of the six players' own
recorded events. It excludes the DM and world events. Per-operation
timings can overlap. Local tests ran alongside both games.

## Provider results

Only Serev's primary changed. The same six, DM and backup selections
were checked against the previous table before play. No one supplied
player decisions. The model, prompt and validation code changed together.
These are live outcomes with different rolls and choices.

| Model | Prior two runs, failures / attempts | This run, failures / attempts |
| --- | ---: | ---: |
| Nemotron 3.5 Lightning | 9 / 50 | unused |
| Tencent HY4.1 Flash | unused | 0 / 59 |
| Qwen3 30B A3B Instruct 2507 | 3 / 68 | 0 / 62 |
| GPT-OSS 20B | 1 / 200 | 2 / 54 |
| GLM 5.3 Flash | 0 / 143 | 0 / 55 |
| DeepSeek V4 Flash | 0 / 118 | 0 / 50 |
| Muse Ember 1.1 | 0 / 128 | 0 / 60 |
| Muse Spark 1.3 | 1 / 8 | 0 / 4 |
| Local Gemma 3 4B | 0 / 7 | unused |

Counts include backup attempts across seats. Serev's earlier Nemotron
errors and the GPT-OSS errors were output limits. Lark's earlier Qwen
failures were timeouts. The earlier DM failure was a filtered response.
In this run Cinder's GPT-OSS route hit two output limits. Qwen handled
nine backup calls. Serev never needed GPT-OSS or Gemma.

Serev took 12 direct steps to Elara's tile. Previously he took 15,
reversed twice and stopped one step away. He spoke five times in each
game. From the first recorded event, his first move took 65.01 seconds
versus 28.37 previously. His own median event gap rose from 8.30 to
11.40 seconds. The result supports using Tencent for reliability.
It does not demonstrate faster individual decisions.

## Replay landmarks

- Nera hit the road captain at frame 45. Her negotiation failed at 55.
  Torren missed at 59. Nera's distraction succeeded at 62 with a 19
  against a target of 10.
- All six were in range when the group left the crossing at 94.
  Nera asked Serev about going south at 97. His reply at 104 reached her.
- The traveller reached the quay at 109. At 138 the last player was
  within one step. Serev was on the quay itself. The director ended
  the outing without a human action.

## Evidence

The [browser and replay capture](moving-speech-browser.json) records the
watched build `7fd2bfbd53acd77cfb8ea80a7750fa800e98e4c2`. All 144 frames were checked.
The 41 speech records matched 219 event-time listener grants. The
offline map drew 195 links to visible endpoints. Dashboard checks covered
the speech bubble, named listeners, replay position, keyboard control
and the 390-pixel mobile layout. Private transcripts remain local.

After the game, a stricter guard retained any named bystander in the
line, including non-party names outside an opening address. No bystander
exception was used in this game. The [focused JUnit results](moving-speech-tests.xml)
and [local verification output](moving-speech-checks.txt) cover the final
code `b23bff5228a2ad4cf7a49382e087fac961118999`. The final guard was tested locally
without a second paid game. The full PostgreSQL integration suite
and GitHub Actions were skipped. Fourteen relevant PostgreSQL tests ran.
