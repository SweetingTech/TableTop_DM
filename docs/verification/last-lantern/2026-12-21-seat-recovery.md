# Last Lantern replay of a paused seat

On December 21, 2026, the [director](../../../kernel/lantern/director.py) was
tested at `52191c7349d551f0f6285cd2a2965991af61e2a2`. This is a
follow-up to the [unattended hour](2026-12-15-director.md) on the original save.
The new runs used throwaway worlds and fresh character rolls. No original save,
hosted model or GitHub runner was used. [Local test results and source hashes](2026-12-21-seat-recovery.json)
contain the command output summaries and individual recovery cases.

## What failed

On `d3f7b0a`, a manually paused A2A controller raised a host error during
renewal. A reproduction with the real director loop stopped on its first
Explore turn before saving or scheduling Torren. After a change of control,
the public controller snapshot can also omit its driver.

The fix yields the affected slot after checking the hosting session again.
A visiting player keeps their own decisions. The host never reconnects a
manually paused controller. The next rotation rechecks control. An application
managed seat reads a new menu before its next decision. The host still stops
on lost authority and enforces shared game, session and clock boundaries.
The change is confined to free exploration. Required arrivals on the guided
outing still require real movement.

## What the browser observed

The [Chromium test](../../../tests/e2e/test_lantern_recovery.py) created a
six-seat game from the admin panel and reserved Nera for a synthetic visitor.
The fixture discarded her one-time credential and paused her controller
through the authenticated handoff API after launch. No test chose an in-game
action. The test watched the alert and map, read new committed entries, and
used **Pause game** to stop the table. Nera's entire control projection
matched the paused one at the end of each run. No browser errors occurred.

| Run | Ledger at warning → stop | Subsequent player receipts | Players with receipts | Duration |
| --- | --- | ---: | ---: | ---: |
| Rules | 8 → 22 | 12 | 5 | 170.99 s |
| Local Gemma and Rules | 8 → 29 | 17 | 5 | 211.94 s |
| Repeated rotation with local Gemma | 7 → 12 | 4 | 4 | 116.76 s |

With `gemma3:4b` through Ollama the DM made five successful decisions,
Torren four and Cinder two in the longer run. Lark, Serev and Vesper used
Rules. The repeat counted three, two and one local decisions respectively.
All three runs recorded zero actions by Nera. Ledger totals also include NPCs.

An earlier pilot with Cinder on Rules saw only four companions commit during
a 150-second observation window. The original assertion requiring all five
to commit timed out. The next two checks distinguished waits from actions
and in fact observed all five commit. The final repeat also checked that the
director revisited Nera after a companion acted. It required all five other
seats to get turns and at least two to commit. Cinder was scheduled without
a subsequent receipt in that short window. That alone cannot establish why
she did not act.

## Local environment and limits

Docker Desktop returned intermittent engine errors under memory pressure.
The browser ran against the built UI, threaded application, real PostgreSQL
16.16 with 39 migrations, projector and world runner on Windows loopback.
The fixture redirected only the director's fixed internal HTTP port to the
isolated server port. The browser used the ordinary login after the mandatory
password change. See the [reproduction guide](../../TESTING.md#portable-last-lantern).

The [director tests](../../../tests/unit/kernel/test_lantern_story.py) exercised
manual pause, missing driver, refusal, network failure, rejected renewal,
host loss, required travel and a locally managed seat. Controlled models also
checked a fresh Nera menu on the selected Qwen backup and eventual return to
the original model. [Transport tests](../../../tests/unit/kernel/test_lantern.py)
exercised OpenRouter failures and key isolation on local fallback. The
[prior hour](2026-12-15-director.md#recovery-and-verification) records the live
hosted switches. The new runs made no claim of a fresh hosted switch.

The unit and contract run passed 1,079 tests and skipped the opt-in ruling
model test. The 84 focused cases overlap that suite. Static checking passed.
Frontend lint, 101 tests and the production build passed from a clean frontend
export. The generated markup differed only in whitespace. The seven agent
integration tests passed with PostgreSQL set to UTC. With Eastern server
time, the continuation retry returned equivalent instants in a different ISO
offset and one equality assertion failed. That portability issue remains open.
No unrelated integration suites or full second hour were run.
