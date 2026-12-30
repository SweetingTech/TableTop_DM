# Speaking turns and selectable replies

This is the experimental follow-up to the [Step 77 comparison](activities-77.md).
Step 76 remains the default. Selecting the activity runtime before starting
a fresh Princess Escort enables speaking turns. A previous escort without
the flag resumes on its original path.

## What changes at the table

Suppose Nera asks Serev a question. Before Serev speaks, Torren offers a
suggestion. If Serev actually heard both lines, he can answer Nera, respond
to Torren, change the subject or remain silent. Responding to Torren leaves
Nera's question open. A later response to the same words from someone else
cannot fulfill that question.

The first eligible, ready response wins the shared audience. The rule
starts again after every line. A controller that lost the previous race
has no reserved place. A late draft carries its original observation time,
including when it traveled with a movement step. It cannot claim a new turn
without a fresh decision. Disjoint conversations can each have a speaker.

The server takes one full, validated speech action. The live map reveals
the accepted words over time. No partial provider output becomes dialogue.
For text, the host estimates a reading interval of 220 ms per word,
bounded to 1.2–4 seconds after successful dispatch. The map uses the same
duration after the next poll. It can lag the host by a poll or by earlier
receipts arriving together. Four recent captions can be buffered for
display. The complete transcript is available throughout. No microphone,
audio analysis or per-word network stream is involved.

## Reproduce the checks

1. Run `uv run pytest tests/unit/kernel/test_lantern_speaking.py tests/unit/kernel/test_lantern_discourse.py tests/unit/kernel/test_lantern_wakeups.py`.
2. From the repository root, run `npm --prefix frontend run test -- LanternBoard`.
3. For an interactive check, start the host with
   [the activity setting](../../OPERATIONS.md#last-lantern-host).
   Choose **Last Lantern**, prepare a fresh party and select **Play the
   princess escort**. A hosted model selection can spend provider credits.
4. Select **Expand map** and **Chat map**. When someone speaks, compare the
   revealed words with the complete line in the feed. The direct listeners
   come from the original event. Walkers can keep moving.
5. Use the replay control beside a remark. The full line and its original
   listeners should appear immediately. Return to **Live**. Old lines should
   stay complete. With reduced motion enabled, newly received lines should
   also appear in full.

## Controlled results

The six slots were Torren, Vesper, Lark, Serev, Cinder and Nera.
A six-worker barrier released one claimant per slot, rotating membership
each round. Each winner held its audience for a simulated reading interval.
After advancing a test clock beyond that interval, each worker attempted
to reuse its old observation. A new observation then competed alone.

| Arrangement | Rounds | Contenders | Winners | Late attempts denied | Fresh attempts accepted |
| --- | ---: | ---: | ---: | ---: | ---: |
| One shared group | 120 | 720 | 120 | 720 | 120 |
| Three disjoint pairs | 120 | 720 | 360 | 720 | 120 |

An additional 48 rounds exercised the host's actual `submit_choice`
path. The test supplied controlled views, synchronized all six requests
and replaced only the final dispatch with an accepting adapter. In 24
shared rounds 24 proposals reached dispatch and 120 yielded. With three
pairs per round 72 reached dispatch and 72 yielded. All 288 attempts
were accounted for. The adapter measures admission only.

All 37 focused tests passed, including a lost NPC response, immediate
release after a failure, movement during another person's turn, a delayed
step remark, two questions from the same speaker, and a later statement
that leaves an earlier question pending. The tests also check mismatched
hearing records and identity substitution.

Three additional failure cases were reproduced during verification.
An unlabeled answer could consume a different pending question when
the offered line was a resumed one. The model must now select a label
whenever a reply has options. An NPC uses the timestamp from before
the scene read. A physical recovery check during speech waits at most
250 ms before checking eligibility again instead of inheriting a whole
four-second reading interval. None of these checks authorizes a move.

Chromium used the served build and controlled polling responses from the
previous six-player escort. Two speech receipts arrived together. The first
line revealed 19 words progressively. The second retained its own listener
list. At 390 pixels the panel fit and reduced motion revealed the complete
line. Replay displayed the selected line immediately. The browser reported
no page errors.

These are admission and delivery checks. They cannot establish how often
a model will choose to speak or whether a faster model dominates a real
conversation. No paid playthrough was started for this change. The previous
live comparison remains the most recent end-to-end measurement.

## Repository checks

1,742 Python unit and contract tests passed on the final code, with three
opt-in local inference checks skipped. The 17 focused PostgreSQL tests
covered agent creation, play, escort and transaction reuse. No migration
or repository contract changed. Ruff, formatting, mypy, frontend lint
and all 107 UI tests passed. The isolated and served Vite builds matched
on all 36 files. GitHub Actions was not rerun.
