# Operations, storage, migrations, and security

## Last Lantern host

New games use adaptive world time. Deploy the app and worker together before enabling
it on an existing clock. No migration or new service is needed. A worker can be healthy
while the simulated second stays unchanged for three ticks. Check the clock step and
next due time to confirm progress. Restart retains the fraction. In **Clock & activity**
select **Fixed speed** and apply the settings to return to the previous timing behavior.

Fresh tables enable overlapping voice noise when the district is created.
Older zones keep their saved settings. The host needs no new service or
migration. Each speaking body in an enabled location contributes one
replaceable record to the private branch projection. Restart does not
extend a voice's end time. The activity scheduler controls which players
can speak together separately from the room's acoustics.

The optional activity scheduler runs inside the host. Launch the Python
server with `$env:TTDM_LANTERN_RUNTIME = 'activities'` in PowerShell
or `export TTDM_LANTERN_RUNTIME=activities` in a POSIX shell. In a container,
pass the variable into the server process. An unset variable, `step76`
or any unrecognized value selects the earlier host for new escorts.
The selection happens when the operator starts the escort from Ready.
An existing session resumes its original version even after the environment
changes. Pre-existing saves without a version use Step 76.
New activity escorts pin fair speaking at the same boundary. Older
token sessions keep first-ready admission. A pause never saves a
reserved turn or a backlog of undelivered words.
No database migration, extra process or model credential is required.

Activity checkpoints use the existing private table storage. This change
needs no database migration or extra service. Keep the checkpoint with
its original world, branch and run. Restore the saved table before starting
its scheduler. A changed control assignment requires a new movement
decision. For a rollback, stop the host first and pair the previous build
with its matching pre-upgrade private checkpoint and database backup.
Keep the original ledger and credentials outside source control.

The private table checkpoint now includes personal landmarks, known escort
outcomes and active journeys. Protect it with the rest of the provider
directory. Speech in progress is transient. Existing saves populate memory
as characters observe the world. No SQL migration is required.

When running isolated playtests, record each test's Compose project or
loopback ports and data directory. Pausing a game leaves its workers online.
After exporting the replay, check `docker compose ls`, `docker stats --no-stream`
and container restart counts. Stop only the verified idle test project with
`docker compose -f infra/docker-compose.yml -p <test-project> stop`.
Keep its volumes and the regular installation intact. For a native run,
stop the test host before shutting down its dedicated database. Check for
other users of a shared cluster first.

For a retired test project, confirm the project label, stopped state and
data mounts with `docker inspect`. Use `docker update --restart=no <test-container>`
on each retired container that still has a restart policy. Check that
each reports `exited` and `no`, the expected volumes remain attached, and
the regular application still reports healthy. Compose recreation can
restore the policy from the Compose file. Repeat this check after future
test runs. Close the test viewer and verify that its loopback ports are free.

The escort and shipment share the opted-in host's existing private volume.
Both run in the app without a new service or migration. The escort allows
30 minutes of active play and the shipment allows three hours. Pausing
preserves the remaining allowance. Keep Docker running and the original
hosting account signed in. Closing a tab leaves the director running.
Allow for up to six hosted players and a DM request in flight. Local inference
keeps its separate two-request cap. More simultaneous decisions can increase
API spend per minute. A stopped director can leave
an unclaimed reward or undelivered crates. Check the ledger before resuming.

| Dashboard state | Operator action |
| --- | --- |
| **Preparing** stopped with a timeout | Check connectivity and the selected provider, then use **Retry preparation** on that table. Existing seats are reused. |
| **Ready** with visiting seats pending | Collect each key once and pass it privately to its intended agent. Confirm the agent is connected. |
| A hosted decision stalls | Open **Company** for the last usable route, failures and retry time. Check the [fallback order](LAST_LANTERN.md#play-with-live-models) and verify the local model is installed and running. Pause before changing models. |
| **Escort** paused mid-journey | Check the last committed traveller position and remaining time. **Resume game** continues the same outing. |
| **Explore** paused with an escort ending or time limit | Read the final stage, then check **Ledger** and **Replay**. Resuming now starts exploration. The escort result and history stay on the table. |

For a stalled crossing, check the rally receipt, who is close to Elara and
whether the world clock has passed any hold. Waiting for a volunteer is a
possible gameplay outcome. See the [escort rules](LAST_LANTERN.md#the-princess-escort).

With `TTDM_LANTERN_ENABLED=1`, budget for up to 16 idle PostgreSQL
connections per application for A2A traffic, plus up to four idle scene
and witness connections per running director. Active transactions need
additional capacity. Checkout discards connections idle for over 30 seconds.
An idle connection can stay open until the next checkout. Director reads
release their pool when the director stops.

Reuse requires the same database configuration and actor. Between scopes
the host discards session state, including temporary tables and prepared
statements. It refreshes the connection before starting another transaction.
It never reuses an observation, grant or open transaction. A lost connection
after a query starts still requires the normal receipt checks.

For local diagnosis, compare the director's private `observe` timing
(including readiness) with `observe_rpc` (the peer request). The
`witness_gate` counter includes checks before submissions too. The three
averages have different denominators. Keep the checkpoint private.

On Windows, dashboard checkpoint reads and atomic replacement take the same
short file lock. External readers can still block a rename. The director
retries transient Windows errors 5, 32 and 33 for up to 785 ms of backoff,
using the same flushed temporary file. A persistent failure leaves the last
good save in place. Release external file locks and check directory permissions
before resuming. A save retry never resubmits a player action.

Run `python scripts/manage.py start --lantern` to opt in for this launch. The manager
sets `TTDM_LANTERN_ENABLED=1` and supplies a loopback `TTDM_A2A_PUBLIC_URL` if unset.
For a desktop launcher that calls ordinary `start`, keep both settings in the host's
private `.env` to preserve this choice across recreations. For the default local port,
use `TTDM_LANTERN_ENABLED=1` and `TTDM_A2A_PUBLIC_URL=http://127.0.0.1:8000`.
The [director](LAST_LANTERN.md) requires the single threaded-capable Compose application
process and its internal port 8000. Use one app writer. No migration is required.

Protect the `provider_data` volume. Its private `lantern/` subdirectory holds per-host
checkpoints, party feed, profile IDs and bearer grants needed for autonomous seats.
The signed-in administrator's cookie exists only in process memory. Back up this
volume privately with PostgreSQL. Never copy its contents into a checkout or ticket.
After restart the host must sign in and choose resume. Personal playtest folders are
excluded from the Docker build.

Each new Last Lantern table creates a private SQLite transcript index beside the
checkpoint. Preserve older indexes if you want archived replays. Stop the stack
for a consistent volume copy, including SQLite journal files. Keep disk space
available for one frame and search entry per action. FTS5 ships in the Compose
app's Python runtime. No extra model, network service or PostgreSQL migration
is required for notes or search. A missing current index can be rebuilt from the
original receipts on resume. Backups retain the original phase labels and archived tables.

Preserve private `.save` files in the same directory. When switching tables the
director parks the earlier checkpoint there, including the original seat grants.
Never share these files as replays. An older recording with no private checkpoint
can still be viewed. The transcript alone cannot reconnect the six controllers.

## Private AI provider settings

Compose creates a separate `provider_data` volume at `/app/provider-settings`. The app
writes it and only the character runner and operator runner mount it read-only. Rebuild
the image and recreate these services together when upgrading. No schema migration is
needed for profiles. For a native server set `TTDM_PROVIDER_DIR` to the same absolute
private directory for all three processes, outside the checkout, static files and artifacts.
If unset, the native editor is disabled. Use one application writer per installation.

The local file stores keys in **plaintext**. The app writes owner-only files on POSIX.
Restrict the parent directory to the service account on Windows. Protect the Docker host
and any volume backups. Campaign backups exclude the credential volume. A full Docker
volume reset removes it. Restore separately or enter new keys after recovery.
Never commit profiles or put API keys in prompts, screenshots or player configuration.

An administrator can [assign a profile](GUI_PLAYTEST_GUIDE.md#choose-models-in-the-dashboard)
to any combination of the four roles. Assignments are installation-wide. Unassigned roles
retain the existing environment configuration, including any hosted provider configured
there. A failed local request never selects an unassigned cloud profile. Keys in environment
variables stay separate from the editor. Editing a profile keeps its key only when kind
and endpoint are unchanged. Delete the profile to remove a saved key.

### OpenRouter defaults and artwork

In a private Compose `.env`, set `OPENROUTER_API_KEY` and any desired model IDs.
The key alone leaves routing unchanged. Saved **AI providers** assignments take precedence
over these defaults. If no assignment or OpenRouter default exists, the previous role-specific
environment settings apply. Example settings for an installation that opts into hosted play
are shown below. Replace the local model with one installed in Ollama on the Docker host.

```ini
TTDM_OPENROUTER_BASE_MODEL=meta/muse-ember-1.1:free
TTDM_OPENROUTER_DM_MODEL=meta/muse-spark-1.3
TTDM_OPENROUTER_IMAGE_MODEL=google/gemini-nano-banana-3
TTDM_OLLAMA_FALLBACK_MODEL=gemma3:4b
```

These IDs illustrate the configuration format. Check availability, access
and cost for your account before running a hosted game.

The base model handles dialogue and character decisions. The DM model plans DM tasks and
authors hosted character sheets. Recreate the app, runner and operator-runner after changing
Compose settings. Hosted models receive player or DM context for their assigned tasks and
may incur charges. Docker administrators can inspect service environment variables.
Keep private files out of builds and version control. Never share rendered Compose output.

In **Last Lantern**, the DM and player selectors default to their respective
OpenRouter models when the key and model IDs are configured. You can also choose
another OpenRouter model with the same server key. **Rules for everyone** disables
model calls for that table. Changing defaults leaves prepared tables on their
selected references. See the [mixed party guide](LAST_LANTERN.md#play-with-live-models).

To use LM Studio as the final local route for Last Lantern, load the model,
start its local server on port 1234 and copy the exact loaded ID from
`lms ps` into `TTDM_LM_STUDIO_FALLBACK_MODEL` in the private `.env`.
Restart the reference host or recreate the Compose app to apply it.
If both local settings are present, hosted seats use LM Studio and
explicit Ollama selections still use Ollama. Clearing the Studio setting
restores automatic Ollama fallback. The app does not load or unload models.

For LM Studio models whose ID includes `muse-glimmer`, Last Lantern
uses `/v1/completions` to request the answer channel directly. The loaded
model must support the Glimmer message format. Other IDs use
`/v1/chat/completions`. Check the actual choices under **Company**.

Outside Last Lantern, with a fallback model configured, an OpenRouter connection
error, HTTP 401, 402, 403, 408, 429 or
server error switches **subsequent** decisions on that profile to the host's Ollama
endpoint for 120 seconds in that process. The next selection then tries OpenRouter again.
Last Lantern manages its own [ordered choices](LAST_LANTERN.md#play-with-live-models).
Check the private admin dashboard under **Company** for failure categories.
A selected profile can incur charges even when the answer is incomplete.
Other workflows retain their existing
retry or deterministic fallback policy for the first failed decision.
Provider tests and character reservations keep their requested model. The local endpoint
receives no OpenRouter key. External A2A peers continue to run their own models.

From the checkout, run `uv run python scripts/generate_image.py` and enter a description
to request artwork. A blank prompt cancels. For scripting, pass `--prompt "A lantern on a pier"`.
The host tool reads the root `.env` or process environment and sends only the selected
model and the supplied prompt to OpenRouter's image endpoint. It saves the returned image in
`.local-run/images/`. It does not read campaign state or start image requests during play.

For OpenRouter Muse Spark 1.1, Spark 1.3 and Ember 1.1 Free, the app requests low
reasoning effort and excludes reasoning from the reply. The probe allows 256 completion
tokens, dialogue 512 and the other roles 1,024 each. Their outgoing character schemas
omit the `uniqueItems` keyword for compatibility. The game still
requires each ability exactly once. Other profiles keep their usual request format.

## AI player setup

Apply migration `039_agent_players.sql` using the existing owner migration service.
Update the application and runner together. Preserve the game and library volumes.
The migration keeps human password rules and adds credential-free AI owners linked
to one game. Use **Remove** on the roster to end an AI seat and **Complete** or archive
games with retained agent records. Back up the database before upgrading.

The optional local character author runs through the app. For Docker Desktop with
Ollama on the same computer these are example app settings.

```dotenv
TTDM_AI_PLAYER_BASE_URL=http://host.docker.internal:11434/v1
TTDM_AI_PLAYER_MODEL=gemma3:4b
TTDM_A2A_PUBLIC_URL=http://127.0.0.1:8001
```

Use port 8000 for the regular game. For LM Studio use its actual server port and
loaded model ID. For a native app replace `host.docker.internal` with `127.0.0.1`.
The environment-configured author requires a local OpenAI-compatible endpoint with JSON output
and no API key. It receives the public game brief, player label and rolls. It is
independent of the AI DM configuration. Leave both author settings blank and the
**Character creation** role unassigned to disable the built-in author.
Recreate the app after changing the environment. If the model is missing, compare
`ollama list` and the service's active model directory with the installed model.
Retry the same pending seat once the model is available.

## Optional Hermes connection

Leave `TTDM_A2A_PUBLIC_URL` unset to disable issuance and messaging. To enable it,
follow [the operator and player steps](HERMES_A2A.md). Deploy the updated application
and character runner together. An older runner does not recognize delegated controllers.
Human delegation uses the existing controller JSON for its grant digest.
For rollback, take control of each delegated character or pause it before disabling the
setting. Disabling the listener alone preserves existing grants for subsequent restarts.
Revoke compromised keys with **Take control**, then remove them from Hermes.

Provision the [campaign DM actor](API_AND_WORKFLOWS.md#campaign-operator-principal) separately
for each world. The grant uses the existing world capability tables. The application loads it
after restart. Revoking it removes the service actor's ability to run further operator tools.
Grant timeline operations explicitly for worlds where the service may restore or correct history.

Apply migrations through `039_agent_players.sql` before starting `python main.py operator-runner`
with the same PostgreSQL runtime configuration as the API. The runner processes the current
world grant and recovers expired leases. Inspect the world's operator task endpoint for receipts,
prerequisites, delegated child IDs, failures and cancellation status.
Migration 035 upgrades already enabled optional timeline grants so the service can use the
durable checkpoint, restore and resume services in that world.

## Campaign runtime status

Use `/readyz` to check that the service and its configured dependencies can accept requests.
Use the authenticated [`operator/status` endpoint](API_AND_WORKFLOWS.md#discovery-and-health) to
check the world clock, task queue and projector together. A running clock more than five seconds
past its scheduled tick is `OVERDUE`. A paused or checkpoint-held campaign has its own status.
The world, character, projector and operator workers publish one Redis pulse per five seconds
while their loops complete. Pulses expire after 45 seconds. A missing pulse can mean the worker
has never started, exited or stalled. If Redis is unavailable, the endpoint reports that
telemetry state while retaining the durable campaign diagnostics.

Worker status is shared through the same PostgreSQL target and Redis configuration as the API.
An operator provider changes to `AVAILABLE` or `UNAVAILABLE` only after an actual planning call.
A live worker with no configured provider reports `UNCONFIGURED`. An observation older than five
minutes, or the absence of a worker pulse, reports `UNKNOWN`. The status endpoint makes no model
requests and returns no model URL, token, private task text or hidden campaign state.

## Campaign workload limits

The world and AI DM workers visit at most 32 eligible worlds or due branches per pass and rotate
through them to give later queues a turn. The character queue already batches up to 32 due bodies;
the projector takes up to 20 records per pass. These are scheduling bounds on each process.
Durable world and task leases still fence overlapping workers. Population files stream in bounded
row batches, and the world clock advances resident activities at one committed branch boundary.

`TTDM_OPERATOR_MAX_PLANNING_CALLS_PER_RUN` defaults to 1,000 and accepts 1–10,000. Configure the
same value on every operator worker. Migration 036 records append-only reservations under the
campaign operator's world grant before a provider call. Restarting, losing a lease, or losing the
response does not refund a reservation. The count covers logical planning dispatches in a live run;
request time and output tokens still have separate provider limits. A task that exhausts the run's
planning allowance becomes `BLOCKED` with `operator_model_budget_exhausted`.
A queued instruction whose timeline was archived becomes `BLOCKED` with
`operator_timeline_changed` before making a model call. Submit a new instruction on the current
timeline if the request still applies.

`TTDM_OPERATOR_MAX_VERIFICATION_POLLS` defaults to 3,600 and accepts 1–86,400. A pending final
verification uses the existing one-second minimum delay and persists its poll count. On exhaustion
the task becomes `BLOCKED` with `verification_wait_limit`. An authorized retry starts the poll
counter again and preserves every earlier verified step and committed receipt.

Automatic checkpoint retention remains set by each campaign's checkpoint schedule. Its pins and
manual checkpoints keep their existing protections. Canonical command, event, and planning evidence
remain append-only. Benchmark numbers apply to the demonstrated world size and test host.

## Campaign DM model

The managed stack starts `operator-runner` automatically. It can execute a supplied typed plan
with `TTDM_OPERATOR_MODE=off`. To enable natural-language planning, set
`TTDM_OPERATOR_MODE=openai-compatible`, `TTDM_OPERATOR_BASE_URL` to the provider's API base, and
`TTDM_OPERATOR_MODEL` to the selected model. Set `TTDM_OPERATOR_API_KEY` on the worker if that
endpoint requires a key. The deployment passes these settings to the operator worker. Use the
world grant endpoint to enable that actor in the worlds it should manage.

The quest route picker sends a short choice menu through the same provider. A local model that
can return a short JSON object can run that picker under the existing output limit. The general
AI DM planner still uses the configured output budget for longer tasks.

The task status shows persisted plans, material clarifications and stable provider failure codes.
Each generated task can replace its unfinished steps twice. The worker records the prior plan
in private progress and reserves a fresh model call from the existing run budget. The task
reports `plan_replacement_limit` if that allowance is spent. No migration is required.
Automatic planning retries use the configured endpoint, a smaller tool catalog, and separate
run-budget reservations. The worker schedules them one and two seconds after the corresponding
failure, subject to queue availability. Existing task progress records load with zero automatic
retries. A manual retry preserves the task's automatic retry count. A typed body cooldown
retries at one-second intervals up to the existing 120-poll limit.
Configure the provider and retry an unplanned task if it was blocked. A task with a saved plan
and verified outcome conditions can proceed through its remaining steps. An unfinished legacy
plan without those conditions can accept a typed outcome from the manager and resume its receipts.

Apply `020_contextual_support_evidence.sql` before updating the app and character runner.
The migration preserves existing choice rows and expands the source guard for the new version.

Apply `019_character_recap_boundaries.sql` before updating the app and runner. New command rows
receive revision stamps with their existing transaction. Prior command rows and control receipts
retain their history. Keep the ledger, handoffs, and frozen mind observations when restoring a run.

Apply `018_controller_presence.sql` before updating the server and character runner. The
controller record contains the persisted deadline. The normal runner checks it after restart.
The same-epoch database write is limited to the current owner's deadline renewal. The handoff
transaction records a separate private receipt when the runner takes over.
PostgreSQL time governs durable presence deadlines across API and runner hosts.

Apply `017_speech_cadence_evidence.sql` before upgrading the application and character runner.
The expanded constraint retains prior evidence variants and protects the optional cadence category.

Apply migration `016_decision_origins.sql` before rolling out the application and runners. It
extends the existing private command ledger constraint and applies without rewriting old origins.
Keep the application and runner on the same build so fresh decisions record matching provenance.

Deploy the same application version across character runners. They use the existing durable
controller failure count to fence rejected attempts and resume replanning after restart. No
schema migration is required. Inspect the private controller status for `action_invalidated`,
`action_failed`, or `step_limit` when a character stops.

The worker restores personal recovery plans from existing private proposal receipts and committed
command records. A restart uses the same controller epoch and due time. Preserve those records
with the branch and mind stores when restoring a durable campaign.

Scheduled replies use the existing controller and perception records. A new worker waits for
the source observation to publish and recovers the reply from that evidence. Inspect the exact
branch's projector status when private control reports `character_context_pending`.

Apply migration 014 before starting the updated application and world runner. It backfills due
work for running canonical clocks. The worker leases steps for 30 seconds on database time and
uses exponential retry delays capped at 60 seconds. Current world grants restrict queue access
to authorized managers and the assigned executor. Existing Compose services and settings apply.

The projector processes each branch's outbox in order. Inspect that branch's first unpublished
row when later observations are waiting. Its retry timestamp and stable error class identify the
pending event while other branches can continue. Restarting the projector recovers expired
claims and reuses any observations already written for the event.

Migration 021 adds persistent branch checkpoint holds. Restarting API or worker services keeps
an active hold. Use the [checkpoint hold API](API_AND_WORKFLOWS.md#checkpoint-holds) to inspect
the pinned prefix and pending projection count, then let the projector finish that work. Release
the matching request to resume commits and clock and character work. The runtime role can update
only the release timestamp, and world-scoped row security protects the hold.

Migration 022 adds append-only campaign checkpoint receipts and capture scoped to the exact hold.
Back up `campaign-checkpoints` below the configured artifact root together with PostgreSQL and
the referenced source artifacts. Keep a matching database and artifact backup so a restored
receipt still resolves to its verified content. A capture failure leaves the hold available for
inspection and retry.

Migration 023 adds automatic checkpoint rules and append-only trigger records. Keep the projector
and world runner running for automatic capture. Until projection and archive checks pass, an
automatic hold is visible through the same operator hold endpoint. A world manager can release
that request to resume play or retire its rule after release.

Migration 024 preserves existing archives. To retire old scheduled checkpoints, configure
and explicitly [apply a retention policy](API_AND_WORKFLOWS.md#checkpoint-retention).
Keep the private artifact volume available and writable when applying it. Repeat the apply
request if cleanup remains pending after an interruption. The audited manifest remains in
PostgreSQL after the file is removed.

Migration 025 initializes the continuation pointer for each existing canonical branch at epoch
zero. Apply it before starting the new API or world runner. Evaluation trials stay separate.

Migration 026 enables [revision preparation](API_AND_WORKFLOWS.md#prepare-a-timeline-revision).
Planning preserves the live world and protects the selected file until the plan is disposed of.
Cancel an unused plan to let the configured retention policy consider its checkpoint again.

Migration 027 enables activation. Keep the projector running until a revision hold drains.
Repeat the activation request after an interruption. It will reuse the hold or return the
committed receipt. A pending plan can be cancelled to release the live branch.

Migration 028 enables resume. Use the revision's reported epoch and keep the worker
services running. A controller whose owner or executor lost a required grant stays paused.
The receipt reports controller counts, and the operator can adjust control separately.
Migration 029 enables remapping pending mechanics during rewind. If activation asks for a
new plan, cancel the earlier plan and reprepare from its retained checkpoint.
Migration 030 enables typed corrections before resume. Use the successor run, epoch,
and latest state hash. If the state has changed, inspect it and submit a new correction
with a new request key. A previously committed key still returns its original receipt.
Migration 031 lets a prepared plan include corrections. If activation is interrupted,
retry the same request to reuse the hold and recover the correction receipt.
Migration 032 serializes narration inserts and rewind activation. Existing narration entries
stay available under current audit grants. Apply it before rolling out the matching API.

Receipt grant freshness needs no migration, grant or stored-result rewrite: the durable API calls
the existing protected `sim.has_world_capability` function with the submitting actor set locally
on the read transaction. Deploy the matching API/control-plane code. Role changes from a second
API process take effect for private receipt inspection without restarting the first process or
hydrating all campaign state on every command. Canonical command authorization remains in the kernel.

Quest/offer receipt privacy requires the matching API update. There is no migration or stored
receipt rewrite: nonprivileged HTTP responses omit private projection deltas, while exact-world
read-all operators retain full diagnostic receipts. Do not elevate players to recover internal
delta access; use perceived scenes and the public typed action result.

Quest contracts use existing atomic branch projections, with no migration or separate worker.
Deploy matching Python/SPA versions. Create funded contracts through manager-only typed commands;
do not migrate legacy caller-reported quest counters into verified objectives. Old committed
keys still return their original canonical receipts, while new `quest.advance` requests accept
only a quest ID. No model/provider writes progress or rewards. Existing world clock commands
produce offscreen work evidence atomically; failed publication rolls back both work and progress.
Claim/cancel are terminal reserve settlements, and historical rows do not consume active quotas.
Ordinary healing cannot restore a dead giver: continuation after such a death remains governed
by the existing director/rewind checklist work rather than a reward bypass.

Trade offers use existing atomic branch projections; no migration, provider or new worker is
required. Deploy the matching Python code and built SPA together: new trade requests reference
maker-authorized offers instead of setting price/direction. Old committed keys retain their
canonical receipts. The shared clock advances offer expiry and refunds; clockless offers anchor
their lifetime when the clock first advances. Reservations remain with the maker's physical body,
not a remote exchange. Managers seed standing offers through typed configuration over existing
goods/funds. Do not backfill client-invented prices into offers or mint replacement inventory.

Ability-derived attacks/loadouts require no migration or new process. Newly bound characters
receive scores/proficiency/training as canonical starting definitions. Existing scoreless bodies
keep their explicit legacy combat profile; configure them deliberately with the typed manager
`tabletop.body.configure` command when their intended scores/training are known. This operation
does not infer card stats, create equipment, heal or refill resources. Bound-card score edits stay
rejected; the player sheet reads current body scores and bonuses through its existing live API.

Initiative needs the existing configured world clock and no new service/migration. World managers
use typed `tabletop.encounter.start`/`stop` commands; the manager role remains distinct from body
control. Participants can miss windows while the clock continues; pausing the clock pauses their
schedule and offscreen work together. Stop a stale prior-run encounter before beginning a new
one with those bodies. Stopping preserves body readiness and append-only evidence. Starting
character ability scores are body-owned after binding, so card patches cannot change them.

Temporary protection uses the existing clock and branch projection. If it pauses a conflict,
inspect the affected body's intervention record in the operator view, revise or cancel the rule
as needed, and resume using the current clock epoch. An in-flight worker from the old epoch
cannot advance time. The normal resume command replaces its due-work record.

Rest uses the existing world clock; there is no new process or migration. Start a configured clock
or advance its paused simulated time to progress rest and NPC sleep. New character bodies carry
canonical maximum mana. For legacy bodies, explicitly configure known HP/mana caps through the
world-manager typed `tabletop.resources.configure` command; never refill by editing an authored
card. Capacity changes preserve current resources and reject caps below the current amount.

Death saves reuse existing canonical projection storage; no new service, credential or migration
is needed. Deploy matching recovery, clock, perception, API and runner code with the rebuilt
console bundle for `/stabilize`. Both spell entry points now record trusted physical RNG provenance;
canonical embedders must retain the existing trusted run-seed reader. Saved defeat seeds survive
restart, retry and clock reconfiguration. Existing zero-HP bodies are not retroactively rerolled.
Private `tabletop.vitals` records are operator evidence, not character sensory facts. Do not
publish them through a custom renderer or model context. Old event-time grants remain unchanged.

Timed effects reuse the existing body projection store and require no migration or provider setup.
Deploy matching rules, clock handlers and character/world runners together. New timed conditions
require a clock; permanent conditions remain separate. Existing blessing records lacking absolute
expiry receive a deterministic expiry from their remaining turns at the beginning of the first
new clock advance, not on reads. Backups/replay keep original receipts and deltas. Do not run a
one-off database backfill or clear source maps to recover a character: use authorized timeline or
world commands. Routine policy1.4.0 and daily planning1.2.0 record the new blocked-work semantics.

Action timing reuses the existing projection store; no migration, new service or provider is
required. Deploy the command handlers and character/world runners together. Configured clocks
now pace actions in simulated time, independent of controller `interval_ms` (which remains a
poll/due bound). Set `seconds_per_tick` to the desired simulation speed; a paused clock requires
authorized advance/resume before reserved actions become ready. Do not remove readiness rows or
backfill authored card values to accelerate a character. Clockless legacy worlds stay untimed.
Existing recorded receipts/replay deltas remain valid after upgrade. Fresh trials inherit
physical readiness but require their own clock/run configuration before new timed actions.

Older clients must stop sending physical resource/status edits through the card PATCH route for
bound characters; such requests now fail400 before metadata/history writes. Do not backfill card
HP from bodies or bypass the guard for administrators. World actions own live resources. No
migration, role/capability change, service, configuration or provider setup is needed. The
Dashboard hides bound-card editors and shows the typed live projection.

Canonical character-state reads reuse schema012 and current card/entity/control stores. No
migration, index, service, model or configuration change is required. The endpoint hydrates a fresh
durable snapshot and checks current ownership/world/body authority; restart does not require card
resource backfill. Keep its private allowlisted response out of shared caches (including errors).
The Dashboard consumes this projection and the card update API enforces separate resource ownership.

The shared voluntary-action policy is recorded with `voluntary-body.1` and `action-time.1` in command versions.
No migration, worker, environment variable or frontend source update is required. Historical
committed receipts still precede validation; retry them normally after upgrade. New invalid
incapacitated actions leave no writes. A failed wake attempt does not change sleep state.

Explicit CHARACTER cognition requests reuse schema006 proposal receipts and current schema012;
no backfill, migration, credential or model configuration change is needed. Scope/actor/key are
shared with the existing character-proposals route, including durable restart retries. This route
does not activate a runner or grant control. Caller-authored evaluation remains privileged.

Attack handler 2.1.0 uses recorded per-action RNG proofs with schema 012 unchanged. New omitted
run seeds persist as zero; existing null seeds retain storage identity and resolve to zero for
mechanics. Previously committed receipts are returned unchanged, including receipts without RNG
proofs. No backfill, resource reset, new service or provider setup is required. Keep the private
canonical receipt/ledger separate from character-facing observations when exporting diagnostics.

Combat/cast/invoke request contracts are now 2.0.0: use target-only melee and registered spell ID
plus target. Merge and deploy the paired backend and console changes with their current compiled
bundle together; the preceding console's `/cast` adapter is incompatible. Committed historical keys
retain their original receipts; regenerate uncommitted advice containing retired dice/bonus or
power/cost fields. Initial spell knowledge comes from the validated card sheet; live body state
owns subsequent resources/knowledge. This change reuses schema 012 and existing workers/stores.

Character knowledge retrieval is read-only and reuses schema 012 plus existing actor-scoped mind
and binding stores. No service, credential or additional index is required. Keep the perception
projector running: context/retrieval/proposals return `character_context_pending` (409) while
physical evidence is pending. Repair the projector rather than bypassing that barrier. Broad
world/scene inspection does not grant private mind or learned-lore access. Card edits affect
starting knowledge only after an explicit binding successor; no history is silently rewritten.

## Runtime profiles

### Durable stack

Durable mode is the supported operational profile. Compose defines nine services:

- `postgres`: canonical and application records;
- `redis`: authenticated RQ queue transport;
- `qdrant`: semantic lore/retrieval storage;
- `migrate`: one-shot owner-credential migration job;
- `app`: unprivileged Flask API plus compiled React assets;
- `worker` runs reference indexing and Scenario Lab jobs. Deploy it with the matching
  API build. For a manual stack run `uv run python main.py worker` with the same
  `DATABASE_URL`, `REDIS_URL` and `TTDM_ARTIFACT_ROOT` as the API. A queued job
  can wait while the worker is offline. Check the worker and Redis if it stays queued.
  Reload Scenario Lab to check the recorded attempt. Inspection allows 30 seconds for
  missing deliveries and two minutes for a stale RQ start before checking the worker
  lock. A failed delivery or interrupted job can be retried in the console. A retry
  starts the cohort over and retains previous trial evidence.
- `projector`: frozen world-event perception and cognition projection;
- `runner`: bounded character executor, idle until explicit autonomy opt-in.
- `world-runner`: persistent time/offscreen activity driver, idle until explicit clock opt-in.

Start and verify:

```powershell
uv run python scripts/manage.py start
uv run python scripts/manage.py status
```

Stop while retaining named volumes:

```powershell
uv run python scripts/manage.py stop
```

Remove this Compose project's named volumes:

```powershell
uv run python scripts/manage.py stop --volumes
```

Start from an empty installation:

```powershell
uv run python scripts/manage.py start --reset
```

`--reset` and `stop --volumes` are destructive to TableTop DM data. Back up PostgreSQL and the
artifact volume first.

### Reference mode

```powershell
npm --prefix frontend run build
uv run tabletop-dm serve
```

Without `DATABASE_URL`, the API uses in-memory repositories for canonical state and identity.
This mode is for deterministic development and tests. It is not a substitute for durable
multi-process behavior or database authorization.

## Managed configuration

`scripts/manage.py` creates or upgrades `.env` without overwriting existing secrets. New
installations receive random values for:

- `POSTGRES_PASSWORD`;
- `APP_DATABASE_PASSWORD`;
- `REDIS_PASSWORD`;
- `TTDM_OPERATOR_TOKEN`.

`.env` is ignored and should remain readable only by the local account. `.env.example` contains
disposable loopback values for CI and isolated test stacks; do not deploy those values.

Important variables:

| Variable | Purpose |
| --- | --- |
| `DATABASE_ADMIN_URL` | owner connection used only by migrations |
| `DATABASE_URL` | least-privilege API/worker connection |
| `REDIS_URL` | authenticated RQ connection |
| `QDRANT_URL` | Qdrant HTTP endpoint |
| `TTDM_ARTIFACT_ROOT` | snapshot/report/population artifact root |
| `TTDM_LLM_MODE` | `mock` by default; provider selection for optional deliberation |
| `TTDM_RNG_SEED` | deterministic default seed |
| `TTDM_OPERATOR_TOKEN` | automation compatibility credential |
| `TTDM_TELEMETRY_ENABLED` | initial local telemetry switch; off by default |
| `CORS_ALLOWED_ORIGINS` | optional explicit browser-origin allowlist |
| `APP_BIND_ADDRESS` | published API address; defaults to `127.0.0.1` |

The Compose network uses service DNS names (`postgres`, `redis`, `qdrant`) internally. Host-side
URLs generated by the manager use `127.0.0.1` to match hardened IPv4 loopback publishing.

Set `POSTGRES_PASSWORD`, `APP_DATABASE_PASSWORD`, and `REDIS_PASSWORD` to raw passwords in the
Compose environment. The migration job encodes its owner connection URL at startup. The API and
workers encode their runtime PostgreSQL and Redis URLs at startup. Explicit connection URLs also
work for standalone processes and Compose service overrides.
For diagnostics launched with `docker compose exec app`, prefix the diagnostic command with
`python -m infra.compose_entrypoint runtime` to load the same connection URLs as the service.

## Optional decision model

Ollama and LM Studio can serve the OpenAI-compatible API on the same machine as Docker Desktop.
In Compose, use `http://host.docker.internal:11434/v1` for Ollama or
`http://host.docker.internal:1234/v1` for LM Studio. A Python process running directly on the
host uses `127.0.0.1` instead. Select the ID reported by the provider's `/v1/models` endpoint
and set the corresponding `TTDM_*_RUNTIME_KIND` to `LOCAL_LLM`. Configure `TTDM_OPERATOR_*`,
`TTDM_DELIBERATION_*`, and `TTDM_DIALOGUE_*` separately for AI DM planning, character decisions,
and generated speech. The [playtest guide](PLAYTEST_GUIDE.md#2-start-a-model-provider) shows how
to verify the path from a container and check that the campaign actually used the model.
For LM Studio, use `TTDM_*_JSON_MODE=0` for each enabled tier if the endpoint rejects
`response_format: json_object`. In that mode, TableTop DM accepts plain JSON or a single complete
Markdown JSON block and validates the contents against the same typed response contract.
To apply the same configuration to your regular Compose project, set the values in its private
`.env` and recreate the services with `uv run python scripts/manage.py start`.

Set `TTDM_DELIBERATION_MODE=openai-compatible` to enable model-assisted action selection. Set
`TTDM_DELIBERATION_BASE_URL` to the server's API base, usually ending in `/v1`, and select
`TTDM_DELIBERATION_MODEL`. Configure `TTDM_DELIBERATION_API_KEY` on the server if the endpoint
requires authentication. Use `LOCAL_LLM` or `HOSTED_LLM` for `TTDM_DELIBERATION_RUNTIME_KIND`.
The default mode is `off`. Dialogue has its own `TTDM_DIALOGUE_*` configuration.

The decision model receives at most 32 KiB of request JSON. The time budget defaults to ten
seconds across one initial attempt and at most one retry for transient failures. Set
`TTDM_DELIBERATION_TIMEOUT` up to 30 seconds and `TTDM_DELIBERATION_MAX_TOKENS` from 32 to 1,024.
The optional token-parameter, JSON mode and seed settings are listed in [the environment example](../.env.example).
If the endpoint is busy, unavailable, incompatible or slow, the runner uses its deterministic
utility choice. Inspect private decision traces for model selection, request counts and measured
token usage. The trace uses a stable selection explanation. Credentials stay in the server environment.

## First sign-in and account recovery

On an empty identity store, the application creates one administrator:

```text
username: admin
password: admin123
```

The account cannot enter the application until it replaces that password. After bootstrap:

1. create a second administrator before changing deployment ownership;
2. create individual DM and Player accounts rather than sharing credentials;
3. grant world roles only where needed;
4. use Admin Dashboard password reset to issue a temporary password;
5. disable an account when access must stop immediately.

Sessions last 12 hours. Five invalid attempts lock an account for 15 minutes. Password changes,
resets, disabling, and deletion revoke applicable sessions. The final administrator cannot remove
the last path to platform administration.

The operator token is not an account-recovery password. It is intended for controlled local
automation and test clients.

## Health and readiness

A stalled Qdrant readiness request reports the dependency as unavailable
in the readiness response. Check its service before restarting the table.
For local playtest cleanup, identify the retired Compose projects by
project label and check their container states, image names and mounts.
Remove only confirmed retired containers, unused test networks and old
application image tags. Keep the regular install, saved volumes, book
libraries and private replay folders.

`GET /healthz` checks only that the HTTP process can respond. `GET /readyz` verifies configured
dependencies and returns `503` if any required check fails.

The durable control plane retains its established bootstrap actor across metadata synchronization
and hydration. It never selects a different world's actor merely because authority rows reorder;
losing the bootstrap authority fails closed without widening grants.
Metadata synchronization initializes projections and seed entities in the same transaction
that creates their branch. Existing and archived branch state remains owned by the kernel.

Durable readiness includes:

- PostgreSQL runtime connection;
- migration history through the latest packaged migration, currently `039_agent_players.sql`;
- Redis authentication and ping;
- Qdrant HTTP readiness;
- active durable storage mode.

Useful diagnostics:

```powershell
uv run python scripts/manage.py status
docker compose --env-file .env -f infra/docker-compose.yml ps
docker compose --env-file .env -f infra/docker-compose.yml logs --tail 200 app worker migrate
uv run tabletop-dm doctor
```

Never paste `.env`, cookie values, password hashes, private DM notes, or entity secret state into
issues or logs.

## Migrations

Migration files live in `infra/sql/migrations/` and are applied in numeric order. The migration
runner records SHA-256 checksums and fails closed if an applied file changes.

Rules:

1. Never edit an applied migration.
2. Add the next numbered SQL file.
3. Make fresh install and upgrade produce the same schema.
4. Add an integration test for constraints, grants, triggers, and RLS.
5. Run migrations with the owner URL; never give owner credentials to the API or worker.
6. Keep `scripts/verify_wheel.py` aware of packaged migration expectations.

Run explicitly:

```powershell
uv run python infra/migrate.py --check
uv run python scripts/manage.py migrate
```

Compose runs `migrate` before the API, experiment worker, world-event projector, character runner,
world runner, and operator runner. Managed startup includes all six runtime services. Readiness
verifies the latest migration and configured dependencies.

## PostgreSQL authorization

The owner creates schemas, functions, policies, and the runtime role. The API and worker connect
as the non-owner `tabletop_runtime` login, which inherits the no-login `tabletop_app` role.
Public schema access is revoked.

Forced RLS protects canonical projections, entities, command/event ledgers, cognition records,
runtime assignments, relationship changes, and telemetry captures. Actor-aware transactions set
the transaction-local `app.actor_id`; missing, unknown, or malformed context yields no protected
rows.

RLS is defense in depth. Product routes still enforce account roles and ownership, and the
command bus still validates actor capability, entity control, run lineage, branch kind, and
typed parameters before a handler runs.

## Immutable and append-only records

Database triggers prevent rewriting evidence such as:

- command and event ledgers;
- identity audit entries;
- persona blueprint versions and compiled profiles;
- observations, memories, decision traces, and relationship-change history;
- verifier facts and normalized metrics.

Telemetry captures reject updates but allow authorized deletion for consent withdrawal and
retention expiry. Corrections elsewhere use successor records rather than rewriting history.

The durable command transaction owns:

1. branch row lock and current projection load;
2. validation and deterministic handler execution;
3. next projection/version/hash;
4. command receipt;
5. event envelope;
6. outbox record;
7. idempotent entity materialization when requested by the command.

Any error rolls the transaction back.

Migration `004_persona_purpose.sql` adds validated persona purpose to blueprints and compiled
profiles and a composite foreign key requiring each profile to match its blueprint purpose.
Existing rows default to `SIMULATED_PLAYTESTER`; their immutable content hashes, version IDs,
and old compiled profiles remain intact. New character versions include purpose in their identity.
Compiler `persona-compiler-0.3.0` produces purpose-specific profiles. Upgrade the schema before
starting this application version; readiness rejects the previous migration boundary. Existing
runtime grants and append-only triggers continue to apply to the added columns.

Compiled-profile retries compare every persisted content field at the exact persona/version/compiler
key. Identical retries succeed; differing identity, policy, goals, beliefs, relationships, routines,
capability modifiers, retrieval filters, or purpose fail without replacing the immutable profile.

## Storage and retention

Migration `005_character_history_and_bindings.sql` backfills each existing saved card as private
revision 1, then archives authored changes through a trigger in the card transaction. It adds
append-only binding metadata with composite card/run/entity/mind/profile foreign keys, forced RLS,
and serialized successor checks. Runtime can read permitted revisions but cannot insert or rewrite
them directly. The migration does not auto-create personas for old characters; retry their roster
assignment to create a missing initial binding. Existing bindings are never silently replaced.

Apply all migrations through 039 before starting this application version. Verify schema upgrades
with an isolated restore using the procedure below.
Unbound card deletion explicitly erases its private authored history. Bound revisions and bindings
are retained; retire the saved card instead of deleting evidence beneath a running identity.
Account/persona/body/mind/runtime identities remain separate. No model credentials are required.

Migration `006_character_proposal_receipts.sql` adds private append-only character-policy receipts
with composite binding/trace lineage, actor-scoped forced RLS, and SELECT/INSERT-only runtime
grants. Receipt and trace insertion share one transaction; failure leaves neither record.
It supports a clean install and upgrade from 005. Advice uses local policy, adds no provider,
worker, port, or automatic runtime assignment, and writes no canonical event or projection.
Back up receipts with cognition and the canonical database. Do not roll back by deleting receipts
or rewriting migration history; restore an isolated verified backup for schema rollback.

Migration `007_controller_handoff_runner.sql` adds private forced-RLS controller projections,
append-only handoffs, AGENT/epoch guards, scoped executor grants, and ledger authorship/epoch/step.
It supports clean installation and upgrade from 006. Existing runtime assignments do not become
autonomous automatically. Back up controllers and handoffs with runtime assignments, receipts,
and canonical history; existing snapshots/trials are not complete campaign checkpoints.

The runner uses the existing runtime database URL and artifact volume; no model credential or
new port is required. It acts through a dedicated AGENT, never a browser cookie. The projector
must deliver observations for successive decisions. Missing/stuck projection causes bounded
deferred attempts and an explicit controller pause. Default budget is 20 actions at one-second
intervals; maximum budget is 1,000. A restart preserves mode, epoch, step, and remaining budget.
Browser disconnection preserves the selected mode. Use Pause autonomy or Take control to stop
character execution. Use [campaign runtime status](#campaign-runtime-status) for worker pulses,
clock progress, and queue diagnostics.

The world-runner uses the runtime database role and artifact volume, with no new port, credential
or SQL migration. Managed startup includes it. Existing clocks stay absent/idle until an operator
configures an explicitly granted AGENT; see [world time](API_AND_WORKFLOWS.md#world-time-and-offscreen-activities).
Stop it by pausing the clock through a typed configure command. That also suspends unattended
characters; explicit human/operator commands remain possible. FREEZE is the default downtime
policy; choose CATCH_UP explicitly if missed ticks should be processed, bounded per commit.
Neither starts a full narrative campaign or attaches statistical population records automatically.
Back up clock/activity/weather projections with their canonical ledger, grants and artifact volume.
Existing projection snapshots contain them, but remain incomplete whole-campaign checkpoints.

| Data | Store and recovery notes |
| --- | --- |
| Accounts, roles, sessions, audit | PostgreSQL; back up with canonical state |
| Worlds, branches, projections, actors, entities, runs, ledgers | PostgreSQL; replay hashes verify restoration |
| Characters, hosted games, members, sessions, DM notes | PostgreSQL; private fields remain server-side |
| Persona versions and compiled profiles | PostgreSQL; source schema remains in package YAML |
| Cognition and runtime assignments | PostgreSQL with actor-scoped RLS |
| Population catalog/lifecycle | PostgreSQL; large pool bodies are Parquet artifacts |
| Scenario/job/trial/report catalogs | PostgreSQL plus immutable artifacts |
| Snapshots and calibration records | artifact volume, referenced by URI and hash |
| Queue delivery | Redis; immutable job state remains outside queue transport |
| Semantic retrieval | Qdrant; source lore should remain reproducible |
| React bundle | immutable image/package asset under `static/v2` |

Telemetry is disabled until opt-in. Captures record a consent version, redact sensitive keys,
and support export, selective delete, and retention purge. This repository does not transmit
telemetry to a third party.

## Backup and restore

Migration `010_tactical_choice_evidence.sql` extends the existing private evidence constraint and
source trigger for guard/fixed spells and the new choice version. It retains old evidence and
append-only/RLS/privilege rules. Apply it through the owner before upgrading API/runner processes.

Apply migration 015 before enabling the scoped narration routes on a durable stack. Narration
entries use the existing PostgreSQL runtime role and are append-only. Existing projector lag can
delay character and spectator lines until their masked observations reach storage.

Before resuming a paused character, inspect its controller `last_error`. Recovery pause codes
identify repeated backtracking, ineffective melee, or an exhausted reply chain. An explicit
handoff starts a new controller epoch under the existing action budget.

Generated dialogue is off by default. To activate it, choose the endpoint/model and compatibility
settings in [.env.example](../.env.example); see [the workflow](API_AND_WORKFLOWS.md#generated-dialogue-and-tactical-choices).
API and runner must share configuration. The provider key remains server-only; there is no implicit
reuse of OPENAI_API_KEY, no model discovery and no startup network probe. No real provider/model
was selected by the feature. Bounded HTTP failures produce a private FALLBACK receipt without raw
provider errors or credential-bearing URLs. In-process retries are disabled. Proposal locks can
be held up to the configured provider timeout (maximum 30 seconds).
The main decision also enforces a total deadline. Late transport responses are discarded; at most
two transport workers can remain in flight per process. They have no kernel/storage authority.
An already-sent provider request may still complete after fallback and incur its bounded token cost.

Migration `009_speech_combat_evidence.sql` adds a separate private forced-RLS append-only choice
evidence table with source, option and composite binding guards. It supports clean install and
upgrade from 008, preserving 008 rows and profile hashes. Back it up with canonical events, bindings
and proposal receipts. It adds no service, port or provider. New speech evidence stores classified
intent/volume and perceived options rather than utterance text. Apply with the migration owner;
the runtime retains SELECT/INSERT only. This change does not auto-enable any controller.

Migration `008_player_behavior_evidence.sql` adds private, forced-RLS, append-only human movement
evidence and independent command input origin. It supports clean install and upgrade from 007.
Existing commands stay UNSPECIFIED and are not training examples. Back up evidence with its source
events, bindings and proposal receipts; profile versions are content-addressed and frozen in those
receipts. There is no new service, port or provider. Keep migration-owner and runtime roles separate.

Before a schema or promotion change, use the [offline backup procedure](CAMPAIGN_BACKUP.md)
to quiesce the app and workers, stop the durable stores, and retain all four Compose volumes.
Restore into a fresh project with distinct loopback ports. Verify `/readyz`, role enforcement,
the replay and saved checkpoint hashes, and any Redis and Qdrant records the campaign depends on.

## Network exposure

Compose publishes API `8000`, PostgreSQL `5432`, Redis `6379`, and Qdrant `6333/6334` on
`127.0.0.1` by default. Do not change bind addresses to `0.0.0.0` without adding a reverse proxy,
TLS, firewall policy, Redis/PostgreSQL network controls, protected Qdrant, secure cookie handling,
and a reviewed origin policy. See [Network and deployment](NETWORK_AND_DEPLOYMENT.md).

## Production image

The Dockerfile uses a Node build stage and a Python runtime stage. The final image:

- runs as the unprivileged `tabletop` user;
- uses a read-only root filesystem in Compose;
- mounts only the artifact volume for writes;
- includes the current persona YAML, migrations, and frontend assets;
- exposes only the application port inside its network;
- uses `/healthz` for container health.

Build and inspect:

```powershell
docker compose --env-file .env -f infra/docker-compose.yml build app
uv build --wheel
uv run python scripts/verify_wheel.py dist/tabletop_dm-2.0.0-py3-none-any.whl
```

## Migration 011 and population routines

Run the normal owner migration lane before starting an image that expects schema 011. This additive
migration preserves existing pools, source members and transition history; it adds binding evidence,
a scoped event foreign key, one embodied identity per body, and source/legacy-transition freeze
guards. Runtime table grants remain unchanged. The wheel verifier and readiness check now require
`011_population_body_binding.sql`. Upgrade and rerun tests use disposable databases.

After a source binds, its old row becomes an immutable import record. Read or change the live member
through the canonical population API/commands; direct legacy state writes intentionally fail.
The canonical body's resources win, so explicitly provision any initial food or equipment. Existing
character cards, pinned personas and minds retain their separate bindings. A source row already
manually linked to an entity cannot silently be rebound.

Routines are opt-in, bounded to 32 bodies per branch, and use the existing world-runner. No extra
service, provider or credential is required. Pause the clock for maintenance; resume with its normal
epoch fence and selected FREEZE/CATCH_UP policy. Routine reconfiguration replaces its managed phase;
disabling cancels managed work before manual activities can take ownership. Monitor the private
population and clock inspections for waiting food, movement, weather or incapacitation. This change
does not apply migrations to a running user database or deploy/restart the live stack automatically.

## Local NPC life plans

Activity due times and resource accounting use the existing clock projection and command ledger.
Keep the application and world runner on the same build when upgrading. Migration 014 remains
the current storage baseline. Existing activity rows gain timing and accounting as they advance.
Use the branch clock endpoint for current progress and the restricted clock event for a phase
that was replaced within one step. Health checks validate service readiness, while a real clock
advance verifies activity behavior.

Optional [daily planning](API_AND_WORKFLOWS.md#daily-goal-planning) shares schema 011 and the same
world-runner. Inspect the private routine's `planner.reason`, `spent`, `day` and `blocked` metadata
when a person changes goals. Needs, rain, injury, exhausted daily quotas and blocked routes can
defer an intention. Supply real food, restore a reachable path or allow the quiet interval to pass;
the policy retries without replacing the routine. Goals reset at simulated midnight, not wall time.
Reconfiguration intentionally replaces the intention menu and counters. Pause the clock before
operator maintenance. No credentials, provider settings, live schema or containers are changed
by adding this opt-in policy.

[Belief/persona motivation](API_AND_WORKFLOWS.md#belief-and-persona-driven-npc-goals) additionally
requires an explicitly associated NPC card, pinned CHARACTER profile and world-scoped mind access
for the configured clock executor. Existing non-user agents need an explicit `mind.read.all`
grant; this does not grant access to private authored cards. The perception projector must catch
up before the next motivated command. Missing evidence projection, profile or authority rejects
the whole command without advancing the clock. Repair the grant/pin or run the projector before
retrying; do not bypass the evidence barrier. Inspect private `motivation` policy/input hash,
source IDs and `planner.reason` (including `BELIEF_AVOIDANCE`/`BELIEVED_DANGER`) to diagnose changes.
Only physical activity is public. Motivation uses schema 011; the current application also requires
snapshot migration 012. The existing worker/credential setup remains current.

## Snapshot metadata and migration 012

Migration 013 must also be applied through the normal owner migration lane before running the
roster recovery/removal changes. It retains the runtime role and forced RLS, but removes stale
runtime-owner delegation after a body's human seat is revoked. The typed removal command pauses
the runtime, advances its epoch and records an explicit `seat_removed` fence; the reference and
RLS authority checks honor that fence while preserving DM control of unowned NPCs. No new worker
or credentials are required. Failed character preparation may retain an uncontrolled body/card/persona binding;
retry the same assignment to finish it. Do not delete its canonical ledger or character history.

Run the normal owner migration lane before starting this application version. Migration 012
replaces projection-only snapshot uniqueness with uniqueness that also includes the artifact ID.
It preserves existing rows, references, append-only protections, runtime grants and RLS. No live
deployment or data reset is needed for isolated test runs; normal deployment still applies the migration.

Contract 2.1 artifacts contain frozen controller and secret entity metadata. Keep the artifact
volume private and back it up with PostgreSQL. SQL rollback can leave an unreferenced content-addressed
file; it does not publish a manifest or partial trial. Legacy 2.0 snapshots remain readable, but
new restoration requires a 2.1 capture rather than copying current metadata into old history.
Whole-campaign checkpoints and abandoned-timeline mind/index restoration remain incomplete.

Travel, daily sleep and social obligations reuse the existing `world-runner` and schema 011;
there is no new service, migration, credential or provider dependency. They are opt-in through
[life plans](API_AND_WORKFLOWS.md#travel-sleep-and-social-obligations). Routine configuration is
a versioned replacement; disabling clears sleeping state and cancels managed activity.

Inspect private routine/activity/obligation state for `PATH_BLOCKED`, `MOVED`, `NO_FOOD`, `DANGER`
or unavailable partners. The planner never teleports a late participant or fabricates food.
Movement uses bounded local routes; large or cross-zone journeys require later navigation work.
Recurring commitments reuse one record, preserve completion/miss counters across restart, and
require cancellation with their current occurrence. Sleep follows simulated time and the clock's
existing FREEZE/CATCH_UP policy. Human wake actions are ordinary authorized body actions; sleeping
policies retain controller budgets. No live upgrade or deployment is performed by adding this code.
