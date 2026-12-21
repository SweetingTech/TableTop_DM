# Clarify the player's decision before rolling

Tested the general referee on revision `418f58e9d6d9cb1400b7c448200e144c2f280a77`.
The [recorded results](clarification-priority.json) include the source digests,
test command, page and decision for each attempt. These are synthetic worlds.

The [five-case test](../../tests/unit/kernel/test_clarify_before_rules.py)
used the ordinary player command, the authorized operator and an identical
page 7 reference for every case. That page specifies a Wisdom check at
difficulty 12 for examining a wax seal by candlelight. The first run used
a controlled provider to check the result contract. The second sent all
five attempts to local Ollama with `gemma3:4b` and no scripted replies.

| Player's unresolved choice | Local DM response | Dice |
| --- | --- | --- |
| What to learn from the seal | Asked for the goal | None |
| How to detect a forgery | Asked for the method | None |
| Which of two seals to examine | Asked for the target | None |
| What to risk | Asked about stakes | None |
| No choice left open | Applied the page 7 rule | Wisdom against 12, failed |

Both runs verified branch replay. The test also read a historical
`adjudicate-1` source record. The current prompt is `adjudicate-2`.
The model interprets intent. A typed clarification cannot roll dice or
move a character. These examples cannot guarantee how a model will
interpret every ambiguous statement.

## Indexed PDF and restart check

The [PostgreSQL integration case](../../tests/integration/test_live_adjudication.py)
used two indexed private PDFs and a fresh operator worker. A pending request
remained open without a provider. Local Gemma then chose Wisdom at difficulty
12 and the kernel rolled 5, a failure. Both sources cited page 2. For a vague
method the player saw a question. For a request to walk the player saw a
movement suggestion without a move. Replay verified after the follow-ups.

The [earlier regression reports](review-repairs.md) separately verify
dictation through the console, false testimony linked to its speaker, live
sheet precedence over conflicting private books, and partial plan narration.

## Local verification

On this source revision, all four PostgreSQL cases passed in 169.79 seconds.
These included both provider modes of the indexed PDF case, the [conflicting
reference test](../../tests/integration/test_ruling_precedence.py) and the
[unfinished plan test](../../tests/integration/test_plan_narration.py).
All five Chromium cases passed in 38.56 seconds against an isolated local
server. They covered rulings, dictation, speech, combat and scene refresh.
Ruff checked formatting across 549 files. Mypy found no issues in 223 source files.
The unit and contract lane passed 1,072 cases in 568.05 seconds. Its single
skip was the opt-in Gemma case, which ran separately and passed as recorded
above. The frontend sources and built assets match the [tested parent](review-repairs.md).
These checks used no GitHub Actions time.

## Run locally

Use an isolated test setup as described in [Testing](../TESTING.md). Have
Ollama listening on loopback with the named model installed. In PowerShell
run the following commands from the repository root.

```powershell
$env:TTDM_TEST_OLLAMA_MODEL = 'gemma3:4b'
uv run python -m pytest -s tests/unit/kernel/test_clarify_before_rules.py
$env:TTDM_INTEGRATION = '1'
uv run python -m pytest -m integration -s tests/integration/test_live_adjudication.py
```

Use the recorded test run for comparison. The generated responses and dice
in a new world may differ.
