# TTDM review regressions

The tests below used disposable worlds. No saved campaign or hosted provider
was needed. The recorded values are examples from the runs, including the
failed Wisdom roll. Seeds, event IDs and dice can differ on a fresh run.

## Evidence for the original ruling revision

Each JSON file records the command, test digest, result and measured output
from a clean archive of `c4d62bd5b15d4cdb8d8903e8b620caa9e689aaa2`
with the linked test added. The [existing live-model report](live-adjudication.md)
describes a separate inference run.

| Question | Observed behavior | Evidence |
| --- | --- | --- |
| Does a false claim kill a traveler? | The event and listener observation identify the speaker. Operator and listener see quoted speech. The spectator receives no line. The testimony stays searchable, HP stays 10 and replay verifies. | [Output](attributed-speech.json) · [Test](../../tests/unit/cognition/test_testimony.py) |
| Can a player dictate a request? | Windows synthesized and transcribed two WAVs offline. Chromium inserted the returned text in Goal and Method. The bounded test provider received one matching request. The player saw the target question. | [Output](spoken-intent.json) · [Test](../../tests/e2e/test_spoken_intent_isolated.py) |
| Which source determines training and Wisdom? | Indexed PDFs claimed training and Wisdom 30. A proposal using the untrained skill stayed pending. The accepted roll used the sheet's Wisdom 10 and homebrew difficulty 12. The sheet survived unchanged and replay verified. | [Output](ruling-precedence.json) · [Test](../../tests/integration/test_ruling_precedence.py) |
| Does a queued step appear early? | No narration before execution. Only (1, 0) after the first move, through cooldown and worker reload. Only after the last step did (2, 0) appear with its own event. | [Output](plan-narration.json) · [Test](../../tests/integration/test_plan_narration.py) |

The dictation test uses a device recognizer and a browser input event. It does
not test a physical microphone. The speech display leaves an unidentified voice
anonymous. The book test checks mechanical enforcement with a controlled
provider. Neither it nor the narration tests measure a model's judgment.

## Follow-up regression coverage

- [Cognition](../../tests/unit/cognition/test_review_regressions.py) checks
  concurrent conversations, a third-party warning, payment and negation,
  preserved speech content, masked JSON types, partial event indexes,
  same-named targets, unavailable creature positions and receipt authorship.
- [Event boundaries](../../tests/unit/tabletop/test_event_boundaries.py)
  checks removal, missing positions, deafening on waking, opaque corners in
  both directions, incomplete rulings, clock overflow and stopping at arrival.
- [Combat](../../tests/unit/kernel/test_speech_combat_behavior.py) separates
  a grazed corner from an observer who can still see the attacker.
  [Trade](../../tests/unit/tabletop/test_domain_commands.py) distinguishes a
  low obstacle from an opaque one. Both still block movement.
- [Party membership](../../tests/unit/kernel/test_npc_agency.py) checks the
  second invitation with a different role. The [worker regression](../../tests/integration/test_creature_agency.py)
  executes its step even when Python removes assertion statements.

Use the [local test lanes](../TESTING.md) for the complete suite. The offline
dictation case requires the Windows US English recognizer. The two new
integration cases use the disposable database configuration described there.

## Local results

The final `uv run python scripts/test.py fast` on
`1e7fea93800def2652f07c58077e519a05f4723c` passed Ruff, 1,071 Python unit
and contract tests in 514.58 seconds, frontend lint, 101 frontend tests
in 18 files and the production build. The build left tracked assets unchanged.
Mypy checked 223 source files. Five isolated Chromium checks passed in
38.09 seconds against a temporary server, including Windows dictation.

Across the local PostgreSQL runs, 24 distinct cases passed. The first
invocation reported 21 passes, one opt-in model skip and two failures.
The process had loaded the earlier advice validator and a migration ran into
a concurrent catalog update. In a separate process on the final revision,
the speech-history retry, schema 8 upgrade and additional durable
advice/restart test all passed in 132.20 seconds. The opt-in inference
case is verified separately on the clarification follow-up.

The earlier Python runs caught the human advice regression and test scenes
that relied on seeing through opaque corners. The final run includes the
corrected advice contract, the original corner as a negative case, and a
separate clear sight line.
