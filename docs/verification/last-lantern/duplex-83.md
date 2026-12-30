# Hearing and holding a thought in the Last Lantern

## What the observer can establish

A speaker can leave a point unfinished. Each audible phrase has its own
`tabletop.dialogue.speak` receipt. A second voice can reach the speaker
during the kernel's reading interval. Only the words granted to that
speaker enter their private decision. The speaker may continue, pause,
or abandon the thought. A fresh delivery can link back to a paused phrase.

The [trial](../../../experiments/conversation_lab.py) runs through Scenario Lab
and the trial engine. It creates a fresh in-memory kernel trial with the
same six Last Lantern cards and positions, parallel provider workers,
and a single typed command path. The room is stationary. This measures
conversation under competing voices. It does not measure escort speed,
audio latency, or mid-word interruption. Speech is delivered a phrase
at a time. No unspoken suffix is generated or sent.

## Live trials

All trials used Torren, Vesper, Lark, Serev, Cinder and Nera with the
six-model OpenRouter preset, configured secondary routes and local fallback.
The players received a story contest at the inn. In 8305 the contest
notice disputed the value of luck. In 8306 and 8307 a heckler could win
by challenging a lie. No seat had prescribed lines or actions. These
are successive development trials with variable providers and budgets,
not a controlled comparison of model quality.

| Trial | Speakers | Delivered phrases | Heard overlaps | Mid-phrase pauses | Evidence |
| --- | ---: | ---: | ---: | ---: | --- |
| 8301 | 4 | 27 | 0 | — | Pilot over-reserved the room and missed the repeat guard |
| 8302 | 6 | 29 | 4 | — | Nera recognized Vesper's interjection |
| 8303 | 6 | 45 | 19 | 2 | Torren and Lark both paused |
| 8304 | 6 | 56 | 22 | 2 | Fresh observation IDs recorded during the private choice |
| 8305 | 6 | 53 | 12 | 0 | All three private checks chose to keep talking |
| 8306 | 6 | 57 | 21 | 1 | Torren paused after Lark's line |
| 8307 | 6 | 63 | 13 | 0 | Explicit interruption with hearing and reply links |

A heard overlap counts a new phrase once if its start occurred during
another character's reading interval and that character received a
direct grant. Independent overlap and an intentional cut-in are separate.
A late request for a cut-in may become an ordinary reply. A count of
model requests would overstate the number of actual interruptions.

### What the players chose

- In 8303, Lark was telling a story about a troll. Serev mentioned a
  healer's attention to small details. Lark paused and later connected
  that observation to the troll's blinking eye. The provider marked the
  new phrase as a new thought. We did not count it as a linked resumption.
- In 8304, Vesper's phrase 53 reached Lark 1.48 seconds into phrase 52's
  four-second interval. The silent decision named 52 as its anchor and
  included 53 in the input. Lark chose to defer. No later line in that
  trial had an explicit return link to 52.
- In 8306, Torren paused 35 after hearing Lark's 36. Only 36 was in his
  decision input. Nera's 38 arrived later during the same interval.
  His next words revisited the burning metal but did not link to 35.
- In 8307, Vesper interrupted Cinder's 35 with 37 about 2.67 seconds
  into a four-second interval. Only Cinder received the question. Cinder
  chose to keep going and answered with 39. Only Vesper received that
  answer. Cinder resumed 39 at 45, then 45 at 49. Phrase 45 repeated
  much of the earlier answer.

None of these live trials established the entire sequence of a deliberate
mid-phrase pause followed by an explicitly linked resumption or withdrawal.
The controlled tests below demonstrate that sequence.

### Final trial checks

In 8307 the host attempted 243 decisions. The providers returned 185
usable decisions, including 75 on fallback routes. The host recorded
37 invalid provider decisions and one output limit. Another 20 attempts
had no available decision. From the usable decisions the lab recorded
63 committed phrases, 25 silent choices, 14 invalid proposals, 38 repeat
rejections and 45 yields. Of the 63 phrases, 30 explicitly referred to
an earlier remark. All 30 speakers had a direct grant for the remark
they referenced.

The operator replay was exercised in Chromium at desktop and mobile
widths. The 42 hearing filters (seven trials times six listeners)
matched the original granted lines and the listener's own speech in order.
These filters are local operator views of the complete recording.
They are unsuitable for sharing with players.

The observer compared each linked reply against the intended speaker's
recorded listeners and each overlap against its accepted voice interval
and direct grant. Each trial preserved its canonical base. The private
observer replay, model audit and individual utterances stay outside Git.
Aggregate checks alone cannot establish why a model preferred a particular
choice. Silence never establishes comprehension.

## Controlled checks

The [duplex tests](../../../tests/unit/kernel/test_lantern_duplex.py)
exercise both branches after a mid-phrase pause, a separate reply that
also returns to a story, a failed provider decision, a new controller,
a repeated but unheard line, a shifted hearing window, a fresh final
answer and a simultaneous song, harmony and side conversation. The
[interruption tests](../../../tests/unit/kernel/test_lantern_interruptions.py)
also cover a moving speaker, wait versus cut-in, an elapsed opening
and concurrent interjections. These use controlled proposals and do not
establish the frequency of those behaviors among live models.

The focused suite passed all 23 cases. Ruff and mypy passed locally.
The fast gate covers unit and contract tests, frontend lint and tests,
and a production build.

Briarford remained on hold. No canonical game, player save, API contract,
database migration or hosted CI rerun was needed.
