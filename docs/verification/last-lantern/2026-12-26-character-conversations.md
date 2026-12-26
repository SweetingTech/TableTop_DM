# Did the six have anything to say?

All five new escorts started from empty local databases. We kept the original
character cards, the six different player models (including Tencent HY4.1 Flash
for Serev), OpenRouter first, and the configured fallback routes. No one chose
player actions, supplied remarks or forced a meeting. The live board was opened
on the host. The [browser audit](character-conversations-browser.json) includes
per-player counts, model attempts, timing, replay checks and hearing totals.
The full text, private receipts and saved games stay
on the playtest machine.

## Where 46.4% came from

In [the last two baseline runs, F and G](2026-12-26-road-dialogue.md),
the host recorded 84 speech choices. It accepted 41, refused three repeats,
discarded one obsolete remark and found 39 stale. Each stale choice has one
first failed check. In place, 11 lost the conversation to a newer utterance,
seven lost guard coverage, four saw the escort change and three saw the
audience change. After a step, ten saw a different audience, three a new
conversation and one different coverage. A warning or a listener leaving
can genuinely invalidate a line. Replaying every draft would be unsafe.

The drop in volume also started earlier. The first two runs in that report
lasted 597.05 seconds and produced 111 speech choices and 70 delivered lines.
F and G lasted 473.87 seconds and produced 84 choices and 41 delivered lines.
That works out to 11.2 versus 10.6 choices per minute, and 7.0 versus 5.2
delivered lines per minute. Both pairs lost **39** stale choices. A shorter
outing, fewer attempts and roughly the same absolute losses all matter.
Those builds and live decisions differed, so the comparison cannot isolate a
single cause.

F and G still offered 140 dedicated exchanges. Players explicitly passed
14 times. In 326 of 488 opportunities to combine walking and talking, an
overlapping discussion restricted the standalone option. Of 78 proposals
to move and talk, 50 never got a confirmed step, 28 reached the speech
queue and ten landed. The first 50 never entered the 84 speech choices.
Counting those twice, or calling every ordinary action a refusal to speak,
would misrepresent what players chose.

## Character review

The [cards](../../../kernel/lantern/game.py) feed the current seat's
identity into [escort planning](../../../kernel/lantern/coordination.py).
This preset has no per-seat talkativeness setting. A class or a high ability
score alone doesn't describe how often a person wants to speak.

| Seat | Lines in F + G | Personal context available to the player |
| --- | ---: | --- |
| Nera | 17 | A former assassin protects people seeking a fresh start. Her search for a missing crew belongs to a different job. |
| Torren | 6 | A double-headed axe, an apprenticeship and a search for a trustworthy smith give him a reason to ask for local knowledge. |
| Lark | 5 | A musician with a quick wit looks after strangers and wants a healer. The escort creates few direct opportunities to recruit one. |
| Serev | 5 | A vow to keep the company safe and a debt to a healer make risk and mutual aid personally relevant. |
| Vesper | 5 | A guide maps safe paths and has a specific bond with Cinder. Cinder need not know or reciprocate it. |
| Cinder | 3 | A survivor of a burned bridge refuses to strand others. The trail of wet prints is a separate concern. |

There was one question mark across 41 player lines. The road prompts
repeatedly asked for plans and positions. Some actors had little new
information on that subject. In A, Torren asked Cinder about finding a
smith for the axe. Cinder answered and Lark joined the conversation.
The answer stayed a character's claim. A repeated forge reference also
shows why counting remarks alone misses quality. In B, Vesper spoke to
Cinder about keeping watch and then joined the escort. Lark once spoke of
Lark as another person. We reinforced the speaker's identity in C.

F and G lack a full per-seat record of failed choices. A and B show why
we kept the cast. Serev chose two lines in A and both landed. In B he
chose 16, but nine encountered intervening speech and four failed other
freshness checks. Cinder also chose 12 lines in A despite delivering just
three across F and G. These observations mix context, timing and a different
model for each character. They don't establish a fixed personality trait
or justify a reroll.

## What the transcripts miss

Across A through E, with several successive hosts and the same cast,
the six made 249 speech choices. Of these, 143 landed and 101 went stale
(40.6%). Use the individual runs below for comparisons across builds.

| Player | Social contexts | Speech choices | Stale | Delivered | Lines with ? | Explicit passes |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Nera | 213 | 67 | 22 | 44 | 9 | 0 |
| Cinder | 272 | 49 | 18 | 29 | 1 | 5 |
| Torren | 213 | 40 | 15 | 24 | 2 | 2 |
| Serev | 261 | 32 | 18 | 14 | 0 | 3 |
| Lark | 205 | 31 | 17 | 13 | 0 | 0 |
| Vesper | 254 | 30 | 11 | 19 | 0 | 7 |

A social context means the model saw at least one clear companion and
personal context. Players can attempt speech in other situations too.
An explicit pass is one particular menu option. Other actions and silent
steps are separate choices. These columns have different denominators.

Nera contributed nine of the 12 lines with question marks. Vesper explicitly
passed seven times. Lark never chose that option, but 17 of 31 attempts
went stale. The two players have similar attempt counts and different
reasons for gaps in the transcript. An ability score change would leave
the interrupted attempts unresolved. Keep these six for comparisons.

## What changed

- A (`ea4451870e7c6c56ef15d2e0240ca80032a22135`) surfaced each player's own bonds, earlier answers
  and witnessed help. A new, nearby question can interrupt a quiet turn.
  A named personal aside may lose an identified, still visible bystander
  moving away. It cannot gain new listeners or lose its recipient. A bare
  voice selector is invalid dialogue.
- B (`40c7d0215484a8e90010e77afc5270f225b0daaa`) separated the decision to act from whether there
  was something personal to say, offered listening after a successful step
  and separated nearby pairs during deliberation. Addressing someone else
  leaves the original question open. At the crossing, even a third person
  outside the pair could interrupt a slower speaker.
- C and D (`dec7b33739b8a133e378e774018f5f47b36782df`) included those nearby speakers and protected the
  broader audience for a new attempt after an interruption or at a gathering.
  This only schedules deliberation. An independent group can talk and
  other seats can act or move. Every submission still needs current authority,
  a valid turn and a receipt. The chat map uses event-time hearing grants.

## Watched results

| Game | Seconds | Median gap (s) | Player events/min | Player lines | Stale / choices | Walking lines | Heard by a teammate |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| F | 245.12 | 8.963 | 26.19 | 19 | 21 / 43 | 4 | 19 |
| G | 228.75 | 7.154 | 27.8 | 22 | 18 / 41 | 6 | 22 |
| A | 259.94 | 6.784 | 29.31 | 23 | 27 / 51 | 4 | 22 |
| B | 286.05 | 5.848 | 29.37 | 38 | 30 / 69 | 3 | 38 |
| C | 253.36 | 7.275 | 28.18 | 28 | 18 / 47 | 4 | 26 |
| D | 250.09 | 8.774 | 29.27 | 25 | 13 / 40 | 5 | 25 |
| E | 228.38 | 8.453 | 29.43 | 29 | 13 / 42 | 6 | 28 |

The median gap is the time between consecutive receipts for the same
player. It includes time spent waiting voluntarily. The throughput column
counts player events only. Team hearing requires at least one other player
to receive a clear line. Elapsed time includes closing remarks.

| Player | A choices / stale / delivered | B choices / stale / delivered | C choices / stale / delivered | D choices / stale / delivered | E choices / stale / delivered |
| --- | ---: | ---: | ---: | ---: | ---: |
| Cinder | 12 / 6 / 5 | 10 / 5 / 5 | 7 / 1 / 6 | 11 / 4 / 6 | 9 / 2 / 7 |
| Lark | 5 / 3 / 2 | 7 / 2 / 5 | 8 / 5 / 2 | 6 / 4 / 2 | 5 / 3 / 2 |
| Nera | 20 / 12 / 8 | 14 / 1 / 13 | 13 / 4 / 9 | 11 / 2 / 8 | 9 / 3 / 6 |
| Serev | 2 / 0 / 2 | 16 / 13 / 3 | 6 / 3 / 3 | 3 / 0 / 3 | 5 / 2 / 3 |
| Torren | 10 / 6 / 4 | 11 / 5 / 5 | 7 / 2 / 5 | 4 / 1 / 3 | 8 / 1 / 7 |
| Vesper | 2 / 0 / 2 | 11 / 4 / 7 | 6 / 3 / 3 | 5 / 2 / 3 | 6 / 2 / 4 |

A had a repeat. B and C each had one projection refusal. D had a repeat
and an obsolete line. A choice can
therefore be neither stale nor delivered. The personal selector in A
recorded the model's label. Later runs check eligibility before counting
it. No selector authorizes a broadcast.

| Run | Proposed with movement | Queued after a step | Delivered as a pair | Explicit passes | Question marks |
| --- | ---: | ---: | ---: | ---: | ---: |
| F | 45 | 13 | 4 | 6 | 1 |
| G | 33 | 15 | 6 | 8 | 0 |
| A | 41 | 17 | 4 | 6 | 3 |
| B | 25 | 8 | 2 | 2 | 5 |
| C | 32 | 10 | 4 | 3 | 1 |
| D | 30 | 12 | 4 | 4 | 1 |
| E | 22 | 11 | 6 | 2 | 2 |

Question marks are a rough indicator of invitations to respond. A line
delivered after listening on the next turn is separate from a paired line.
An automatic continuation can also include an independently drafted remark.

### Two games on the same build

Compare C and D with F and G. Across 503.45 seconds the six players
produced 241 events, or **28.72 per minute** versus 26.97. There were
**53 delivered lines** versus 41, or 6.32 versus 5.19 per minute.
Stale choices fell from **39 of 84 (46.4%) to 31 of 87 (35.6%)**.
The other three were one repeat, one obsolete remark and a projection
refusal. A and B were development trials. The faster median gap in B
did not prevent Serev's individual losses. No single run establishes
a lasting improvement.

Of those 31 interruptions, 13 were walking drafts (six conversation,
five audience and two coverage changes). The other 18 broke down into
seven conversation, five coverage, five escort and one audience change.
Forty combined proposals lost their associated step before the speech
queue. Strict walking lines went from ten to nine. Separate lines composed
after listening on the next turn rose from three to seven. These are
different measures. The results do not show increased simultaneous
speech and movement.

All six finished within one tile of the traveller in both games.
Of 53 player lines, 51 reached a teammate clearly. In C, two unaddressed
lines had no clear teammate. Across both games 21 of 22 recognized opening
addresses reached their target. At frame 87 in D, Cinder called to Nera.
Vesper heard the line clearly and Nera did not. Serev made fewer attempts
in D and all three landed. Lark made 14 attempts across C and D, lost
nine to changed circumstances and one to a projection refusal. Only four
made the transcript. Nera made 24 attempts and delivered 17.

Only two delivered lines contained a question mark. Torren mentioned his
axe again. At the close of C, Lark described Nera's negotiation in musical
terms and Nera responded to Lark's compliment. There were still generic
travel announcements. Silence, hearing and a meaningful answer are three
different outcomes. The two comparisons are observations of model behavior,
not a controlled separation of card, provider and story.

### A question about Lark

Frame 81 of D was addressed to the traveller and mentioned Lark. The
opening-address check recognized single-word party names. It fell back to
a name anywhere in the sentence for the traveller's multiword name.
Lark's counters recorded 15 question offers despite that run having just
one player line containing a question mark. The counts are opportunities,
not 15 separate questions.

The follow-up recognizes the traveller's name from the speaker's or
listener's observed assignment. It leaves the heard line in context,
keeps it out of the wrong reply queue, and still offers a question
addressed to Lark about the traveller. The regression uses two different
names, a pending old question and an ordinary comment. A separate counter
fix excludes a walking aside to a third person from paired answer counts.
Neither C nor D recorded a paired answer. The original counts stand.

### Verification after the addressing fix

E used `3387afbecf8e1f194856e406b1512acbac95e00c` with the same cast and a fresh database.
The previous local test suite was still running in the background, so
this is a separate functional check. All six returned within one tile
of the traveller. Of 42 choices, 29 landed and 13 went stale (31.0%).
Five of the 13 were walking lines, four with an audience change and one
with intervening speech. In place there were three audience changes, two
each for coverage and intervening speech, and one escort change. The six
players had 112 events in 228.38 seconds. This run had six paired lines
and no recorded action retries.

- Frame 13 was a question to the traveller. Frame 46 was a question to
  Cinder. Only Cinder had a direct question offer. At 47 the speaker of
  the question clearly heard Cinder's response. The exact mention of Lark
  in D is covered by a local regression. E did not reproduce that wording.
- At 103 Nera invited Serev to accompany her. Serev heard her, they both
  stepped south at 104 and 105, and Nera heard his reply at 107. They
  advanced at 109 and 110 and arrived at 114 and 116. See
  `reciprocal_speech_and_steps` under E in the browser audit. This verifies
  the sequence and hearing. It cannot prove that one action caused another.
- All 15 recognized opening addresses had clear listeners. One other
  remark reached no teammate clearly. A Qwen timeout on Lark's route
  was followed by successful secondary service. Serev's Tencent route
  recorded 60 attempts with zero provider failures.
- Frame 118 still had Nera talking as if the group had a step left after
  she reached the quay at 116. The host checks the scene used for a
  proposal. It cannot guarantee that a character describes it accurately.
  The spoken claim did not change the location.

## Verification

The [focused cases](character-conversations-tests.xml) overlap the
[local gates](character-conversations-checks.txt). Each run checked the
speech receipts against the frozen grants, stepped through the replay and
checked the chat view at desktop and phone widths. Each temporary host
stopped after the game. Replays and saves remain local. No test ran on
GitHub Actions as part of this verification.
