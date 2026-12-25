# Who waited and who actually arrived

Two fresh princess escorts ran with Torren, Vesper, Lark, Serev, Cinder
and Nera. The live tabletop hosted all six and the DM. Both worlds started
empty and used the same primary and backup models as the
[prior hearing test](2026-12-24-hearing.md). Neither game received a
manual player move, line, role assignment or outcome. Each player was free
to walk away. The local reference library and previous saves were left alone.

## What changed

- A seat sees the people it can currently identify near the traveller,
  those visibly outside the group and an unknown count. When the traveller
  is out of sight the local group is relative to the observer. A report or
  an audible voice alone cannot confirm a meeting.
- The host waits for willing travellers while they make progress. The
  crossing uses two grid steps and the end uses one. An extra window needs
  a new closest distance or the first matching plan. A saved best
  distance prevents an oscillation from buying time indefinitely.
- A movement menu can include a spoken line even when a separate exchange
  is busy. The model chooses whether to use it. Movement commits first.
  A fresh check can still reject the remark. The player can reconsider
  whom to address with current information. The game discards old wording.

## First run

Revision `bd126f3d2775e473035938cab57cbc6c86f74961` ran for 299.95 seconds.
Torren rolled 1 against 8 in negotiation. A distraction succeeded with
10 on the better of two dice. All six were within two steps at the
crossing. Torren noticed that Lark was still on her way and Nera agreed
to wait. Elara arrived at the quay at frame 100. All six first gathered
there at frame 136. Lark and Cinder finished one step from Elara.
Closing began 89.97 seconds after the traveller arrived.

Frame 68 exposed a remaining error. Nera claimed everyone was together
when four players were in range. She followed the claim with a question,
so the original check treated the whole utterance as a question. The
second revision checks the factual part separately and keeps genuine
questions about who has arrived available. It also remembers the intended
listener when a new step is possible during someone else's conversation.
The original replay still contains the mistake.

## Final run

Revision `13c2b1c95e38d8801804ed6cb3658963bd38644f` ran for 264.95 seconds.
Torren negotiated passage with a roll of 18 against 8. All six were in
range when Elara left the crossing at frame 76. She reached the quay at
frame 92. At frame 116 Nera counted three on the exact quay tile. Serev was
one step away. Cinder and Lark were still outside the meeting area. Nera
chose to wait. Lark joined the group at frame 125, then addressed Serev at
126. The recorded listeners include Serev. Torren acknowledged Lark at
127 and Nera confirmed the gathering at 128. Closing began 71.56 seconds
after Elara's arrival. Neither game needed the extension past 90 seconds.
The saved-progress and oscillation tests exercise that boundary.

Serev's hosted models encountered output limits and the local Gemma
fallback returned seven responses without a reported failure. Serev
reached the quay area. His 15 steps included brief reversals at frames
21–22 and 90–95. The movement trace alone cannot establish his motivation.
The second run also included timeouts for Lark and a filtered DM response.
No seat had an outstanding error at the end. Both sessions fulfilled
five of five tracked commitments.

## What the chat map confirms

| Measurement | Prior game | First run | Final run |
| --- | ---: | ---: | ---: |
| Within one step at close | 5 | 6 | 6 |
| Walking lines committed | 2 | 7 | 5 |
| Walking lines clear to a companion | 1 | 4 | 5 |
| All player lines committed | 36 | 42 | 31 |
| Player lines clear to a companion | 33 | 36 | 31 |
| Opening name calls clear to the named player | 7/8 | 6/6 | 1/2 |
| Speech choices | 66 | 72 | 76 |
| Stale speech choices | 27 | 28 | 44 |
| Stale during a step check | 8 | 12 | 31 |

The first run included several similar travel updates from Lark. Three
of them reached no companion. In the final run, all five walking lines
reached at least one other player. At frame 50 Lark asked Nera to hold up.
Nera was among the actual listeners. At frame 10 Torren addressed Vesper
and other characters heard the words, but Vesper did not. The two opening
name calls use the [prior report's counting rule](2026-12-24-hearing.md).
A listener grant shows that words were available to that character. It
cannot prove why a model subsequently made a decision.

The added opportunities increased the number of dropped drafts. In the
final run 31 walking proposals failed a fresh check. Thirteen had a changed
audience, ten changed escort circumstances, three changed guard coverage,
two a changed conversation and one each an arrival, a pause or a different
step. The 13 other stale speech decisions came from eight conversation
changes, two coverage changes, two audience changes and one escort change.
One more choice stopped at a projection wait. These 45 uncommitted
choices and 31 delivered lines reconcile to 76. The walking checks include
parallel drafts and paired lines. They are a subset of stale speech.
Do not count them again as delivery failures.

The final run had more audible walking conversation than the prior game
and fewer total player lines. Repetition, missed calls and wasted model
work remain. These two live outcomes do not establish a reliable rate.
Checks ran alongside the games and the dice and model responses differed.

## Local verification

- [Focused pytest report](gathering-tests.xml) covers attendance, route
  and hearing checks, interruption and voluntary dialogue. The machine
  hostname was removed.
- [Commands and selected check output](gathering-checks.txt) records the
  tested revision, focused and broader tests, PostgreSQL selection, lint,
  type checks and the frontend build. The full integration suite and
  GitHub Actions were skipped. The changes are confined to the host
  planner and its tests and documentation.
- [Browser and replay results](gathering-browser.json) include live panel
  samples, playthrough counters, frame numbers and Playwright output.
  The offline player checked every frame. The dashboard checked remark
  selection, listener text, slider position, keyboard toggling and a
  390-pixel mobile layout. The private scene audit matched 218 listener
  links across 46 lines and 177 across 34. Some listeners are off the
  displayed map. The smaller rendered line counts only cover visible
  endpoints. Walking frames were matched from observed counter increases,
  the player's preceding step and the frozen event-time listeners.
  No transcript, private save or credentials are included.
