# Live ruling verification

Tested on December 16, 2026, Eastern time, using synthetic characters and
private test PDFs in disposable local worlds. No existing campaign was played.

## Browser to local DM

In a separate Chromium smoke test, the player used **Game Console → Try a
different approach** on a live run. The player wanted to detect tampering in
a bellwax seal by examining its edges by candlelight. The rulebook fixture
specified Wisdom at difficulty 12. The lore fixture contained a private
guild affiliation. Each match was on PDF page 2.

A separate application instance ran the operator loop with
`gemma3:4b` on Ollama's OpenAI-compatible loopback endpoint. A background
projector advanced observations. The real model selected the check.
The kernel rolled 5 and recorded failure. The browser displayed the Wisdom
roll and failure 3.9 seconds after the click, with no manual refresh.
This is a single observation, not a latency benchmark. The player page
did not display the private guild name. A fresh application read both
citations, the model and the difficulty. Branch replay verified.

An extended run exposed two problems with the first prompt. The model tried
rolling for a vague request and for ordinary movement. The revised prompt
prioritizes an explicit rule for the declared method, then clarifies ambiguity
and recommends ordinary actions before considering a risky check. The worker
sends the relevant facts and omits internal request IDs and stale roll fields.

| Final live Chromium run | Local result | Time to visible decision |
| --- | --- | --- |
| Examine a bellwax seal under candlelight | Wisdom check against the rulebook difficulty. Roll 5 failed. | 3.9 s |
| Take care of it, somehow | Asked how the character would try. No dice rolled. | 3.8 s |
| Walk one step north | Suggested the movement command. No dice rolled. | 3.8 s |

The player remained at (0, 0). A fresh application read the final suggestion.
Replay verified again after all three attempts. The model responses in this
run came from Ollama. The browser supplied the three player inputs.

## Repeatable checks

See [test setup and the local provider switch](../TESTING.md#general-checks).
The test suite separates model behavior from deterministic browser assertions.

| Coverage | How it was checked |
| --- | --- |
| Player control | [Unit and API cases](../../tests/unit/kernel/test_live_adjudication.py) use separate controller and judge providers. A stand-in proposes its own method, and an A2A peer can submit and retry a chosen attempt. |
| Uncertain or unsafe requests | The same tests cover stale help, a changed index, withdrawal, revoked permission, unavailable inference, invalid terms and extra tool calls. A movement suggestion leaves the body in place. |
| Live inference | [PostgreSQL test](../../tests/integration/test_live_adjudication.py) runs a pending intent through a fresh operator worker, verifies both indexed PDFs, checks the player projection and replays the branch. The optional real-model case passed with local Gemma. |
| Human interaction | [Mobile Chromium test](../../tests/e2e/test_live_adjudication_isolated.py) uses fixed test decisions to check clarification, retained text, resubmission, roll display, page width and withdrawal. |

The nine targeted integration tests also covered the original general-check
round trip, private library lookup and index timeout, campaign tool restart,
controller restart, NPC observation and world-clock restart. All passed.
Four Chromium cases passed across live adjudication, speech, combat and
scene refresh. These checks do not establish that every model will interpret
a book correctly or that a full adventure can run from a written brief.

## Scope

An ordinary conversation does not authorize a roll. The player submits a
goal and method. The DM can ask, adjudicate, decline or suggest an existing
action. A success cannot silently move someone, transfer property or force
an NPC to agree. The participant remains responsible for the next action.
