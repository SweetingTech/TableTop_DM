# Testing

## Continuous character checks

Run the offline suite before any paid trial. Set `TTDM_GUILD_SCENES` to the private
verified package's scenes directory to include all three cast checks.

```powershell
uv run pytest tests/unit/test_guild_intentions.py tests/unit/test_continuity.py tests/unit/test_guild_continuous.py tests/unit/test_guild_report.py tests/unit/test_guild_table.py tests/unit/test_guild_trial.py tests/unit/kernel/test_adaptive_clock.py tests/unit/kernel/test_agent_play.py tests/unit/tabletop/test_domain_commands.py tests/unit/kernel/test_action_time_api.py
```

For [continuous trials](CONTINUOUS_SIMULATION.md), provide the private package,
route map, availability list and credentials described below. Use a new ignored
directory for `$lab`. The following runs use separate processes and incur charges.

```powershell
foreach ($kind in 'fixed','home','caravan') {
    $meal = if ($kind -eq 'fixed') { 900 } else { 0 }
    uv run python -m experiments.guild_continuous --kind $kind --seconds 1200 --speed 1 --quiet-speed 1 --meal $meal --scenes "$package/scenes" --routes "$lab/routes.json" --listed "$lab/listed.json" --out "$lab/$kind"
    if ($LASTEXITCODE) { throw "Check the isolated trial before continuing" }
    uv run python -m experiments.guild_report "$lab/$kind/ledger.jsonl"
    if ($LASTEXITCODE) { throw "Do not publish an unverified timeline" }
}
uv run python -m experiments.guild_replay "$lab"
```

Run `uv run python -m experiments.guild_watch "$lab"` in a separate terminal
to open a loopback-only live host view. The watch command never starts model
calls. It follows complete ledger rows and excludes private bond messages.
The generated `Trial04-Replay.html` is an offline host document with all seats.
Its perspective selector is for analysis only. Keep the entire directory private.
For just one listener's recorded receipt stream timed at half speed, use
`uv run python -m experiments.guild_report "$lab/fixed/ledger.jsonl" --observer Dane --speed 0.5`.

Use the same `--budget-usd` amount on each runner in a fresh private parent
directory to share a spending guard. The local `spend.sqlite` file holds only
request identifiers and amounts. The guard reserves input bytes plus framing
and maximum output at advertised prices with a margin. Unknown charges remain
reserved. This is an estimate and cannot enforce provider billing. Review the
reported total and any unpriced requests. Optionally pass `--rates` with a
JSON object keyed by assigned model ID, each value containing positive `rpm`
and optional `burst` values. Requests share the rate within each process.

## Guild Master conversation trials

Run `uv run pytest tests/unit/test_guild_table.py tests/unit/test_guild_trial.py`
for offline tests. These use synthetic characters and injected faults. A real reference
table checks the missing-ack retry, observation boundaries, replay and 48 scheduled
ticks for a capped 40-word line. No model key is needed.

For live trials, use a fresh process for each game. Supply a verified private
Guild Master scene package, an approved JSON map from each role name to its two
OpenRouter model IDs in priority order, a JSON array of available model IDs and
`OPENROUTER_API_KEY` in the process environment. Include the host as `DM` and
the bonded voice as `Zero`. Probe the routes before starting. Unlisted models
are skipped. Calls are billed, including failed generations when usage is reported.
The wall horizon bounds play. In-flight requests may still finish and incur costs.

```powershell
foreach ($kind in 'fixed','adaptive','house','caravan') {
    uv run python -m experiments.guild_trial --kind $kind --seconds 150 --scenes "$package/scenes" --routes "$lab/routes.json" --listed "$lab/listed.json" --out "$lab/$kind"
    if ($LASTEXITCODE -ne 0) { throw "Check the isolated trial before continuing" }
}
```

Set `$package` to the verified package root and `$lab` to a new private directory
under the ignored `test runs` folder. The runner reads JSON from `1-01` (dinner),
`1-17` (home), `linked` (cast) and `1-31` (road location). The house and escort
have no required story outcomes. On the road, the DM's supporting driver has an
independent A2A seat. His position represents the driver only. Cargo delivery
and promises are not inferred from speech. Zero can speak only to Rowan through
the private bond. The referee cannot apply world changes.

Each process creates ephemeral accounts, a game and a reference kernel. The
runner refuses to reuse its output directory. Keep all `private-*.json` and
`ledger.jsonl` files private. Per-role notes include unspoken intentions and
are never suitable for the shared transcript. Bond messages have their own
recipient scope. A trial is verified only when the final `verified` record matches
the number of unique accepted events and replay matches the final state.

Use `call` to join provider timing and reported cost to decisions and action
receipts. A single route decision can produce several movement events. A
`yield` records a lost speaking opportunity without publishing draft words.
`observed` joins a seat-local label to a source event. A `reply` is the
speaker's chosen source, and `target` is their intention. Neither implies that
the addressee received the reply. The kernel records sound grants separately.
Measure wall time with UTC timestamps, simulation time with `world` and clock
holds with `until`. The 1.2–4 second floor timer, immediate whole-line hearing
and 2–12 world-second clock window are independent.

## Calibrate and verify conversation speed

Run `uv run pytest tests/unit/kernel/test_adaptive_clock.py`. The calibration uses nine
same-scene exchanges where the next speaker received the preceding line. Only word counts
and elapsed seconds between receipts are in the fixture. The interval includes waiting
and model latency. Whole-line delivery lets planning begin on receipt. Count a fit when
`elapsed × speed <= words × 60 / 160 + 0.2`, before rounding or applying production bounds.

| World speed | Exchanges within the estimated speaking and handoff time |
| --- | --- |
| 1× | 5/9 |
| ½× | 7/9 |
| ¼× | 9/9 |

The ¼× result also held at 140 and 180 words per minute. The 160-word estimate rounds
the [164 words per minute per turn in a telephone corpus](https://languagelog.ldc.upenn.edu/~myl/languagelog/archives/003423.html).
The 200 ms handoff approximates the [mean response offset for questions across ten languages](https://doi.org/10.1073/pnas.0903616106).
These are provisional parameters. The sample is small and includes only observed exchanges.
It cannot establish that a faster clock caused silence. Remeasure if delivery becomes incremental.

For a wall-time check, configure a disposable game with adaptive pacing, five seconds
per quiet tick and a stop at second 14. Commit a ten-word line before the worker starts.
Run `uv run python main.py world-runner`, stop the worker after step 3 and restart it.
Read the private clock and record monotonic times for steps 4 and 16. The elapsed time
should be about 12 seconds for three simulated seconds. Steps 17 and 18 should reach
seconds 9 and 14, with the clock paused at 14. Two local Windows runs measured 11.96
and 12.21 seconds after accounting for ordinary polling jitter. The earlier implementation
needed 14.71 seconds for the same interval.

With the isolated integration stack enabled, run
`uv run pytest -m integration tests/integration/test_world_time.py` to check persistence
across app instances. Run
`uv run pytest -m e2e tests/e2e/test_task14_durable_console_isolated.py` against the built
console to verify clock settings, pause and unattended work.

## Reproduce the activity comparison

Run `uv run pytest tests/unit/kernel/test_lantern_interruptions.py` for
the fair activity scheduler. Controlled proposals exercise two competing
interruptions, a delayed reply, pending writes, a new controller, repeated
questions, deferred replies and continued walking. The controlled clock
distinguishes admission during a reading interval from an ordinary reply.
These cases do not measure how often a live model chooses to interrupt.

Run `uv run pytest tests/unit/kernel/test_lantern_duplex.py` for the
speaker's side, including an unheard remark, intentional silence, handoff,
a resumed question, simultaneous song and conversation, and the boundary
between an offered and delivered response.

The [six-player trial](../experiments/conversation_lab.py) runs a separate
Scenario Lab branch. To make paid requests, provide the configured route
resolver explicitly. For example, in a reference environment with the
appropriate OpenRouter and local provider variables already configured,
run the following with `uv run python`. It uses the six-model preset.
The limit bounds submitted decisions. Provider calls already in progress
may finish after the time limit.
This example uses the original contest rules. The verification report
describes the later variants passed through the optional `setting` argument.

```python
from pathlib import Path
from experiments.conversation_lab import run_conversation_lab
from kernel.api.provider_settings import Providers

providers = Providers(Path("artifacts"), Path("static"))
report = run_conversation_lab(
    providers.lantern,
    seed=8304,
    seconds=130,
    limit=156,
    emit=lambda row: print(row["name"], row["kind"], row.get("id", "silent")),
)
print(report.canonical_world_unchanged, report.metrics)
```

Keep the observer callback private. Never send it back to player models.
Compare the measured voice intervals with the original speaker's grants.
A request to interrupt does not prove a listener heard it. The [lab report](verification/last-lantern/duplex-83.md)
separates live choices from controlled tests.

Run `uv run pytest tests/unit/kernel/test_lantern_parallel.py tests/unit/tabletop/test_live_acoustics.py`.
The submission test uses a barrier inside dispatch. Both disjoint pairs
must enter it while another actor has a movement reservation. Check the
shared-listener case too. Use the [six-seat report](verification/last-lantern/parallel-82.md)
to distinguish simultaneous bids, committed lines and clear hearing.

Run `uv run pytest tests/unit/kernel/test_lantern_speech_continuity.py tests/unit/kernel/test_lantern_conversation_check.py`
to test public speech across a step, preflight and a changed turn. Check
the [live comparison](verification/last-lantern/continuity-81.md) separately.
Count stale choices against all player speech choices. Report lost speaking
turns, repeats and moves rejected before a line was queued separately.

For the [model routing comparison](verification/last-lantern/models-80.md),
run `uv run pytest tests/unit/kernel/test_lantern_glimmer.py tests/unit/kernel/test_lantern_routing.py`
and `npm --prefix frontend run test -- LanternRouting`. These tests use
controlled responses. A hosted comparison requires separate operator
credentials and a running local model to exercise live recovery.

For version 1.2 run `uv run python -m experiments.activity_lab` and
`uv run pytest tests/unit/test_activity_lab.py tests/unit/kernel/test_lantern_wakeups.py tests/unit/kernel/test_lantern_discourse.py`.
The clock probes inject one grant 1.2 seconds after a receipt, varying
eligibility, decision duration and listener overlap. Compare the original
rest-wake predicate with the new scheduler. Each of six timing combinations
must wake 18 affected listeners and zero unaffected ones. A replaced
question occurrence and a different actor using the same name must
both fail the source check. See the [live comparison](verification/last-lantern/activities-77.md)
for separate provider, delivery and hearing outcomes.

Run `uv run pytest tests/unit/kernel/test_lantern_speaking.py` to check
concurrent speakers, interrupted replies and independent movement.
Run `npm --prefix frontend run test -- LanternBoard` for the live and
replay paths. The [speaking turn report](verification/last-lantern/speaking-78.md)
describes the timing controls and a browser walkthrough.

Run `uv run pytest tests/unit/kernel/test_lantern_fairness.py tests/unit/kernel/test_lantern_moving_speech.py`
for concurrent speaking and movement checks. The [fairness comparison](verification/last-lantern/fair-79.md)
separates fixed timings from fresh model output and actual receipts.

For the [movement comparison](verification/last-lantern/steps-76.md),
run `uv run pytest tests/unit/test_activity_lab.py tests/unit/kernel/test_lantern_step_checks.py`.
The three rotations cover 18 cases per movement condition. Check 18
each for ordinary inspection changes, companions walking alongside and
same-leg progress. The six interruption controls must all stay at zero.
Test the reservation interval and retry behavior with
`tests/unit/kernel/test_agent_creation.py` and run
`tests/integration/test_agent_creation.py` in the integration lane.

For version 1.1, also check [ordinary speech](verification/last-lantern/speech-75.md).
All 18 pairings should keep an opted-in social remark across a change of
guard or a familiar bystander entering or leaving earshot. The controls
with a handoff, new warning, lost listener, unexpected voice, different
controller or missing permission must keep zero. The additional distant
passerby case should preserve 18 with both permissions, zero with only
company permission and zero if the new listener approaches closely. Run
`uv run pytest tests/unit/kernel/test_lantern_conversation_check.py`
to check preflight and the one retry after a definite turn refusal.

Run `uv run python -m experiments.activity_lab` for the deterministic
three-way rotation of six players. Check for 18 busy speech opportunities,
zero busy physical actions, and no retained decisions on warnings or
unknown changes. The lab must leave its canonical world unchanged.
See the [baseline and comparison](verification/last-lantern/activity-74.md).

Run `uv run pytest tests/unit/test_activity_lab.py tests/unit/kernel/test_lantern_activities.py tests/unit/kernel/test_lantern_story.py tests/unit/kernel/test_live_adjudication.py`
to exercise handoff, interruption, formation and independent DM work.
With integration enabled, include `test_agent_play.py`,
`test_lantern_convoy.py`, `test_projector_ordering.py`,
`test_lantern_transaction_reuse.py`, `test_conversation.py` and
`test_live_adjudication.py` under `tests/integration`. The optional live
adjudicator requires `TTDM_TEST_OLLAMA_MODEL`.

## Personal memory and chat map

Run `uv run pytest tests/unit/kernel/test_lantern_conversation_check.py`
to exercise self-address, interruptions, speaker timing and explicit
choices about changing audiences. Compare attempted lines, stale
reasons, actual listeners, elapsed time and the time between each
player's actions in the [conversation report](verification/last-lantern/conversation-73.md).

With the integration stack enabled, run
`uv run python -m pytest -m integration tests/integration/test_projector_ordering.py`.
The owner must finish a speech event after a short competing row lock
and produce exactly one observation for the listener. The test requires
neither a second poll nor a manual lease reset.

Run `uv run pytest tests/unit/kernel/test_lantern_attention.py` to cover
an interrupted speaker taking two steps, rephrasing, choosing silence,
provider failure, listener loss, actor changes, mission changes and
independently chosen remarks after blocked steps. For live comparisons,
keep unsubmitted movement lines distinct from speech attempts and verify
hearing against the original event grants. See the
[Scenario Lab and escort report](verification/last-lantern/attention-72.md).

Run `uv run pytest tests/unit/kernel/test_lantern_independent_exchanges.py`
to check concurrent pairs, warnings, re-evaluation after a refused step,
question lifetime, and NPC eligibility, refusal and recovery. In a live
escort, report paired lines lost before their step receipt separately
from attempted speech. Compare the same routes, pace and listener grants.
The [independent conversation report](verification/last-lantern/escort-conversations-71.md)
compares all three fresh runs against the previous six-seat game.

Run `uv run pytest tests/unit/kernel/test_lantern_conversation_context.py`
for per-character context, concurrent pairs, changes in bystanders, a
fresh question after speaking and voluntary silence. Compare attempted
lines with receipts by seat in the
[conversation audit](verification/last-lantern/2026-12-26-character-conversations.md).

Run `uv run pytest tests/unit/kernel/test_lantern_road_dialogue.py` for
walking replies, silent steps, interrupted questions, changed formation
and timing on the road versus combat. In a [watched escort](verification/last-lantern/2026-12-26-road-dialogue.md),
compare the initial combined proposals with confirmed steps, actual
speech receipts and frozen listener grants. Report both the median time
between a player's events and the total player events per minute.

Run `uv run pytest tests/unit/kernel/test_lantern_moving_speech.py` for
predicted and unexpected listener changes. Run
`npm --prefix frontend run test -- LanternRouting` for the mixed preset.
Compare the [watched escort](verification/last-lantern/2026-12-25-moving-speech.md)
with its predecessor using committed player events per minute, elapsed
time between the same player's events, scheduling delay and the number of
lines another player could hear. Count model failures and interrupted
speech drafts separately.

Run `uv run pytest tests/unit/kernel/test_lantern_attendance.py` to
check sight against hearing, late arrivals, expiring waits, saved
progress, voluntary silence during a busy conversation and fresh
decisions after an interruption. In a watched escort compare the
final locations of all six with the host's eligible group. See the
[attendance and dialogue retest](verification/last-lantern/2026-12-25-gathering.md).

Run `uv run pytest tests/unit/kernel/test_lantern_walk_and_talk.py` for
paired choices, listener changes, expiration, silence and independent
meetings. For a [live comparison](verification/last-lantern/2026-12-24-walk-and-talk.md),
count accepted walking remarks separately from proposed lines. Check all
six final positions against the traveller, including independent players.

For the [escort retest](verification/last-lantern/2026-12-23-speech.md), run
`uv run python -m pytest tests/unit/kernel -k "lantern or shipment or convoy"`.
Check the six-model preset with `npm --prefix frontend run test -- LanternRouting`.
Compare optional travelling remarks, their interruptions, confirmed speech
and actual stops in a fresh table. A provider reply alone cannot count as
speech or movement. Preserve the previous session for comparison.

For [spoken trip regressions](verification/last-lantern/2026-12-23-directions.md),
run `uv run pytest tests/unit/kernel/test_lantern_navigation.py tests/unit/kernel/test_lantern_commitments.py tests/unit/kernel/test_lantern_decisions.py`.
Check the model's displayed names and the submitted peer keys separately.
For CPU comparisons, finish the test suite first, verify retired stacks
are stopped and sample only the active escort window. Keep system-wide
CPU and the game process measurement separate.
Include the case where a speaker at (5, 0) says north to a quay at
(5, 4). The first draft must yield a private check for south. Verify
that the player still has to choose a legal step, and that losing sight
of the landmark clears the reminder.

Run `uv run pytest tests/unit/kernel/test_lantern_memory.py tests/unit/kernel/test_lantern_ledger.py`
and the frontend tests. The concurrency test holds a provider response open
across two moves, then checks submission against the new position. Changed
listeners, warnings and danger must prevent unsafe delivery.

For the [watched escort](verification/last-lantern/2026-12-23-memory.md),
check **Chat map** in **Live**, select **Show on map** on a spoken entry,
and compare the replay slider, words and names against the saved event.
Toggle speech off and back on by keyboard. Check the expanded board on
desktop and at 390 CSS pixels. Compare each recorded audience to event-time
grants, including a case where another player later moves out of range.

## General checks

Run `uv run python -m pytest tests/unit/kernel/test_live_adjudication.py`
for the autonomous controller, A2A, clarification, invalid model output,
revocation and stale-input cases. The served mobile journey uses
`uv run python -m pytest -m e2e tests/e2e/test_live_adjudication_isolated.py`
with the built UI, the browser preflight stack and Chromium. The browser
test supplies deterministic proposals and uses a disposable reference app.

With the isolated PostgreSQL test settings below, run
`uv run python -m pytest -s -m integration tests/integration/test_live_adjudication.py`.
It checks pending requests without a provider, retrieval from both PDF
sections, the production operator loop, fresh API instances and replay.
For a second case using real inference, start Ollama on loopback port 11434
and set `$env:TTDM_TEST_OLLAMA_MODEL = 'gemma3:4b'` with that model installed.
The fixture supplies synthetic documents. It requires the model to respect
the explicit Wisdom difficulty of 12. Either rolled outcome is legitimate.
The same real-model case then checks a vague request and a normal movement
request. They must yield a clarification and a movement suggestion without dice.
See the [live browser and local model results](verification/live-adjudication.md).

Run `uv run python -m pytest tests/unit/kernel/test_general_checks.py` for
authorization, assistance, direct rulings, contested rolls, complications,
stale intentions, controller visibility and replayable randomness. With
the disposable PostgreSQL test stack and `TTDM_INTEGRATION=1`, run
`uv run python -m pytest -m integration tests/integration/test_general_checks.py`
to resolve a pending attempt from a fresh application, retry it after another
restart and verify branch replay.

## Escort rehearsal on 22 December 2026

The [escort debrief and repeat-test plan](verification/last-lantern/2026-12-22-escort.md)
compare both runs and identify changes that still need a fresh live trial.

The Windows rehearsal began with an empty ledger, the six original
characters and their previous hosted model routes. The operator started
the game and resumed it twice during diagnosis. No player action was
supplied by the operator. The map showed eight tokens including the two
NPCs. This was a development run with fixes in flight.

| Replay entry | Observed result |
| --- | --- |
| 3, 5, 7, 11 | Torren, Cinder, Vesper and Nera joined voluntarily. |
| 12, 43, 45 | Cinder guarded, Vesper scouted and Torren guarded. |
| 52 | Cinder negotiated. The d20 showed 14 for a total of 15 against 8. Both scout and guard were present. |
| 57, 62, 83, 90, 95 | Torren requested a hold. Four characters independently rallied. |
| 101, 113, 130 | Vesper and Cinder requested holds. Lark joined late. |
| 134–141 | Elara reached the quay and thanked the escorts. Four players ended at the quay, Nera was on the road and Serev remained at the hearth. |

Elara arrived after 478 active seconds. The director paused after 525 active
seconds. All 141 entries had distinct ordered receipt IDs. The final roster
matched the durable world after reload. Ledger search found the negotiation.
There were 90 player steps, 11 traveller steps, 16 escort actions, 21 player
lines and three NPC lines. Nine of eleven declared follow-ups were executed.
The group disagreed about where to meet. Some comments still referred to the
roadblock after passage was granted.

The first two stops were premature traveller steps. The host had treated five
wall seconds as enough for a six-second world action. Of 15 refused requests
counted as retries, 14 occurred before the readiness fix. The remaining one
was a contested submission. Separate counters recorded 49 observation waits
and 14 stale speech drafts. A local Gemma fallback failed during play.
The separate fallback tests passed with the model warm after the first cold
attempts failed. The final changes to wait for a witness's pending events,
attribute visible work and allocate check seeds in the kernel were checked
separately. These figures do not measure those changes.

## Second watched escort on 22 December 2026

The Windows run used commit `6bc084f`, a fresh world, an empty ledger and
the same six characters and primary and secondary routes as the first
escort. Three character creation requests timed out before play. Retry
preparation reused the existing seats. No operator selected a player action,
changed models or resumed the game during play. The Nemotron route was
unavailable and Serev continued on GPT-OSS. The local test suites shared
the computer during parts of the run.

| Replay entry | Verified result |
| --- | --- |
| 4–24 | All six volunteered. |
| 87, 93 | Torren guarded. Cinder negotiated passage with a 9 on the die, 10 total against 10. |
| 97–128 | Six distinct rally receipts. All six shared Elara's square at 124 and 125. A line at 125 incorrectly described two present companions as still travelling. |
| 133 | Five were in escort range when Elara left the crossing. |
| 164–169 | The six gathered within one step of the quay before the traveller. They moved out of escort range for part of the leg. |
| 229, 232 | Elara arrived safely. Lark subsequently proposed returning to the crossing. |
| 251 | Nera and Vesper shared Elara's tile. Torren was a step away. The other three were farther away. |

The director ended after 1,177 active seconds. All 251 replay IDs were
unique and ordered. The ending roster matched a fresh database read.
There were 179 player movements, 11 traveller steps, 18 escort actions and
43 spoken lines. The host recorded 18 of 22 declared follow-ups executed,
26 stale speech drafts and zero ordinary seat retries.

| Host measurement | First escort | Second escort |
| --- | ---: | ---: |
| Entries | 141 | 251 |
| Unfinished observation waits | 49 | 48 |
| Projection rechecks | 75 | 74 |
| Mean observation request including readiness | 1,178 ms | 1,574 ms |
| Mean scheduling delay | 1,178 ms | 1,057 ms |

The two live runs had different choices, lengths and system loads. The
second had fewer waits per entry but slower individual observations.
Afterward we added checks for the mistaken attendance report, retiring
completed itineraries, losing contact at the edge of escort range and
one voluntary call for help. These changes have regression coverage.
They were absent during the live run.

In a separate read-only check we alternated the order of the original
`6b09bd6` and follow-up PostgreSQL adapters against the paused world.
Each sample loaded an authorization view, a scoped turn, then another
authorization view. Across three rounds of six seats, median times were
273 ms and 224 ms respectively. All 18 pairs matched on the scoped branch
projection, events, perceptions, controller, command history, actors,
worlds and runs. This comparison excludes network, model calls, the
witness gate and the rest of the observation pipeline.

## Portable Last Lantern

The [fresh escort run with private intentions](verification/last-lantern/2026-12-23-escort.md)
includes the observed timing, fallback behavior, brief losses of contact
and a breakdown of uncommitted speech.

Exercise the escort and turn recovery from the repository root with
`uv run python -m pytest tests/unit/kernel/test_convoy.py tests/unit/kernel/test_lantern_coordination.py tests/unit/kernel/test_lantern_commitments.py`.
The commitment cases interrupt a speaker, fail a provider, reload a seat
and check fresh choices, uncertain delivery, route rebinding, nearby speech
and independent readiness. In a [watched run](verification/last-lantern/2026-12-23-commitments.md),
include open plans when reconciling offers, compare stale drafts per speech
choice, and report scheduler delay separately from session length.
Run `uv run python -m pytest tests/unit/kernel/test_lantern_freshness.py`
for concurrent mixed menus, a protected reply, a distant companion's
movement, changes of coverage and a newly occupied tile. A blocked
speech read must leave the listener free to act. A newer warning during
that read must still stop the original action. In a live game,
compare both [refusal rates and delivered dialogue](verification/last-lantern/2026-12-23-freshness.md).
Include the ordinary menus in which speech remained available, then
compare the roster and dialogue with the committed ledger.
Run `uv run python -m pytest tests/unit/kernel/test_lantern_decisions.py`
to exercise old speech leaving the history, repeated warnings, optional
replies, gathering, deliberate departures and interrupted trips.
Run `uv run python -m pytest tests/unit/kernel/test_lantern_hearing.py`
for distance estimates, volume selection, overlapping speakers, address
retention, moving remarks and voluntary interruptions at a rally.
On a [fresh escort](verification/last-lantern/2026-12-24-hearing.md), compare
stale and committed lines per choice. Cross-check replay recipients with
the original direct text grants before counting successful addresses.
In `tests/integration/test_agent_play.py`, check the same observer before
and after restarting the application, different observers of one line
and the same observer after another utterance.
Include `tests/integration/test_lantern_convoy.py` in the PostgreSQL lane.
Also run `tests/integration/test_four_witnesses.py` for independent delivery
before publication and recovery after a crash, and
`tests/integration/test_agent_play.py` for parity between scoped and full
observations. Check the escort with both a slow DM and a separated volunteer.
Measure witness checks, observation requests and scheduler delay separately.
Use the committed positions at departure, arrival and the last frame to verify
attendance. Count volunteers and rallies separately. Record preparation
timeouts apart from retries during play. A stale draft has no speech receipt.
For a handoff, check the speaker, listener, witness and grid distance. A
heard offer can be remembered even if the listener never saw the speaker
volunteer. Replay intervals outside every volunteer's two-step reach using
the [coverage method](verification/last-lantern/2026-12-22-escort.md#how-long-the-traveller-was-alone).
Record the director's full observation duration separately from the peer
request. Repeat latency measurements with the same model settings.
See the [escort walkthrough](LAST_LANTERN.md#the-princess-escort).

The convoy integration case exercises the authenticated player connection.
It tests access, refresh before proposal, duplicate receipts and restored
membership across app reconstruction. For a live model run, follow the
[escort instructions](LAST_LANTERN.md#the-princess-escort) and compare the
feed, replay and ending with committed actions. An independent decision to
decline or withdraw is a valid result.

Run `uv run python -m pytest tests/unit/kernel/test_lantern_routing.py` and
`npm --prefix frontend run test -- src/features/admin/LanternRouting.test.tsx`
to check route selection, failures and cooldowns, restart, key isolation, and
ready or paused configuration. On a disposable table select **Use six different
models**, check **Secondary models**, and prepare the group. Use **Change models**
to edit a backup, save, then reload. Check that the table stayed ready and
the new selection persisted before starting any paid play.

Run `uv run python -m pytest tests/unit/kernel/test_lantern_scenes.py` for
independent arrivals while another actor blocks, shared interaction ordering,
promise cancellation, and save contention. The real open-handle test requires
Windows. Run `tests/integration/test_lantern_transaction_reuse.py` with the
PostgreSQL integration stack to check new transactions, rollback, session
reset and per-actor isolation inside one request. Include the host reuse
case to exercise cleanup between requests, eviction, dead connections,
rollback, independent transaction IDs and nested access.

Run `uv run python -m pytest tests/unit/kernel/test_shipment.py` for cargo,
privacy, navigation, conversation, projection delays, redundant reads and
settlement. The agent-play
integration suite compares scoped and unscoped turn data and checks the witness
action and its retry after restart. Run `tests/integration/test_projector_ordering.py`
with the integration stack to check ordered delivery, event-specific duplicate
detection, memory retention and handoff. On a disposable installation,
`tests/e2e/test_lantern.py::test_shipment` starts a Rules session and checks
the new session ID, the same world, joint participation, payment and automatic
stop. It can close the current sitting. Never target a user's live table.

Run `uv run python -m pytest tests/unit/kernel/test_lantern.py tests/unit/kernel/test_lantern_story.py tests/unit/kernel/test_lantern_ledger.py tests/unit/cognition/test_expedition.py`.
This covers announcement follow-through, duplicate speech, interruption, a transcript
longer than the feed, scoped recall, private archives, replay and restart. For the browser test,
use a **disposable** Compose install started with `--lantern` and change the initial
administrator password. Set `TTDM_BASE_URL` to its numeric loopback origin,
`TTDM_LANTERN_E2E=1` and `TTDM_LANTERN_TEST_PASSWORD` in the test process only.
Run `uv run python -m pytest tests/e2e/test_lantern.py` with Chromium installed.
This creates a new world and checks the no-model trip, pause, reload, resume,
mobile map expansion, six causeway visits, six fresh returns and the completed sheet.
It checks the context panel, transcript search, and that seeking from opening to
final frame and back leaves the server's completed game unchanged.
The same browser test continues the adventure, waits for autonomous activity,
checks that a stale request fails, closes a second outing, then switches back
from a disposable table. The session test in `tests/integration/test_agent_play.py`
checks the previous notes, agent access and safe retries after application restart.
The peer quest test also checks contact, acceptance, movement evidence, reward
and receipt replay. The story tests shorten the timer, exercise rejected and stale
decisions, verify a backup gets a new menu and replay an interrupted DM cue.
The browser test starts a timed hour and pauses it early.

For an optional live check on an isolated installation, configure the host's
[OpenRouter and Ollama defaults](OPERATIONS.md#openrouter-defaults-and-artwork).
This can spend credits. With no saved profiles, verify the DM and player defaults,
click **Use six different models** and start a guided game. Check **Last decision**
for each seat and verify six return receipts in the sheet. A completed trip alone
does not establish which models answered. Use the provider failure tests in
`tests/unit/kernel/test_lantern.py` for offline recovery coverage.

For the independent-seat check, start a separate empty loopback Last Lantern
installation. Use the base URL and password settings above, set
`TTDM_LANTERN_RECOVERY_E2E=1` and run
`uv run python -m pytest -m e2e -s tests/e2e/test_lantern_recovery.py`.
The browser prepares six seats, reserves Nera for a synthetic A2A visitor
and pauses that controller through the host API. It checks the warning, all
five other seats getting turns and the director returning to Nera. At least
two companions must commit actions. The report lists anyone scheduled without
a receipt separately. Nera must remain paused on the same epoch when the host
pauses the table. Use a fresh installation for each run. For live local
decisions, set `TTDM_OLLAMA_FALLBACK_MODEL` on the server and
`TTDM_LANTERN_TEST_LOCAL=1` in the test process. The DM, Torren and Cinder
must record local decisions. The other three use Rules.

## Hosted outings

Run `uv run python -m pytest tests/unit/cognition/test_outing.py tests/unit/cognition/test_character_actions.py tests/unit/kernel/test_agent_play.py`
for encounter eligibility, masked ally threats, invitation consent and verified arrivals.
With the integration stack enabled, run `tests/integration/test_agent_play.py`
to verify closure, redaction, peer denial and idempotent retry across restart.
Run the built UI with `tests/e2e/test_human_play_closeout.py` to check the DM
download, private note boundary and mobile layout. For a live check, record a
new session range, inspect the last accepted step for every member and verify
the lobby and sheet after the director exits.

## AI provider settings

Run `tests/unit/cognition/test_provider_settings.py`, `tests/unit/cognition/test_provider_profiles.py`
and `tests/unit/kernel/test_provider_settings_api.py`. The agent creation integration
suite checks that separately initialized workers see assignments and removal. Build the UI,
then run `uv run python -m pytest -m e2e tests/e2e/test_provider_settings.py`. It uses a
disposable administrator, mobile and desktop layouts and a synthetic hosted credential.
The optional loopback model variables below enable a real connection test. No hosted
account is needed. Keep browser traces private and out of version control.

## AI player creation

Run `tests/unit/identity/test_agent_players.py` and `tests/unit/kernel/test_agent_creation.py`.
Use the disposable integration stack for `tests/integration/test_agent_identity.py`
and `tests/integration/test_agent_creation.py`. They cover upgrade from 038, non-login
constraints, retries, roll persistence, controller ownership, restart and rewind.
Build the UI and run `uv run python -m pytest -m e2e tests/e2e/test_agent_creation.py`.
The browser exercises a peer with a fixture concept. To also exercise a real local
author, set `TTDM_LIVE_CREATION_BASE_URL` to `http://127.0.0.1:11434/v1` and
`TTDM_LIVE_CREATION_MODEL` to an installed model. The live Hermes settings below
also enable an isolated peer that requests its own rolls, uses its model to create a
character, retries the submission and commits one model-selected action.

## Hermes player connection

The unit and PostgreSQL `test_agent_creation.py` suites use one-action windows
to exercise the same limit as a long campaign. They cover host authorization,
explicit pauses, campaign completion, renewal retries, a new action after restart
and a late retry of the previous action. The `test_agent_play.py` suites retain
coverage for a human's finite grant.

Run `tests/unit/kernel/test_agent_play.py` and the disposable PostgreSQL
`tests/integration/test_agent_play.py` for discovery, privacy, step limits, current
authority, restart, rewind and duplicate actions. These tests also exercise the
first line in a quiet room, a follow-up after speaking, a reply, and ordered
delivery to a third listener across a restart and retry. Run the built UI with
`uv run python -m pytest -m e2e tests/e2e/test_hermes_peer.py`. Set
`TTDM_HERMES_SOURCE` to a trusted Hermes Agent checkout with its own `venv` to
exercise the installed A2A client during that browser test. It uses an isolated profile
and a deterministic menu selection by default. Without the variable, the browser test
covers issuance and revocation only.

The same agent play tests cover independent destinations, speech before departure,
wrong-way or forged choices and exact step retries. The PostgreSQL case rebuilds
the application between steps while two seats travel in opposite directions.
`tests/unit/cognition/test_expedition.py` checks solo travel, interruptions,
unambiguous commitments, explicit retreat after a perceived threat and captions
derived from accepted movement.

To let a local model pick the action, set two more environment variables before running
the same test. Set `TTDM_HERMES_TEST_PORT` to the port of a local OpenAI-compatible
server and `TTDM_HERMES_TEST_MODEL` to a loaded model ID, for example `gemma3:4b`.
The installed Hermes client reads its own sheet over A2A, uses its model helper at
`http://127.0.0.1:<port>/v1` to select one action, then submits the choice twice.
The test requires one committed step and revocation on takeover. An invalid model
reply fails this test. The test supplies no provider credentials and disables automatic
plugin installation in its disposable home. This checks one decision. See the
[manual agent walkthrough](HERMES_A2A.md) for an ongoing session.

Operator recovery tests exercise a truncated provider response, a fresh read after restart,
the durable run budget, and a real shared-clock cooldown. They verify that resuming a
temporarily blocked move keeps earlier receipts and commits each move once.

`tests/integration/test_last_lantern_replan.py` seats the four Last Lantern characters in a
durable campaign. It moves a prospective contact out of range and separately exercises a
quest with a wrong main waypoint and a valid authored alternate. Both cases restart the API
before applying the replacement and verify the original outcome, retained receipts, and replay.

Set `TTDM_LIVE_QUEST_BASE_URL` to a running local OpenAI-compatible endpoint and
`TTDM_LIVE_QUEST_MODEL` to its model ID to run the live-model case in that file. It uses
128 output tokens, verifies that the original response checks readiness, then has the local
model pick between two reachable authored routes. It checks the pinned outcome
and durable replay and supplies no scripted model responses.

`tests/integration/test_reference_library.py` runs the Redis indexing queue, checks
the cited page after API recreation, exercises player and cross-world denial, and
checks which private references reach the configured operator planner.

`tests/integration/test_campaign_revision_resume.py` creates a new world after archiving
a timeline through the normal rewind workflow. It restarts the API, verifies the new live
run, and compares the preserved archived and successor state hashes.

`tests/integration/test_campaign_status.py` starts actual world and operator worker processes
with PostgreSQL and Redis. The cases distinguish ready HTTP from an overdue clock and confirm
that the operator reports an observed provider error and recovery without returning private data.
`tests/integration/test_campaign_run_limits.py` verifies the upgrade from migration 035, run-scoped
planning reservations, concurrent budget use, append-only enforcement, and final verification
retry after a worker restart. The wheel verifier includes migration 039.

`tests/integration/test_campaign_story.py` exercises both autonomous routes, the consequences
of walking away, typed model proposals, and learning from accepted human actions after a restart.

Campaign setup tests exercise manager authority, invalid cross-references with no partial writes,
resident creation, existing-character placement and operator-only facts. The PostgreSQL journey
restarts the API and verifies an exact retry, one setup event, no sensory grants and replay of the
complete resulting projection.

Faction plan tests check leader authorization, limited intelligence, resourcing and transfer
of a finite local stock, and scheduled work invalidated by a change in leadership. The
PostgreSQL worker test scopes the plan to a controlled leader and then runs the world clock
with no player requests after restart. It verifies the faction stock and full replay.

Divine petition tests cover current follower control, the condition known at petition time,
power, cooldown, and exact effect expiry. The PostgreSQL worker test restarts after a committed
petition, applies the blessing once, expires it without player requests and verifies replay.

The [Section J acceptance cases](verification/section-j/acceptance.md) exercise two
routes from the same story, a required raid and scheduled faction activity without player
requests, and a restart between setup and clock execution. The unit cases also check
expired opportunities, dead informants, departed party members and conflicting fixed scenes.

The [Section K acceptance cases](verification/section-k/acceptance.md) verify exact time
and story-milestone expiry, operator access, nonlethal melee and spell outcomes, a private
pause triggered by a player, and a restored timeline where the formerly dead quest giver survives.
PostgreSQL coverage includes rollback, retry, restart, and an old worker's preexisting tick lease.

The Section L [tool inventory](verification/section-l/tool-inventory.md) has reference API
coverage for a signed-in DM, the player denial, cross-world calls, and body authority.
The PostgreSQL operator tool journey captures and locates a named checkpoint, restarts the API,
and verifies typed preparation, activation and resumption through the same public entry points.

The [operator grant cases](verification/section-l/principal-grant.md) verify a same-world
service actor, explicit timeline access, player and ordinary DM grant denial, and durable
revocation across API restart and stale control-plane synchronization.

The [durable operator task cases](verification/section-l/task-execution.md) cover upgrade from
032, private row access, an interrupted command with an existing receipt, prerequisite gating,
cancellation, and recovery from a failed step. The packaging verifier checks migration 033.

The [natural-language operator cases](verification/section-l/natural-language.md) exercise the
loopback provider adapter, durable plan recovery, clarification authorization, separation from
character speech, and rejection of tools outside the configured world grant. Regression cases
reject an inspection in place of faction creation and block completion when the planner verifies a
different condition from the manager's requested outcome.

The [operator delegation cases](verification/section-l/delegation.md) cover upgrading from
033, cancelling queued child work, and completing delegated steps exactly once after a worker restart.

The [AI DM acceptance journeys](verification/section-l/operator-acceptance.md) check three-way
rivalry, actual offscreen capital arrival, and an interrupted rewind followed by protection and
resumed story activity. The rewind test starts the CLI worker with a scripted loopback provider,
exits that process with four persisted receipts and a pending check, and starts a new CLI worker
with the provider disabled. The new worker verifies the same requested outcome over PostgreSQL.

The player scene regressions verify that a successor can start with a lower projection version
and that a pending action cursor is scoped to its original timeline. The PostgreSQL activation
case checks that an existing API client sees the new timeline after a different app commits it.

Party API tests cover redacted receipts, intended-recipient and body authority, decline, voluntary
membership, ordinary and hostile exits, and causal reunion. The PostgreSQL test restarts the API
around consent, verifies an exact retry, and rebuilds the recorded outcome through replay.
The resident-runner cases use opposing persona traits to exercise acceptance and decline.
For [creature behavior](verification/creature-agency.md), run
`uv run python -m pytest tests/unit/kernel/test_creature_agency.py` and, with the isolated
integration environment below, `uv run python -m pytest -m integration tests/integration/test_creature_agency.py`.
These tests cover control, hearing, an order revoked during deliberation, ordinary travel,
death saves, hunger, ownership and per-person memories. Durable tests rebuild the API
against PostgreSQL, compare bodies and belongings and verify branch replay.
For [resident decisions and social checks](verification/npc-agency.md), run
`uv run python -m pytest tests/unit/kernel/test_npc_agency.py` and, with the
integration environment below, `uv run python -m pytest -m integration tests/integration/test_npc_agency.py`.
These cases cover an altered charter during deliberation, voluntary changes of
allegiance, pay negotiations, masked speech, morale, application restart and replay.
The durable case restarts the worker after handoff and checks the committed `NPC_POLICY` response.
Party coordination tests exercise separately authorized leadership, plan changes, travel agreement,
normal movement, cache deposits and local withdrawals, and the effect of distance on testimony.
PostgreSQL cases rebuild the party after cache use and autonomous travel.
Those restart cases use separate PostgreSQL fixtures because the character worker reads all
due controllers in its database. Each case verifies its own party and due work.
The [Section H acceptance journey](verification/section-h/acceptance.md) covers the resident's
autonomous party role, an explicit human takeover, voluntary departure, and a funded opportunity
that survives the original giver's death.
The Chromium quest journey checks the original route and an alternate route. It verifies item
prerequisites in both console views, progress for the completed route, and the mobile reward flow.
The GitHub PostgreSQL integration job allows 70 minutes for the full suite and dependency cleanup.
It waits for PostgreSQL and Redis Compose health checks and the Qdrant HTTP readiness endpoint
before starting pytest. The CI type gate checks the same modules as the local gate, including
`identity` and `infra`.

The [August 21 integration job](https://github.com/SweetingTech/TableTop_DM/actions/runs/32482927790/job/96773037731)
at `9d5a26a3a9ba8f74251e0a91669e091ea8105297` failed after the dependency start step. GitHub retained
the failed step and exit code. The job log and dependency artifact have expired, so the original
exception is unknown. Using the Compose file from that exact revision on a fresh isolated project,
the fixture's PostgreSQL probe failed immediately after `up -d`. The probe and Qdrant readiness
check passed after the bounded dependency wait.

Recap cases compare pre-handoff, in-window, and post-takeover actions. The PostgreSQL case
checks the returning owner's access to a machine-recorded timeout handoff across restart and
matches the narrated source to the committed revision. The built console shows the recap after
reconnect and isolates it across viewpoint changes.

The [Section G supplemental checks](verification/section-g/four-criteria.md) verify profile
versions and rebuilds, concurrent takeover, recap authorization, and the actual console requests
for handoff and return.

The [Section G completion evidence](verification/section-g/completion-proof.md) includes the
persisted player-choice record after a masked attack and the campaign pause policy as seen by
a player before handoff and after reconnect.

The [Section G review follow-up](verification/section-g/reviewer-followup.md) adds direct
checks for dialogue links, learned risk and relationship-based choices, private correction
notices, identity across reconnect, and the worker's independent authority.

Controller presence cases exercise default manual control, owner opt-in and renewal, stale epochs,
competing PostgreSQL timeout workers and same-epoch write restrictions. The browser journey leaves
the actual console for the configured deadline, returns after one autonomous action, and takes
control of the same character. Its visible event feed contains the action and no handoff metadata.

Cadence cases demonstrate short and elaborate human replies, verify the exact supporting event
IDs, and check that autonomous speech keeps the learned intent and volume. PostgreSQL replay of
the choice profile after restart retains the same cadence. Loopback provider cases check the
request and exercise both a valid generated reply and a fallback for a mismatched length.

Decision-origin verification checks manual choices, operator commands, separate stand-in
authority, and NPC policy and model labels. PostgreSQL tests inspect the committed command and
model trace after separate worker execution. The existing character experience tests check the
same sensory boundary, and migration tests cover the expanded ledger constraint.

The controller handoff unit and PostgreSQL runner suites exercise an intervening heal that makes
a queued self-heal invalid. They check that the runner rebuilds context, rejects the old attempt,
and commits one replacement. The PostgreSQL test restarts the worker between attempts and checks
the command and event ledger for duplicates.

`test_character_plans.py` covers recovery planning in both verification lanes. The unit cases
exercise injury relief, a pursuing attacker and cooldown. The PostgreSQL case restarts the worker
between a committed withdrawal and MEND, verifies the predecessor command and rejects a receipt
lookup for another body.

Decisions with a configured model are tested through a loopback Chat Completions fixture and the
durable runner. The tests cover scoped action selection, matching evaluation runtime, reported
usage, bounded retry, context rejection, deterministic fallback, and one receipt per proposal key.
A real PostgreSQL command commits while a fixture provider is waiting.

Conversation verification checks the frozen speech cue, due time, and reply grounding. The
PostgreSQL case holds the original perception delivery, restarts the worker, and verifies one
committed reply with the same language, volume, cause, and correlation. Existing generated
dialogue tests also exercise fallback through the normal speech handler.

The world-time and population tests exercise activity due times at start, during rain, after
resumption, and at completion. They verify that a finished meal charges food once, preserves
the same activity record after replacement, and survives a PostgreSQL restart and a command
retry. The existing rest and life-plan cases compare physical state across whole and split
clock advances. A player view must still reveal only the perceived activity summary.

The meal interruption cases exercise simple routines, scheduled life and daily planning.
They assert a waiting work record with its original ID, the hunger cause and exact simulated
second, the same cause on the meal, and retained interruption history when work resumes.

World due-work integration cases race two claims, recover an expired lease with a fresh runner,
deny stale tokens, inject failed event publication, and verify the retry advances the clock
once and replaces its due row. They also cover pause cancellation, actor scope and retry backoff.
The existing world-time lane runs separate processes without viewers and tests restart.
Its restart test uses a dedicated migrated database. Both subprocesses still compete on the
same due clock, and their deadline and exact persisted-tick assertions are unchanged.

The [four-witness regression](../tests/integration/test_four_witnesses.py) stops projection
after the speaker and three nearby NPCs have received an utterance, before outbox
acknowledgement. A new API instance and projector retry the same event. Check the original
observation IDs, four-decimal confidence, hidden distant listener, restricted mind reads
and operator queue depth before and after recovery.

The projector-ordering integration case holds one event at the branch head while a second
worker attempts to claim later work. It interrupts projection after persisting observations,
checks that character advice waits through the retry, and verifies each original observation
exists once after the second worker drains the branch.

Checkpoint hold tests exercise the canonical action and controller fence, retained retry receipts,
full completion of the pinned outbox prefix, and active hold recovery after PostgreSQL restart.
The migration checks also verify actor-scoped hold access and the release-only update grant.

The complete capture test combines a frozen body secret, a materialized population member and
an outbox-delayed observation in one PostgreSQL archive. It checks the scoped receipt, source
artifact integrity, repeat capture, and reconstruction of private records after restarting the API.
It also advances the original branch and reopens the earlier archive to verify the exact
evidence prefix. Corrupting a source file after capture prevents reopening until it is restored.

The automatic checkpoint tests capture the exact event cut and then restart the app while its
outbox row is leased. They verify archive publication and automatic release after projection.
The simulated-time test checks that crossing multiple intervals publishes one committed cut.

The retention tests exercise the 023-to-024 upgrade, migration rollback, runtime role
scope, archive integrity, and retry after a restart between retirement and file cleanup.
They verify that the newest completed archives, manual captures, and pins survive.

Timeline lineage tests cover backfill from 024, DDL rollback, cold hydration, role-scoped
pointer reads, trial isolation, and receipt replay after a canonical branch becomes archived.

Revision preparation tests cover epoch and role checks, an exact candidate based on an
earlier cut, durable retry and cancellation, and retention protection for the planned source.
They verify the 025-to-026 migration, rollback, and cleanup after cancellation.

The knowledge reconstruction case restores earlier testimony for its witness, compares the
retained grant, and checks every mapped reference used by its memory. Later funeral dialogue
stays outside the candidate, and an out-of-cut memory source fails validation.

Activation cases interrupt the transaction after writing the restored state, restart, and
retry the same request. They verify the single active pointer, old receipt retry, the
retained witnesses and human choices, offscreen population, and replay after restart.

Resume tests interrupt the operation after clock configuration and verify rollback of the
clock and controller changes. They retry after restart, run real world and character workers
on the successor, and verify scope, the prior receipt, and upgrade from a paused 027 revision.
An ordinary player without a controller assignment also waits for the resume boundary.
`tests/integration/test_campaign_restore_mechanics.py` covers 028-to-029 upgrade and
rollback, rejection of a mismatched restore hash, and play inside a restored encounter.
`tests/integration/test_campaign_corrections.py` covers raid damage, death and witnessed
resurrection, an interrupted rewind, restoration of quest escrow and relationships,
private corrections, invalid scope and batches, and successful play and replay after resume.
`tests/integration/test_campaign_planned_corrections.py` verifies atomic rollback after
the correction is staged, database rejection when the write is omitted, restart and
idempotent retry, deterministic replay, and upgrade from migration 030.
Activation tests also interleave a narration request with the pointer switch. They verify
that the old request fails, player reads hide the archived entry, an audited entry survives,
and successor narration and knowledge
return only retained testimony after restart. A separate case checks upgrade from 031 and
transactional rollback of the narration fence before the upgrade.

The separate-process receipt-revocation case in `tests/integration/test_quest_evidence.py` first
proves the database grant is revoked while the original API cache still says read-all. It then
requires both a new reward response and a cached acceptance receipt to exclude private quest
deltas, preserving original event/hash and leaving no retry writes. It failed before the bounded
current-capability read and passes with that fix, alongside the four existing durable quest cases.

Quest/offer receipt regressions assert that ordinary submissions and cached retries omit private
projection deltas and source/target provenance, privileged world-manager inspection remains
available, and the pure presenter leaves canonical result bytes unchanged. The durable quest
restart/retry/replay case also checks receipt redaction without losing stored source evidence.

Quest coverage is in `tests/unit/kernel/test_quest_evidence_api.py`: all-objective completion,
unique defeats, post-acceptance offscreen work, funded rewards, settlement/retry, physical giver
availability, reference-only forgery rejection, ownership, public/fiction privacy and human/agent
trial parity. `tests/integration/test_quest_evidence.py` checks actual PostgreSQL source-command
provenance, restart/replay, late retries, concurrent reward workers and atomic physical/evidence
rollback on publication failure. `tests/e2e/test_quest_evidence_isolated.py` runs the built SPA:
accept a perceived offer, move, deliver through an authorized trade, observe journal progress,
claim once on mobile, and reject forged progress/reward syntax without a command request. It
also checks focus, console errors and horizontal overflow. These gates do not claim autonomous
quest planning or whole-campaign acceptance.

Trade authority regressions are in `tests/unit/kernel/test_trade_offers_api.py`: fixed maker terms,
carried escrow conservation, contact/visibility/incapacity, forged intent rejection, both-body
costs, passive rest interruption, expiry/partition/refund, retries and human/agent trial parity.
`tests/integration/test_trade_offers.py` uses actual PostgreSQL for restart, late retry, expiry,
recorded replay, publication rollback and concurrent separate workers. Existing final-weapon
trade regressions now require explicit buyer consent and retain equipment/read/replay assertions.
`tests/e2e/test_trade_offers_isolated.py` exercises the built SPA at desktop/mobile sizes: select
a perceived quote, prepare/focus and submit, refresh remaining stock, and reject a withdrawn offer
without losing the draft. It checks console errors and document overflow. Parser tests reject
invented taker terms. These tests verify C6 trade wiring, not autonomous quest/planning completion.

`tests/unit/kernel/test_derived_combat_api.py` covers STR/finesse/training math, stale flat-bonus
override denial, explicit legacy profiles, real seeded damage, owned equipment, manager/player
authority, forged stats/resources, late configuration retry, card isolation, in-world sensory
summary and HUMAN/AGENT trial parity. `tests/integration/test_derived_combat.py` verifies actual
PostgreSQL stat/equipment restart, retries, replay and injected publication rollback without
inventory/cost changes. Frontend parser/live-sheet regressions cover intent-only equipment and
canonical score display through one existing request. The actual built-SPA journey
`tests/e2e/test_derived_combat_isolated.py` equips a shortsword, observes a canonical score/bonus
change, then equips a spear on mobile while offscreen gardening advances on the same clock.

Initiative cases in `tests/unit/kernel/test_initiative_api.py` cover seeded order, own-only wait,
invalid/overlapping/outsider requests, human/agent trial parity, concurrent retries, partitioned
offscreen work and actual autonomous runner suspension/resume without budget loss. Durable tests
in `tests/integration/test_initiative.py` verify restart, late seed-override retry, replay, concurrent
transactions and injected event-publication rollback. Canonical score ownership also runs through
the reference and durable character-resource regressions. The actual Chromium journey in
`tests/e2e/test_initiative_isolated.py` preserves a rejected off-turn draft, advances the clock,
then commits the same intended guard and checks desktop/mobile rendering.

Rest regressions in `tests/unit/kernel/test_rest_recovery_api.py` cover fixed thresholds/caps,
long-rest cooldown, physical/damage interruption, denied parameter overrides, incapacity,
human/agent trial parity, offscreen routine/sleep recovery and whole-versus-split clock advances.
`tests/integration/test_rest_recovery.py` verifies actual PostgreSQL restart, late retry,
recorded replay and injected atomic rollback of body/activity/clock/ledger. The built-SPA
`tests/e2e/test_rest_recovery_isolated.py` submits `/rest long`, observes live 2/12→5/12→12/12
health and mana recovery, then interrupts a short rest from the mobile console with `/guard`.

Death/recovery regressions cover exact six-second saves, natural 1/20, stabilization, death,
clocked recovery, permanent-condition preservation, trusted seed provenance, late retries,
whole/split advances, 0-HP healing, dead-target rejection and contact/forged first aid. New
dead/unconscious sight/sound grants are rejected. Run `uv run python -m pytest
tests/unit/kernel/test_death_recovery_api.py`. The integration lane for
`tests/integration/test_death_recovery.py` verifies actual PostgreSQL restart, seed/timer
preservation, recorded replay and rollback after an intermediate save. The built-SPA journey
`tests/e2e/test_death_recovery_isolated.py` sends first aid through the human console and observes
stable recovery without editing the authored card.

The complete PostgreSQL/RLS/worker integration CI job has a 35-minute limit to accommodate
the full suite under runner load. Every integration test still runs; a timeout is incomplete
verification and must not be reported as a pass.

Roster recovery tests cover missing/finished runs, preparation/final-publication failures,
retry deduplication, reassignment, shared seats, removal, epoch fencing and rejoining without
losing the body or pinned binding. The durable lane verifies seat/control rollback, restarted
retry, runtime-owner forced-RLS denial and paused runners after removal. Migration013 is tested
on a clean install and012 upgrade, transaction rollback, repeat application and least-privilege
function grants. These are A2/A3 checks; full A2–A8 acceptance also requires the two-client UI
journey and restart described in the campaign checklist.

Console regressions cover same-version projection, cancelled/out-of-order reads, monotonic
versions, reconnect, denied-access clearing, pinned bodies, draft/focus preservation and stale
read labels. Readiness tests cover delayed other-body evidence, stored confidence precision and
rejection of changed source/body/payload/time/confidence. Map tests cover translated/negative
coordinates, unknown/out-of-bounds positions, player configuration denial and hidden-zone/model
context exclusion. `tests/e2e/test_human_play_closeout.py` uses isolated PostgreSQL, two real
cookie-authenticated Chromium clients, the built SPA and a real projector. It exercises DM
invitations, movement, dialogue, attacks, polling health/position, more than four tokens,
viewpoint/draft isolation, unsupported-command guidance without a POST or draft loss, offline
recovery and app restart at the same URL. Parser/API regressions also reject unknown slash
commands before any network request. Run it with
`TTDM_INTEGRATION=1` and the integration database/Redis settings in the existing browser lane.

Timed-effect tests cover mid-step condition/blessing expiry, permanent-source preservation,
independent stacks/capacity/retries, world authority, rejected caller expiry/death values, legacy
blessing anchoring and split-versus-whole weather/effect/readiness boundaries. Manual activities,
coarse routines, life plans, goal planning and social attendance cannot accrue blocked work;
missing-health bodies remain unavailable. Run `uv run python -m pytest
tests/unit/kernel/test_timed_effects_api.py tests/unit/population`.
The integration lane for `tests/integration/test_timed_effects.py` verifies reference/durable
parity, restart/late retries/replay, rollback after an injected intermediate-boundary failure and
restarted autonomous recovery. `tests/e2e/test_timed_effects_isolated.py` exercises the built live
sheet, incapacity/readiness rejection, expiry/recovery, unchanged authored card and offscreen work.

Shared-clock action tests exercise physical durations, body-owned movement speed, non-overridable
costs, retry/no-write rejection, actual concurrent reference submissions, finite guard expiry,
self-only scene readiness and controller wait/race/resume. Run `uv run python -m pytest
tests/unit/kernel/test_action_time_api.py tests/unit/kernel/test_world_time.py`.
The integration lane for `tests/integration/test_action_time.py` compares reference/durable state,
restarts and retries real resource effects, verifies ledger replay, races separate durable
transactions and resumes a restarted autonomous runner without wait-budget loss.
The actual built-SPA `tests/e2e/test_action_time_isolated.py` journey guards, rejects premature
movement without a new event, advances the shared clock and offscreen gardening, then moves and
observes the refreshed scene and expired guard.
Camera regressions cover ready/busy, sleeping, stunned and dead bodies, unchanged resources and
reservations, controlled-entity authorization, restart and idempotent metadata updates.

Live-sheet frontend tests cover canonical values, denied refresh without authored fallback,
cancelled out-of-order reads, explicit unbound editing, in-flight deduplication and invalid typed
responses. Run `npm --prefix frontend run test -- --run src/test/CharacterLiveState.test.tsx`.
The built-SPA journey `tests/e2e/test_character_live_sheet_isolated.py` exercises actual healing,
automatic resource refresh, unchanged card/draft, bound edit rejection, unbound setup, real role
revocation, focus retention and desktop/mobile overflow against its own ready reference app.

Bound-resource ownership tests reject all five physical fields and world retargeting for owners
and administrators, including mixed identity requests, without card or canonical writes. They
preserve identity/unbound edits and PATCH-null behavior. Durable tests repeat after restart and
compare card rows plus projection/command/event/outbox marks. Run
`uv run python -m pytest tests/unit/kernel/test_character_resource_ownership.py` and the integration
lane for `tests/integration/test_character_resource_ownership.py`.

Character live-state tests cover actual healing and resource consumption, unchanged authored
card/version, explicit unbound source, missing/cross-world/trial projection rejection, owner/world
authorization, secret/unknown-field exclusion and no-store errors. They also check
untrained equipment, negative modifiers, active death saves and exact agreement between
the owner and delegated sheets after removing internal identifiers. A two-seat test
checks distinct starting knowledge, rejection of a different seat's turn and continued
play with an idle peer. Durable tests verify unchanged
ledger/projection counts on reads, restart equality and current role revocation. Run
`uv run python -m pytest tests/unit/kernel/test_character_live_state.py` and the integration lane
for `tests/integration/test_character_live_state.py`.

Body-capability regressions exercise zero HP, defeat, mixed-case conditions, dead flags/status,
movement/speech/guard parity, sleeping policy suspension, successful and failed human combat wakeup,
dead-target healing and self-only scene status. Durable tests verify no-write rejection, mana/wake
atomicity, retry/restart and ledger replay. Use `uv run python -m pytest
tests/unit/tabletop/test_body_capability.py` and the integration lane for
`tests/integration/test_body_capability.py`.
Actual stand-in regressions repeat incapacitated polls, inject a proposal-to-commit stun race,
verify unchanged failure/step budgets and resume successfully after recovery.

Generic cognition CHARACTER-mode regressions verify shared scoped-route receipts, no canonical
mutation, strict rejection of caller context/actions/seeds/identity/provider overrides, exact
control/run-lineage authorization and privileged evaluation separation. Durable tests repeat the
same receipt through both routes after restart. Run `uv run python -m pytest
tests/unit/kernel/test_cognition_character_entrypoint.py` and the integration lane for
`tests/integration/test_cognition_character_entrypoint.py`.

Action-randomness regressions cover caller-seed independence, logical sequence allocation,
failure rollback, concurrent commits, original retry receipts and private physical masks. Durable
tests compare reference outcomes, restart retries, real concurrent repository transactions and
ledger replay. Run `uv run python -m pytest tests/unit/kernel/test_action_randomness.py` and, with
the configured disposable integration stack, `uv run python -m pytest -m integration
tests/integration/test_action_randomness.py tests/integration/test_action_rules.py`.

Action-rule tests reject caller-selected dice/bonuses/power/cost without projection, command,
event or outbox writes. They cover owned weapon reach, hidden/walled targets, conditions,
learned spell privacy/candidates, initial card validation and stale-card resource preservation.
Equipment regressions cover final-versus-retained copies, atomic trade unequip, legacy stale
loadouts, and scene/context/retry/replay after durable restart.
Durable regressions compare human and separate-runner fixed spell effects, restart retries and
committed legacy-schema receipts. Built-SPA journeys cover both spell aliases, rejected legacy
syntax, current health after an action and mobile overflow. Logical action-seed allocation and
full combat lifecycle acceptance remain separate checklist items.

Knowledge-boundary regressions cover old learned facts beyond the recent experience window,
masked/hidden/operator/other-world/other-branch sources, pinned starting claims after card edits,
scene inspection without mind access, deity/operator knowledge separation, pending projection
and idempotent recovery. Provider fixtures retrieve older grounded testimony without kernel IDs;
durable cases exercise restart, actor-scoped reads and trial testimony isolation. Kernel tests
ensure non-sensory records never invoke a physical emission builder or audience resolver. These
tests do not establish a complete campaign rewind or a model's general semantic truthfulness.

Relationship/snapshot repair tests cover frozen physical classification, rejected fabricated
promise/rescue reactions, masked raw-event RLS, immutable retries after later updates, current
vectors across independent API processes, nested trial-only bodies and historical secrets,
metadata-distinct snapshot IDs with equal projection hashes, tamper rejection, exact base snapshot
lineage after restart/replay, and transaction rollback without partial in-memory publication.
Migration 012 is exercised on clean installs and upgrades from 011 with a retained legacy artifact.
Legacy projection-only artifacts stay readable and fail closed for new entity restoration.
Generic scenario regressions execute populated cohorts through the durable API, verify frozen
entity metadata and distinct trial identities, and check replay/retry after restart. Terminal
trial upserts preserve valid timestamps and record the original scenario failure.
The Chromium journey in `tests/e2e/test_scenario_versions.py` runs three versions of the
same definition out of order against isolated PostgreSQL and an RQ worker. It reloads
the tab during a pending run and verifies each report after restart.
`tests/integration/test_scenario_dispatch.py` covers duplicate and stale deliveries,
lost queue entries, cancellation during execution, API restart with a live worker,
interrupted trials, overlapping seeds and explicit retry. `ScenarioVersions.test.tsx`
rejects mismatched reports and failed live launches.

World-time tests cover epoch/step/executor fencing, pause/resume and manual boundaries, FREEZE and
bounded CATCH_UP, deterministic ordering/replay, trial/world isolation, empty-viewer progression,
rain boundaries and partial work, rest/cancel/movement/incapacity, and inspected activity privacy.
Durable tests run two actual `main.py world-runner` processes, restart without browser presence,
race stale applications, revoke runtime grants, exercise RLS and roll back clock/effects/weather
after ledger insertion fails. Character/world runners are tested on one branch. The built-SPA
journey shows partial waiting work and resumed work on return at desktop/mobile sizes. Browser
plugin is not available; the repository's regular Playwright/Chromium lane is used.

Scoped narration tests verify the reference and PostgreSQL routes with committed speech and
movement. The durable lane covers retention across restart, current authorization, composite
source constraints, append-only grants, and upgrade from migration 014. The wheel gate checks
that migration 015 ships with the application.

Character recovery tests cover an isolated movement cycle, repeated no-damage attempts and a
bounded speech chain with missing or foreign observations. The PostgreSQL test commits a
movement cycle, restarts the runner, verifies the alternative offered to its provider, and checks
the final controller step and pause after one committed recovery.

The [Section F unattended cast verification](verification/section-f/acceptance.md) runs the
production projector, character runner, and world runner against isolated PostgreSQL. It requires
no external model account. A local OpenAI-compatible fixture returns grounded dialogue or HTTP
503, and both scenarios must reach the same clock boundary with stable consequences on restart.
The proposal concurrency regression forces a paused clock advance to hold the branch while
proposal persistence acquires the run lock. Both receipts must commit and remain readable.

Generated-dialogue tests use a local OpenAI-compatible HTTP fixture, never a real provider/key.
They exercise the actual API/runner, multiple turns, sanitized subjective input, unknown sources,
metafiction/extra-field rejection, outage fallback, immutable retries and separate-worker/restart
provenance. A live model smoke test requires the operator's later provider configuration; fixture
tests do not establish a particular model's conversational quality or semantic truthfulness.

Tactical tests cover one-attack guard consumption, no stacking, fixed spell costs/effects, caller
power/cost rejection, live range/sight/zone/resource checks, resource rollback and idempotency,
learned guard choices through a restarted worker, 009→010/repeat migration, new option/source
guards, and retained synthetic exclusion. Browser journeys use the built console for guard/bolt,
autonomous healing and generated speech, then take control. No new screenshot artifacts are committed.

Speech/combat tests demonstrate learned reply intent/volume, basic melee and withdrawal choices
through the actual runner, history-free persona/card differences, no unprovoked/hidden targets,
and no self-reply loop. Durable tests cover equal-timestamp canonical ordering across restart,
009 clean/008-upgrade/repeat apply, evidence rollback, idempotency, stale queued attacks after
takeover, forced RLS, append-only privileges/triggers, source/option/payload/composite-FK guards,
and synthetic exclusion. Legacy movement tests verify unchanged profile hash compatibility.
The isolated speech/combat browser journey records four demonstrations through the built console,
hands control to the real runner, and verifies matching autonomous replies or attacks and takeover.
The scene refresh regression also covers a controller advancing while a reload unmounts its panel.
Review regressions cover sound-only witnesses, independently invisible combat participants, frozen
masks after visibility changes, and 90 equal-timestamp turns with a reply below the old UUID cutoff.
Durable authorization also forces a one-world actor ahead of the established bootstrap identity,
verifying synchronization preserves that identity, rejects its revocation and retains scoped RLS.

Movement behavior tests demonstrate manual choices changing actual runner movement, persona and
authored-card fallback, comparable-layout filtering, foreign scope exclusion, and rejection of
automation/advice as human evidence. Durable tests cover migration 007→008, atomic evidence/action
rollback, idempotency, source guards, forced RLS, append-only privilege/trigger checks, and profiles
surviving application recreation. `test_player_behavior_isolated.py` demonstrates five human moves
through the built console, then a matching autonomous move without training on that move.

The tactical choice lanes verify human self-heal versus assistance priority, exclusion of
strangers and former helpers who attack, comparable opportunities, restart stability, and
distinct human preference versus machine execution attribution for the resulting MEND.
An unoffered action retains its fallback when other choices have human evidence. The Section G
campaign integration test plays solo, mixed and all-autonomous phases on one run with two
character seats, the real projector, and competing durable workers. It also checks a
history-free companion's backstory choice, unchanged sensory context at handoff, and trial
history isolation after restart.
The durable presence test offsets the API and runner clocks from PostgreSQL by two minutes,
then exercises renewal, restart and timeout. It uses the real database trigger.

Controller/runner coverage includes explicit leave/pause/takeover, missing/stale human epochs,
captured old agent authority, two-worker idempotency, atomic canonical action and step budget,
paused-run and invalid-action handling, private RLS/grant revocation, handoff rollback, migration
006→007, and actual `main.py runner` process restart without a player session. Mixed-world tests
verify unowned NPC witnesses receive observations while the execution agent stays body-scoped.
Controller changes must leave character fiction/evidence unchanged.

The browser journey `tests/e2e/test_controller_runner_isolated.py` exercises Let character act →
bounded autonomous movement → budget pause → Take control → human movement, then repeats handoff
on mobile. It verifies page identity, meaningful content, no page errors, no horizontal overflow,
and desktop/mobile captures. No Browser plugin is available in this environment; the existing
pytest/Chromium Playwright workflow is used. Generated screenshots stay outside the repository.

`tests/e2e/test_campaign_console_isolated.py` serves the generated bundle in an isolated app.
It exercises keyboard run/pause and focus recovery as a per-world DM, confirms the committed
clock and visible resident work, checks narrow-screen layout, and verifies player denial of
the management route and audit. Frontend tests cover installed faction edits, private AI DM
instructions and decision reads, typed correction preview and resume, and stand-in confidence
and recap after confirmed takeover.

`tests/e2e/test_task14_durable_console_isolated.py` also runs against disposable PostgreSQL
with `TTDM_INTEGRATION=1`. It covers campaign and story installation, faction editing,
unattended clock and resident progress, private DM task execution, and timeline restoration
while a player's browser stays open. `tests/e2e/test_player_behavior_isolated.py` checks the
rendered stand-in confidence, the automatic recap upon takeover, and denial for another player.

Verification is split into deterministic function/contract checks, real durable-boundary tests,
and user-level browser journeys. The default model mode is `mock`; hosted model credentials are
not required.

## Install dependencies

```powershell
uv sync --frozen
npm --prefix frontend ci
uv run playwright install chromium
```

## Test lanes

| Lane | Command | Evidence |
| --- | --- | --- |
| Python lint | `uv run ruff check .` | imports and correctness rules |
| Python format | `uv run ruff format --check .` | deterministic formatting |
| Python types | `uv run mypy kernel persona cognition population experiments domains identity infra main.py` | typed boundaries |
| Unit | `uv run pytest -m unit` | pure functions, policies, handlers, and API composition |
| Contract | `uv run pytest -m contracts` | migration, Compose, manager, packaging, and CI invariants |
| Frontend lint | `npm --prefix frontend run lint` | TypeScript/React rules |
| Frontend unit | `npm --prefix frontend run test` | role routing, APIs, components, and user interactions |
| Frontend build | `npm --prefix frontend run build` | TypeScript compilation and production assets |
| Integration | `$env:TTDM_INTEGRATION='1'; uv run pytest -m integration -v` | PostgreSQL/RLS/restart/Redis boundaries |
| Browser | `uv run pytest -m e2e tests/e2e -v` | live authenticated workflows in Chromium |
| Wheel | `uv build --wheel` then `scripts/verify_wheel.py` | installed schema, migrations, and SPA assets |

The cross-platform dispatcher runs the fast lane:

```powershell
uv run python scripts/test.py fast
```

Equivalent wrappers are `scripts/test.ps1` and `scripts/test.sh`. Supported suites are `fast`,
`unit`, `contracts`, `integration`, `e2e`, and `all`. `all` does not start or destroy Docker
services; lifecycle remains explicit.

## Function-level coverage

Character-history/binding tests preserve existing card hashes (including Unicode), archive only
authored changes, pin running context across edits, and explicitly adopt a successor without
resetting nonempty memories or human runtime selection. Forbidden playtester profiles, foreign
bodies/runs/revisions, stale replacements, and broad scene inspection without mind access fail
closed. Durable tests cover migration-004 upgrade/backfill, RLS, grants, immutable triggers,
composite foreign keys, concurrent replacement, atomic neutral-mind rollback, app recreation, and
two actual API processes reading the same pinned identity. The isolated Chromium journey edits
a card through the built SPA, checks history/pinning, explicitly rebinds, and verifies movement,
private-feed separation, reload, keyboard use, and mobile overflow.

Basic character-action tests cover deterministic typed movement attempts, required world
capabilities, canonical versus trial authority, inspect-only access, perceived incapacity, and
no private IDs in labels. Hidden obstacles leave the catalog/evidence hash unchanged; the kernel
rejects blocked attempts without writes and commits a valid retried action once. Durable context
reads retain the same versioned catalog after app recreation.

Scene-refresh regressions cover delayed subjective projection, scoped/unknown receipt rejection,
unperceived actions, cancellation, eight-second timeout, stale responses, source-event deduplication,
world/viewpoint resets, keyboard focus, and read-only retry after acceptance. The durable test
projects an event externally twice, reads it through a stale API cache, and recreates the app.
`tests/e2e/test_scene_refresh_isolated.py` exercises a real cookie-authorized built SPA with delayed
projection, automatic movement/position refresh, dialogue, reload, and desktop/mobile overflow.

Authored-card tests cover bounded typed fiction, reserved sheet-key rejection, unchanged-card
hash stability across wounds/binding, content edits, legacy hydration, and durable identity/hash
restart round trips. Frontend tests preserve multiline editing and serialize separate claims;
the isolated character-identity browser journey exercises real build/edit/import API calls.

Unit tests cover:

- password policy, login failure/lockout, session rotation, account lifecycle, final-admin
  protection, and global/world roles;
- character build/generate/import, ownership, game hosting, eligible rosters, co-DM/player
  membership, session scheduling, and private DM notes;
- copy-on-write command execution, rollback, idempotency, state hashes, deny-by-default
  capabilities, world/run/branch lineage, and entity control;
- movement/collision, seeded combat, magic resources, economic conservation, reputation, divine
  effects, quests, dialogue, and onboarding;
- snapshot hashes, branch isolation, promotion, and replay;
- persona dependencies, fixed dimensions, constraints, provenance, lineage, compilation, and
  prompt budgets;
- perception, divergent beliefs, memory, relationships, reflex/utility/planner/model selection,
  runtime tier ceilings, fallback, and no-input-mutation guarantees;
- Parquet streaming, DuckDB filtering, weighted/stratified sampling, feasibility, tolerance, and
  population activation transitions;
- scenario lifecycle, typed branch execution, verifier evidence, normalized metrics, reports,
  checkpoints, cancel/retry, restart hydration, calibration review/promotion, and telemetry
  consent/retention.

Stochastic tests assert seed-based reproduction. Model-tier tests use typed fakes and ensure the
chosen action remains inside the supplied allowlist.

## Integration environment

Integration tests require PostgreSQL and Redis; Qdrant is included for readiness tests. Start
only dependencies with isolated disposable credentials:

```powershell
$testProject = "ttdm-gate-" + [guid]::NewGuid().ToString("N")
docker compose -p $testProject --env-file .env.example -f infra/docker-compose.yml up -d postgres redis qdrant
if ($LASTEXITCODE -ne 0) { throw "Check test ports and project before running integration tests" }
$env:TTDM_INTEGRATION = '1'
$env:TTDM_TEST_DATABASE_ADMIN_URL = 'postgresql://postgres:postgres_dev_only@127.0.0.1:5432/postgres'
$env:TTDM_TEST_REDIS_URL = 'redis://:redis_dev_only@127.0.0.1:6379/15'
uv run pytest -m integration -v
```

The fixture creates a unique database and least-privilege runtime role, applies migrations, and
drops both afterward. It does not reuse the application database.

Integration assertions include:

- fresh apply, repeat apply, ordered migration state, and checksum-drift rejection;
- identity bootstrap, forced password change, session cookies, password reset, role sync, portal
  ownership, restart hydration, and private field isolation;
- composite world/branch/run foreign keys and branch-scoped entity IDs;
- forced RLS with absent, valid, cross-world, and malformed actor context;
- append-only enforcement even for table-owner attempts;
- projection/command/event/outbox atomicity, durable idempotency, entity-secret redaction, and
  rollback;
- replay bases and multiple same-state snapshot boundaries;
- persona lineage, cognition/relationship/runtime-assignment persistence, population lifecycle,
  scenario/job/trial/report restoration, telemetry deletion/retention, and Redis worker retry.

Persona-purpose tests also verify excluded player/interface traits cannot reenter character
prompts, historical playtester hashes/UUIDs stay stable, character profiles survive repository
reload, mismatched blueprint/profile purposes roll back, and upgrade from migration 003 preserves
legacy rows. The integration lane creates and drops a separate disposable database for that
upgrade; it never downgrades the application database.

Character-context tests inject foreign-world, abandoned-branch, foreign-observer, operator-tagged,
and ungranted evidence, plus forged belief/memory summaries. None may become model-facing facts.
Frozen grants remain usable after the observer moves. Context hashes ignore wall-clock generation
time, and an actual API process restart must preserve context evidence. API tests also verify
viewpoint authorization, evaluation role gating, and rejection of caller-authored character decisions.
Current visual context must honor blindness/acuity while retaining self and previous experience;
distinct belief subjects must retain consistent context-local references without kernel IDs.

Trusted-proposal tests verify exact pinned inputs, forbidden caller policy fields, actual body
control, a retryable subjective-projection barrier, and absence of hidden/operator/abandoned-branch
facts in live policy inputs. Advice leaves canonical state and human runtime assignments unchanged;
only a separate normal kernel submission applies it. Disposable PostgreSQL tests cover migration
005→006, forced RLS, append-only grants/triggers, receipt/binding/trace constraints, concurrent
idempotency, atomic rollback, fresh cross-process state and real API process restart. Isolated
browser tests request advice with the ordinary session cookie and exercise normal command refresh.

Compiled-profile retries reject changes to every persisted profile field and leave the original
usable after rollback. Browser authorization tests reject cross-site, opaque, malformed, and
wrong-port login origins without issuing a cookie, while preserving same-origin login.

Sensory regressions cover zero, invalid, non-finite, and sub-precision acuity, mixed modalities,
and stronger indirect portal paths under reversed ordering. Reference and durable API tests
both deny foreign-world and uncontrolled-mind reads while allowing a controller's own mind.

Stop only the project created above in the same PowerShell window. Confirm that its
listed services are the disposable dependencies before removing their test volumes.

```powershell
if ($testProject -notmatch '^ttdm-gate-[a-f0-9]{32}$') { throw "Missing test project" }
docker compose -p $testProject --env-file .env.example -f infra/docker-compose.yml ps
docker compose -p $testProject --env-file .env.example -f infra/docker-compose.yml down --volumes
```

## Browser journeys

The hosted table regressions are `tests/unit/kernel/test_hosted_access.py` and
`tests/integration/test_hosted_access.py`. The latter creates an isolated database and races
two application instances for one player slot. Both verify cookie-based role revocation,
invitation consent, session privacy and rejection of cross-game session updates.
The built UI journey in `tests/e2e/test_human_play_closeout.py` also requires
`TTDM_INTEGRATION=1` and the integration dependencies.

Use the [GUI playtest guide](GUI_PLAYTEST_GUIDE.md) to walk through the desktop launcher and
browser controls on a current installation. Use the [terminal and API playtest](PLAYTEST_GUIDE.md)
for the manual acceptance run against a fresh durable stack and the extra typed checks.
Record actual model use, unattended progress, player handoff, restart, and timeline behavior
separately. The browser and integration fixtures below can run with controlled model responses.

Start the full stack:

```powershell
uv run python scripts/manage.py start
$env:TTDM_BASE_URL = 'http://127.0.0.1:8000'
uv run pytest -m e2e tests/e2e -v
```

Playwright verifies:

- a fresh browser can sign in with the bootstrap admin and must change the password;
- all role-appropriate routes render and unauthorized workspaces are inaccessible;
- account creation, global/world role assignment, password reset, and profile changes;
- Player character build, deterministic generation, template import, statistics, and status;
- DM game creation, roster/character assignment, status, and session management;
- Control Plane world -> actor -> entity -> run -> snapshot -> branch flow;
- typed dialogue and movement update canonical state and visible events;
- persona, population, scenario, run inspection, and calibration review/promotion flows;
- completed jobs and detailed ledgers remain visible after a real application restart;
- desktop/mobile layouts have no document overflow or unexpected console errors.

`tests/e2e/test_human_play_closeout.py` uses separate player cookies and an administrator.
It checks that a pending invite grants no viewpoint, an offline submission retains the
draft, and an empty world clears the previous map, events and draft. Returning to the
original world and restarting the API must still show each utterance only once.

Deferred roster tests verify immediate clearing of another user's choices/errors, disabled saves
during pending lookups and player/co-DM switches, and rejection of obsolete responses after a
newer lookup completes. Browser verification delays a real character lookup before inviting and
updating the selected member.

The isolated regression is `tests/e2e/test_roster_assignment_isolated.py`. The committed
[A1 verification manifest](verification/a1-roster-review-2026-11-12/manifest.json) links actual
fast/type/integration/browser/build reports, their SHA-256 hashes, and the tested source revision.
Screenshots stay local and are not part of the repository evidence bundle.

Screenshots, traces, and videos are retained under `test-results-e2e/` when configured or on
failure. Those generated results are ignored by Git.

## Packaging and image verification

The wheel must contain all runtime data, not only Python modules:

```powershell
uv build --wheel
uv run python scripts/verify_wheel.py dist/tabletop_dm-2.0.0-py3-none-any.whl
```

The verifier extracts the wheel and checks the 80-dimension schema, ordered migrations,
SPA index, and current hashed assets. These checks remain active with `PYTHONOPTIMIZE` enabled;
unit regressions run broken package fixtures in optimized subprocesses. Build from a fresh
temporary source copy when diagnosing a packaging mismatch to avoid stale local `build/` output.

The production image gate builds from a clean context, runs as an unprivileged user, and serves
JavaScript/CSS assets with their correct MIME types rather than the SPA fallback document.

## CI mapping

- `.github/workflows/ci.yml`: Python quality/types, unit/contract, frontend, integration, and
  production-image gates.
- `.github/workflows/e2e.yml`: full Compose stack and Playwright user journeys.
- `.github/workflows/cd.yml`: tagged image build and GHCR publication.

When a failure crosses layers, preserve the earliest deterministic evidence: account/actor role
scope, request contract, idempotency key, seed, state hash, event/trace IDs, migration checksum,
and failing artifact or browser trace. Never preserve credentials or private content in logs.

Population routine coverage is in `tests/unit/population/test_runtime.py`,
`tests/unit/kernel/test_population_runtime_api.py`, `tests/integration/test_population_runtime.py`
and `tests/e2e/test_population_routines_isolated.py`. Run the repository fast/types gates, the full
integration lane, frontend lint/tests/build and the population/world-time browser journeys.
The browser journey checks the built SPA at desktop/mobile sizes; when no browser connector is
available, use the repository's Playwright/Chromium lane.

The durable population lane exercises clean schema 011, upgrade from 010 with an existing member,
idempotent migration rerun, binding/source validation, SQL freeze guards and runtime grants,
cross-world/RLS denial, injected rollback, fresh API reads, two real world-runner processes and a
subsequent worker restart. The reference lane compares coarse/split progression, including hunger
during long rain waits, partial-work lifecycle continuity and trial isolation. Build a clean wheel
and run its verifier because packaged migration expectations changed. Never point these tests at
the user's live application database.

`tests/unit/kernel/test_population_resolution.py` and the durable population lane verify the
offscreen-to-detailed transition through real controls and physical party movement. They check
unattended work, an unchanged controller budget, rejection of a prepared action after departure,
and one authorized action when the party returns. The durable case uses a fresh application
instance and the real PostgreSQL controller store. The test pauses its clock and controller
after verification so later cases sharing the test database use their own scheduled work.
GitHub allows up to 50 minutes for the complete PostgreSQL integration lane.

Life-plan coverage is in `tests/unit/population/test_life.py`,
`tests/integration/test_population_life.py` and `tests/e2e/test_population_life_isolated.py`.
Reference tests compare coarse/split travel, sleep and attendance; cover blocked routing, saved work,
repeating/overlapping commitments, hunger, injury, midnight/day cycles and unmanaged participants;
and verify sleeping character policies preserve budgets while human actions can wake bodies.
Durable tests inject rollback after movement, race two actual world-runner processes, restart
mid-commute, verify recurring meetings, replay, world/role denial and scene/context privacy, and
reject a captured character policy after the clock puts its body to sleep. They
also check sleeping sensory exclusion, immutable old audiences and immediate injury wake without
exposing private cooldowns in action receipts. The built-SPA journey
shows nearby physical travel, sleep and social activity at desktop/mobile sizes without exposing
future plans. Use the existing Playwright/Chromium fallback; no Browser plugin is installed.

Daily planning tests live in `tests/unit/population/test_planning.py`,
`tests/integration/test_population_planning.py` and `tests/e2e/test_population_planning_isolated.py`.
They compare coarse/split daily choices, midnight quotas, rain shelter, goals interrupted by
appointments, injury, displacement, missing food, fatigue during a commute and blocked alternatives.
Durable tests inject ledger-boundary rollback, retry once, recreate the API, run two actual workers
and restart mid-reaction, verify replay and role/world/scene privacy. The built-SPA journey observes
shelter/rest and completed daily work on desktop/mobile without private goal IDs or planner traces.
No provider or live application database is used.
Review regressions cover homeward steps longer than retry slots during missing food, injury and
day completion, including exact partial-step retry and API restart before arrival.

Motivated NPC coverage is in `tests/unit/cognition/test_goal_motivation.py`,
`tests/unit/kernel/test_npc_goals.py`, `tests/integration/test_npc_goals.py` and
`tests/e2e/test_npc_goals_isolated.py`. It covers distinct pinned CHARACTER traits, heard beliefs
preempting work, danger/contradiction, source-confidence caps, unheard/forged/malformed evidence,
authorization and unbound identity failures, split ticks and replay. Durable cases inject rollback,
restart the API and actual world workers, revoke a captured executor's grant and race card/body
associations while preserving authored revisions. The built SPA shows only actual weeding/rest at
desktop/mobile sizes. Use the existing Playwright fallback and disposable integration databases;
run full fast/types/integration gates because the shared clock and association repositories change.
Review regressions deny a non-admin DM another owner's private unassigned card, allow own or
already world-assigned cards, and verify reference/durable parity and exact retry. Actual perceived
events push danger/importance evidence outside the 80-entry presentation window; active choices
must persist through unrelated events, correction and a fresh API without expanding that window.
