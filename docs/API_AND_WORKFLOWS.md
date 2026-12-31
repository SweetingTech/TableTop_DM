# API and user workflows

## Opt-in continuous A2A actions

When a clock is configured with `continuous=true`, `adaptive=false`, individual
one-second ticks and FREEZE, eligible controllers can receive the additional
`Perform an activity` action. Submit it on a fresh turn through the existing
A2A act operation with an `activity` object, for example
`{"kind":"read","op":"start","seconds":90}`. Use the same kind and optional hand
for pause, resume, cancel or finish. Omitting seconds starts open-ended work.
The self view and visibly inspected subjects can expose `activities` with
elapsed seconds, cycles, occupied hands and pause state. Existing speech and
movement requests remain separate. An activity never grants an item or credit for
a completed quest. See [continuous games](CONTINUOUS_SIMULATION.md).

## General ability and skill checks

Use the standard `POST /api/v2/commands` envelope with world, branch, run
and idempotency key. Give the acting body in `embodied_entity_id`. A human
or authorized controller can use these commands.

1. Call `tabletop.check.attempt` with a plain-language `goal` and `method`
   of up to 300 characters each. Set `target_id` only for an adjacent,
   mutually visible participant. Keep the returned `attempt_id` and
   `participant_id`. An actor may have one pending attempt per run.
2. To assist, a different nearby character can submit `tabletop.check.help`
   with both IDs and their own `method`. The target cannot help. Only one
   helper can be attached. The helper can withdraw help or the initiator
   can cancel the attempt using `tabletop.check.withdraw` with both IDs.
3. The DM can inspect `pending_checks` through `world.inspect`. Resolve
   using `tabletop.check.resolve` with the same IDs and no acting body.
   This requires world-wide read and entity control in the same world.
   The granted campaign operator also has this tool. Set `ask_dm` to
   `true` for [automatic adjudication](#live-ai-rulings).
4. Read the result through the DM receipt or the acting character's
   `GET /api/v2/worlds/{world_id}/branches/{branch_id}/entities/{entity_id}/scene?run_id={run_id}`.
   Only a controller receives `last_check`. It omits other rolls, difficulty,
   private text and RNG provenance. A ruling never substitutes for an action
   such as moving an item or accepting an invitation.

## Live AI rulings

1. Choose the AI DM model in **Admin Dashboard → AI providers**. An administrator
   can grant access under **Campaign Console → AI DM permissions**. Enable the
   AI DM for this world and save. Timeline permissions are unnecessary.
2. Start a live session with an assigned character and the operator runner.
   Open **Game Console** as the character's controller. In **Try a different
   approach**, type or use your device's dictation to describe your **Goal**
   and **Method**. Select an adjacent visible character only when relevant.
   Press **Ask for a ruling**. Normal speech stays in the conversation.
3. Read your result in the same panel. A clarification closes that attempt.
   Edit the retained fields to answer it and submit a fresh attempt. A suggestion
   points to a normal action, which you can choose or ignore. An unsupported
   request, refusal or failed roll grants nothing. A separate consequence
   still requires a legal action by an authorized participant.
4. A pending request can be withdrawn. The table DM can resolve it directly.
   An unavailable provider, revoked grant, paused world or moved participant
   may leave it pending. Withdraw stale requests before trying again.

The AI DM asks about an unclear goal, method, required target or meaningful risk
before it applies a matching rule. For example, if two seals are on the table
and the player has yet to choose one, the DM should ask which one to examine.
When the player specifies the seal and how they inspect it, a matching book rule
can supply the ability and difficulty. The kernel rolls against the current sheet.
See the [local model test](verification/clarification-priority.md).

The console sends `ask_dm: true`. The command API defaults to manual rulings.
An operator grant enables the worker to pick up outstanding opted-in attempts
on that world's active canonical timeline. A private request sends its goal,
method, selected sheet and scene details and relevant private reference excerpts
to the configured provider. Select a local operator model to keep inference on
your machine. World managers can see the latest grounding pages under
`world.inspect` → `check_sources`. Those are the sources supplied, not proof
that every passage influenced the result. Each section contributes up to two hits.

The worker handles one attempt per enabled world per pass. It makes at most
three model calls for an attempt in the current worker process, including
answers discarded after a scene change. A restart clears that backoff. Use one operator
runner per installation. A retry may incur an additional provider charge.
Ruling calls are distinct from queued campaign instruction planning. The
planning reservation limit does not cover them.

For example, the player can submit these attempt parameters.

```json
{"goal":"Find a concealed seam","method":"Compare the grain across the panels","ask_dm":true}
```

The DM can supply these resolution parameters using the IDs from the receipt.

```json
{
  "attempt_id":"<attempt UUID>",
  "participant_id":"<acting body UUID>",
  "mode":"CHECK",
  "test":{"ability":"wisdom","skill":"observation"},
  "difficulty":14,
  "complication_margin":2,
  "complication":"The inspection takes extra time."
}
```

Under the initial homebrew rules, use one of the six lower-case ability
names. A check total includes the d20, the ability modifier rounded down
from (score − 10) / 2 and the body's proficiency bonus if the named skill
is trained. A body without scores defaults to 10. Configure a list of up to
64 case-insensitive skill names in `tabletop.body.configure.trained_skills`
alongside the existing body fields. Omitting the list preserves training.

Meet or exceed a difficulty of 1–40. For a contest replace `difficulty` with
an `opposition` object such as `{"ability":"wisdom","skill":"insight"}`.
The declared target wins a tie. A predeclared complication margin of 1–5
allows a narrow miss to count as success with a cost, recorded as
`COMPLICATION`. Omit both cost and margin for ordinary failure. Resolve
any actual consequences separately. For a clear decision send just the two
IDs and `mode` set to `AUTOMATIC`, `REFUSED` or `IMPOSSIBLE`.

## Last Lantern

On new tables the district enables `live_voices` in campaign setup.
Other locations can opt in with the same boolean alongside their
`ambient_noise` value from 0 to 1. An agent's observation may include
`ambient_noise` and `overlapping_voices` as local hints. These contain no
speaker names or words. They do not change the action token when a voice
fades. Only event-time perception grants establish what each player heard.

The admin response keeps `environment.local` for Ollama and adds the
optional `environment.studio` model ID for LM Studio. The server accepts
`env:lmstudio` as a primary only when configured. It takes priority over
Ollama for automatic local fallback. An explicitly selected `env:ollama`
seat stays on Ollama. A local route cannot be used as a hosted secondary.

The existing escort control pins the host-selected scheduler when it
starts a new outing. The activity option has no public request parameter.
Open **Last Lantern**, prepare the six players and choose **Play the princess
escort**. Use **Expand map** to watch. The transcript shows committed
speech and direct hearing. A participant can deliberately withhold a reply.
The transcript does not expose unfinished private conversations.

New activity escorts set `speech_turns` on the host. The Last Lantern
response includes this optional boolean for display. It is not a control
parameter. In **Live → Chat map**, new committed lines appear word by
word with their recorded direct listeners. The session feed has the full
line immediately. Replay, initial load and reduced motion show full text.
An older session without this flag keeps its previous behavior.

The host also sets `fair_speech` for new activity escorts. This optional
response flag is read-only. During someone else's turn, a model choosing
to move may opt to listen after a successful step. It must make a fresh
decision to speak. Listening neither claims a turn nor sends words.

In fair activity escorts the hosted player model can choose `hold` to
keep a subject private while standing still or taking a step. It can
later resume in fresh words, defer again or withdraw. When a heard line
is still on the floor the model may choose `interrupt` and identify that
line in its reply options. Overlap affects new speech under the room's
usual hearing rules. The first line stays complete in the feed. These
options belong to the host's model prompt. No public API field is required.

With `unfinished` the model offers only this breath's words. If another
voice reaches the speaker during the phrase, a private choice can
continue, defer or withdraw the thought. A subsequent `resume` keeps
its original purpose. The optional `return_to_story` flag can link a
new reaction to a paused public story. `sing` uses the same speech
command and audibility rules without reserving the room.
At a new opening, a paused speaker can also select `RESUME` with fresh
words or `LET GO` silently. These are host-only decisions. Resuming
retains the original listener and cannot schedule a physical follow-up.

In the host's Last Lantern feed and replay, a spoken entry can include
`heardBy`, an ordered list of named direct listeners excluding the speaker.
An empty list means no confirmed names. An omitted field means the recording
lacks this information. **Show on map** opens the matching replay position
and enables **Chat map**. Event numbers and replay positions can differ.
This display grants no additional access to player agents.

The hosting administrator can read the current map, roster, latest 250 feed
entries, total entry count, rolling notes and prior table IDs. All transcript
routes require the same browser session and opt-in as the host controls.

- `GET /api/v2/admin/lantern?replay=TABLE&cursor=N` reads the opening roster,
  sites, total count and a page of up to 48 frames around N. Zero selects the
  opening. Frame numbers start at one. Each frame also carries its original
  command sequence, time, speaker or actor, label and roster.
- `POST /api/v2/admin/lantern/search` accepts `table`, `query` (up to 160
  characters) and optional `before` (exclusive frame number). An empty query
  lists entries. Search uses all word prefixes, newest first, with up to 48
  matches and a `more` flag. Searches are reads. Terms stay out of URLs.

`GET /api/v2/admin/lantern` returns availability and the signed-in host's current
table. POST accepts `action` and the current `table` ID, empty on first use. For `new`,
send `models` with DM plus all [six player names](LAST_LANTERN.md) mapped to saved
profile IDs, `rules`, player-only `peer`, `env:ollama` when configured, or
`openrouter:vendor/model` when the server has a key. The optional model suffix
such as `:free` is part of the ID. The host validates all seven selections.
The `environment` object includes the `router` availability flag, local model name
and default `dm` and `player` references. Per-seat `audit` entries identify the last
usable model response, runtime and hosted/local counts. Optional `free` enables exploration.
`prepare` retries preparation. `claim` requires a pending external `seat` and returns
its token once. `start` starts or resumes, `pause` pauses the game, `rally` resumes
from stopped exploration into the outing, and `retire` releases a stopped director
without completing the game. Administrator browser sessions only. The ordinary
status response and feed never contain grants.

Send `action=escort` with the current `table` from **Ready** before starting a
session. The DM needs a model. Each player needs a model or a connected peer.
Collect outstanding peer keys first. The host rejects any `rules` seat for
this action. It enters `Escort`. A manual `pause` keeps that phase and
`start` resumes it. On an ending or after 1,800 active seconds the host
pauses in `Explore`. Inspect the reported status and the last committed
traveller state to distinguish safe arrival, another outcome and timeout.
A paused table can still have an open session.

An invited peer can see the public itinerary, their own deeds and locally
visible information in `scene.escort`. Submit the exact offered `Escort · …`
label using the usual turn. Only the authorized traveller controller can
submit `tabletop.convoy.guide`. When the traveller is visible during
the final leg, `scene.escort.mustering` reports whether the traveller is
still at the checkpoint. A scout's earlier discovery remains in their
deeds. The active warning appears only while they can see the traveller
and passage is still contested or the company is approaching.

An A2A `act` can set `refresh_on_change=true`. When the turn has changed
before any proposal was prepared, the server can return `accepted=false`
and a `refreshed` observation for the same authenticated seat. The option
does not change the idempotency key. Decide again against this view. Never
infer that a transport failure or missing response permits a new action.

Send `action=shipment` with the current `table` and `session` from stopped Explore
to close the current sitting and open a new one for The Missing Shipment.
`shipment_started` prevents relaunch. Phase `Shipment` accepts pause and resume.
The host reserves a reward and the A2A scene presents a personal `shipment`
notice with actions for that actor. Deliveries and payment appear in the feed
only after the kernel accepts them.
The optional `shipment.witnessed_work` contains up to eight nearby physical
actions that the player clearly saw. Each pairs the visible worker's name
with the accepted summary. A later meeting cannot reveal who performed
an earlier action. Older observations without a name stay anonymous.
The hosted player can pass on a conversation opportunity without consuming
a controller step. This choice stays local to the host. A2A clients still use
`observe` and `act` with a matching turn and one of the offered actions.
After an intervening receipt the host may submit speech against a fresh turn
only if the conversation and perceived audience are unchanged.

New A2A player reservations default to a one-second controller interval.
Last Lantern requests a 250 ms interval for new model seats so an already
chosen remark can use the speech window after a step. Existing assignments
retain their interval. Background AI player workers keep their five-second
interval. The optional `follow_up` field belongs to the host's
internal model reply. It requires no change to a visiting agent's protocol.
Each later operation still requires a separate authorized `act` on a current turn.

Send `action=hour` with the current `table` and `session` while the director is
stopped in Explore. During play `pause_at` gives the expected UTC pause time.
An early pause cancels this timer. A subsequent `start` is untimed. The per-role
`audit` includes a `fallback` flag and model switch count for new decisions.

For `action=new`, send `models` for all seven roles and an optional `secondary`
map from role to a different hosted model reference. An empty map disables
secondary models. Omitting the field keeps the legacy mixed-table choices.
For `action=routes`, send both maps with the current table ID and session ID
(just the table ID before the first session). The host must be stopped and
the table ready or paused. Changes leave rules and independent seats in place
and never start play. The admin response includes per-role `model_health`
keyed by reference. Each row counts attempted selections, failures by category
and the earliest retry time in Unix seconds. A successful model decision can
still be rejected by the kernel when its observation is stale.

An A2A observation can include **Accept quest** and **Claim quest** actions.
Submit the exact action label and observed turn. The server binds the reference
to the visible offer or personal task and rejects a stale menu.

After closure, send `action=continue` with the current `table` and hosted
`session` IDs. The host opens the next session in free exploration. A stale
session ID is rejected. To load an entry marked `saved` in `archives`, send
`action=restore` with the current `table` and the saved table ID as `target`.
Pause active play first. A successful load leaves the director stopped.

`POST /api/v2/dm/games/{game_id}/sessions/{session_id}/continue` requires
management access to that game. It appends one live session to a waiting game
after the most recent played session has finished. A retry returns the existing
live successor. It cannot reopen an older ending or replace another live session.
If the system clock gives successive sessions identical start times,
the host follows their recorded continuation IDs. An unrelated tied
session still prevents automatic continuation.
The predecessor's dates and notes remain unchanged.

## AI providers

A signed-in administrator with a completed password change can use
`GET /api/v2/admin/ai-providers` to list profiles, available presets and editor availability.
The operator token cannot access this API. POST to the collection to add a profile.
PUT or DELETE `/api/v2/admin/ai-providers/{id}` to replace or remove one.
Supply `name`, `model`, `kind` (OLLAMA, LM_STUDIO, OPENROUTER or CUSTOM),
`base_url`, optional `api_key` and a `roles` list drawn from `operator`, `creation`,
`dialogue` and `deliberation`. A role moves to the last profile that claims it.
Hosted profiles need a key. Responses expose only `has_key` for credentials and
disable caching. Saving sends no probe. POST to `/{id}/test` under the collection
to send a synthetic request. An unsuccessful probe returns a generic 502.

## Hosted AI players

An observation can include opaque `character_ref`, `control_ref`,
`speech_references` and `hearing_window` values. Use these within the
observing seat to match a known speaker or question. Keep them out of
model dialogue and public feeds. After control changes, discard pending
actions and observe again. Remembered trips can inform the new choice.

When the body is busy, a fresh menu may still include speech. Submit
only offered actions with the current turn. A speaker can mark a social
remark with `aside: true`. This grants no extra range or private channel.
Hearing is decided at the committed event. The party leader can offer a
visible waypoint and members may accept or withdraw individually.

Signed-in game managers use `GET /api/v2/dm/games/{game_id}/ai-players` for the
available providers and the roster's starting sheets. POST to the same route with
`request_id` (a stable UUID), `display_name` and `provider` (`A2A`, `LOCAL` or `HOSTED`).
The reserving host may also set `cadence` to `standard` (default) or
`responsive` (A2A only). The setting is part of the reservation's retry
identity. A peer cannot change it on character creation, observation or
action submission. The game still checks physical recovery, initiative
and the controller deadline before accepting an action.
The operator compatibility header cannot provision these players. A new A2A
reservation returns its bearer once. A configured author must match the requested
local or hosted mode. The game validates its choices and starts a native controller.
Retry a pending author request
with the original settings and UUID. Reusing the ID with different settings fails.
The game must be LIVE for autonomous play.

New peers use [roll and create](HERMES_A2A.md#start-with-a-blank-seat) before observe
and act. Invalid creation fields can be corrected with the same dice. Agent ownership,
seeds, keys, model settings and turn authority are all server-controlled. The existing
member DELETE operation revokes the seat. Repeating the request cannot revive it.

For continuous play, the enrolling host can send
`POST /api/v2/dm/games/{game_id}/ai-players/{user_id}/continue` with
`{"expected_epoch":1}` using the current controller epoch. The endpoint requires
an authenticated browser session, an enabled A2A service, a live game, a ready
enrolled A2A player, an active canonical run and an unpaused clock. The controller
must be paused by `step_limit` with its full action allowance spent and the previous
interval elapsed. Read the controller's `epoch`, `step`, `max_steps`, `last_error`
and `next_due` before requesting continuation. The response is the new epoch,
for example `{"epoch":2}`. Retry a lost response with the original expected epoch.
The peer keeps its existing connection and must observe a fresh turn. Manual
pauses and human delegations cannot renew here.

## Ending a hosted session

A game manager can send `POST /api/v2/dm/games/{game_id}/sessions/{session_id}/finish`
with an empty JSON object or optional `public_notes` and `dm_notes` (up to 16,000
characters each). Omitted fields keep their saved values. The game and the selected
session must be live, with no second session live. The response includes the saved
end timestamp. Identical retries return the completed row, even if another game
session has started. Different notes on a retry are rejected.

This manager action saves the session as `COMPLETED` and the game as `LOBBY` in one
transaction. The session's ordinary edit form remains available for corrections.
Only an outing host performs automatic arrival verification before sending this
request. A manual DM can end a session early. External agents stop receiving turns
for the closed table. World-clock simulation remains independent.

The manager view of `GET /api/v2/games/{game_id}/sessions` includes private notes.
The player view redacts them. **Download DM sheet** uses the already authorized
session row and creates a plain text file in the browser.

## Optional A2A player

With [A2A enabled](HERMES_A2A.md), a signed-in owner sends a POST to
`/api/v2/worlds/{world}/branches/{branch}/entities/{body}/control/a2a` with
`game_id`, `run_id`, `expected_epoch` and `max_steps` (1–1000, default 20).
The 201 response carries the one-time bearer display, origin and new epoch. The regular
control read reports `driver: A2A` on a delegation and never returns the key or its digest.
Agent Card discovery is public. Only the delegated bearer authenticates `POST /a2a`.
Send one A2A 1.0 JSON-RPC `SendMessage` with a plain text JSON operation, up to 16 KiB
for the envelope. Use `{"op":"observe"}` to obtain the turn, scene and menu. Return
`{"op":"act","turn":"…","action":"…"}` with optional `text` required only for speech.
Transport context IDs carry no authority. Retry pending projections after a delay.
Observe again on a stale choice. Take control through the usual handoff endpoint.

When the observer has heard speech, the menu can also carry an opaque
`speech_revision` beside `turn`. It identifies the latest masked speech
occurrence for that observer. Identical words can have different revisions.
The revision is absent when the window has no speech. Compare it only
within one observer's session. Clients can ignore it. Keep sending just the
observed turn and the chosen operation. Do not echo the revision in an
action or treat it as evidence of anyone else's access.

If the menu offers `Try a new approach`, the agent can supply its own goal
and method. The agent sends its latest observed turn. Do not combine an
approach with speech or travel in the same operation.

```json
{"op":"act","turn":"<observed turn>","action":"Try a new approach","approach":{"goal":"Find a draft","method":"Watch the candle flame"}}
```

Observe again for `scene.recent_attempt`. Peers keep their own models.
When using the internal character runner, a configured deliberation model
may independently choose a new approach on an eligible turn. This does
not enable freeform choices in a scenario's separate, restricted action menu.

An A2A observation includes `speech_actions`, a subset of `actions`. With another visible,
conscious character in the same zone, a ready peer may initiate a conversation or follow up
after speaking. `scene.heard_speech` lists up to 16 recent in-character lines in event order.
Each contains `speaker` and `text`. Speaker names come from visible, identified bodies and
fall back to `Unknown`. Delivery depends on hearing at the time of the utterance.

When the observer identifies a same-zone, same-level landmark, the optional
`scene.destinations` list supplies `key`, `name`, `x`, `y`, `here`, `continuing` and
`steps`. Steps are a subset of the current movement actions. Submit the optional
`destination` key with a speech action to announce a trip or with one of these steps.
It is scoped to the observed turn. Omitting the key on an accepted action clears the
intent. Refresh after a rejection or an interruption. No coordinates or remote
character identifiers are accepted as travel commands.

For durable command receipts, private inspection authorization is read from the current protected
world grant after execution, using the same `sim.has_world_capability` primitive as RLS. A cached
in-process DM grant cannot survive another API process's revocation. New responses and cached
retries are both redacted after revocation; privileged inspection remains available when the
current exact-world grant allows it. Reference mode uses its existing world-scoped authority.

`POST /api/v2/commands` redacts private quest, offer, and party projection deltas unless
the submitting actor has `world.read.all` in the command's exact world. Quest source commands,
unperceived target IDs and offer provenance cannot leak through accept/trade/reward receipts or
cached retries. The committed receipt, event, hash and replay records are unchanged internally;
ordinary public results and scene synchronization still describe the action. Client parameters
cannot request privileged presentation or grant capabilities.

## Campaign world setup

The Campaign Console at `/v2/dm/campaign` is linked from the Dungeon Master workspace. Its world
selector lists worlds the account manages. Setup uses the typed commands below. Clock & activity
uses the exact active run for clock changes and reports resident activity from that branch. The
Story tab requests the `SPECTATOR` narration audience for a selected observer. The AI DM tab
submits private natural-language instructions with optional typed completion conditions and
shows status, receipts, clarifications, retry and cancellation. An administrator can configure
the world grant and its separate timeline permission in the same tab.

`GET /api/v2/worlds/{world}/branches/{branch}/operator/audit` lists up to 25 recent protection
interventions and 25 events with recorded decision traces. `GET .../operator/audit/events/{event}`
returns the action, rationale, tier and fallback reason for the exact scoped event. Both require
management and mind-inspection capabilities in the event's world and send `Cache-Control:
no-store`. They expose neither the event payload nor the rest of the embodied mind.

Timeline uses available typed checkpoint and revision tools. A captured checkpoint records its
simulation time, and the preview shows the proposed HP and position changes before activation.
The active and archived timelines are labeled separately. After activation, Resume restored
world sends the retained revision ID to its source branch with the active continuation epoch.
The protection editor uses the rule's optimistic revision, expiration and optional earlier
story milestone. The installed starting world and story are one-time definitions on a branch.
Live edits are supported for faction names and goals and deity intervention rules.

The Game Console's owned Character control reads the scoped `behavior-profile`, shows a history
sample count and confidence for movement, and falls back to card and backstory when no comparable
movement evidence exists. After the server confirms takeover, it requests the same character's
recap. The Player Dashboard exposes the corresponding owner's authored backstory and history.

Submit `tabletop.campaign.setup` to `POST /api/v2/commands` with the canonical world, branch,
run and a stable idempotency key. Use a world manager account and omit `embodied_entity_id`.
Set `parameters.definition` to a version 1 definition with `campaign_id` (UUID) and `title`.
The optional collections describe the starting world.

| Collection | Entry fields |
| --- | --- |
| `locations` | `zone_id` (UUID), `name`, optional ambient light, noise and `resources` item counts |
| `residents` | `entity_id` (new UUID), `name`, `x`, `y`, optional `z`, `zone_id`, body capacities, gold and inventory |
| `placements` | `entity_id` (existing body), `x`, `y`, optional `z` and `zone_id` |
| `factions` | `faction_id`, `name`, optional body `members`, `leader_id`, `territory`, `goals`, gold and resources |
| `deities` | `deity_id`, `name`, one or more `domains`, optional `motives` and body `followers` |
| `relationships` | `subject_id`, `target_id` (body UUIDs), and an authored `kind` |
| `conflicts` | `conflict_id`, `title`, two or more distinct faction IDs in `factions`, and optional `location_id` |

The zone defaults to `world`. Validate the schema against `GET /api/v2/commands/contracts`.
Setup rejects unknown references, conflicting IDs, blocked placements and attempts to install a
second definition on the same timeline. A retry with the original key returns the original
receipt. Existing bodies keep their ownership and resources. Faction, deity, relationship and
conflict definitions are private starting facts. Characters gain knowledge through their ordinary
perception and memory flows.

### Admit late arrivals

When players join after setup, the DM can guide them to a campaign entrance. Let each
player choose their path. After their moves commit, send `tabletop.campaign.arrive` to
`POST /api/v2/commands` using the live canonical scope, a new idempotency key and no
`embodied_entity_id`. The following example shows the `parameters` object. Substitute
the installed campaign ID, the existing player's entity ID and the destination location ID.

```json
{
  "campaign_id": "00000000-0000-4000-8000-000000000001",
  "arrivals": [{
    "entity_id": "00000000-0000-4000-8000-000000000002",
    "expected_origin": {"x": 1, "y": 0, "z": 0},
    "zone_id": "00000000-0000-4000-8000-000000000003",
    "x": 1, "y": -1, "z": 0
  }]
}
```

Each of the 1–32 entries must identify a distinct, capable player character still in
`world` at the specified coordinates and absent from the original placements. Each destination
must be free, unblocked and in a location declared by this campaign. Omitted elevations
default to zero. Any invalid entry rejects the whole batch. Retry a timeout with the same
payload and key. After acceptance, refresh the scene or ask each A2A peer to observe again.

### Faction plans

`tabletop.faction.configure` takes `faction_id`, `expected_revision`, `name`, `members`,
`territory`, `goals`, and an optional `leader_id`. A manager supplies revision zero to
create a faction and may include `starting_gold` and `starting_resources` on creation.
Factions from the initial definition start at revision one. Configuration and completed work
advance the live revision. Updating an existing faction preserves its treasury and resources.

Submit `tabletop.faction.schedule` as the faction leader's controller, with the leader as
`embodied_entity_id`. Parameters are `faction_id`, `kind` (`SCOUT` or `GATHER`),
`location_id`, `item`, and `due_seconds`, within thirty simulated days. The work runs at the
scheduled time on the configured world clock. It requires the leader to remain capable, free
to act, and present in the faction's territory. Scouting costs one gold and records the local
quantity of the requested item. Gathering costs two gold and transfers one unit if the faction
has applicable scouting intelligence and the stock is still available. Unavailable plans
resolve without a debit. Managers can inspect the outcome and resulting resources via branch
replay.

### Divine interventions

World managers configure a deity from the campaign definition with `tabletop.divine.configure`.
Supply `deity_id`, `expected_revision` (zero for first configuration), and one to sixteen
`rules`. The first configuration can set `starting_power`. Each rule has a `rule_id`,
an authored `domain`, optional authored `motive`, `condition` (`PETITION` or `WOUNDED`),
`blessing`, positive `cost`,
`delay_seconds`, `duration_turns`, and `cooldown_seconds`.

A controlled follower submits `tabletop.divine.petition` with its body as `embodied_entity_id`
and the `deity_id` and `rule_id` parameters. For a wounded petition, the deity learns whether
that follower was at or below half health when it submitted the request. At the scheduled time
the deity can spend power, enter cooldown, and bless the follower. The effect expires on the
world clock. Rule changes invalidate outstanding petitions for the older revision.

### Story set pieces

A world manager installs `tabletop.campaign.configure_story` using a version 1
`parameters.definition` with `set_pieces`. Each entry specifies `scene_id`, `title`,
`strength`, a `location_id`, `opens_seconds` and `deadline_seconds`. Prerequisites
can name an earlier scene and its selected `choice_id`. A `faction_trigger` can
require a defined faction to hold a minimum quantity of a named item.

- `OPPORTUNITY` makes a clue available in a time window. Define an `INFORMANT` and a
  `CLUE` effect with text and choices. `INVITED` participants are optional.
- `FIXED_SCENE` also lists at least one `REQUIRED` body. The scene opens when required
  participants are present and capable. Participant entries can require party membership.
- `REQUIRED_EVENT` uses a `RAID` effect with `attacker`, `defender`, `item` and
  `units`. An available attacking member in the defender's territory can take stock.
  The raid itself leaves character movement and decisions to their controllers.

The body-scoped scene returns `story_opportunities` for offered clues from a
visible informant within two grid steps. An eligible controller chooses with
`tabletop.campaign.choose`, its own `embodied_entity_id`, and the `scene_id` and
`choice_id`. A choice may set an authored ending or open a later route through
prerequisites. The write rechecks the same access when it commits. Dead informants,
departed invitees, deadline failures and alternative routes update the director.
Operators can inspect conflicts and the preserved world consequences in branch replay.
An autonomous character can take either offered route or move away without committing a
choice. The policy weighs visible choice labels, the pinned card and comparable accepted human
play. If decision deliberation is configured, the model sees the clue, labels, and allowed action
names. Human choices recorded while an observation is still projecting are retained for audit and
excluded from contextual learning. The Game Console still uses the [typed player choice workflow](PLAYTEST_GUIDE.md#optional-typed-choice-for-route-verification)
for manual route verification.

## Private campaign library

In **Campaign console → Library**, choose **DM Books** or **Lore**. Enter the source title
and edition, select a PDF up to 64 MiB, and choose **Upload PDF**. The background worker
indexes up to 1,000 pages. Image-only PDFs need searchable text before indexing. Search a
rule or creature by name and select a citation to open the original local PDF at that page.
Each chunk contains up to 1,400 characters from one PDF page, with up to 200 characters of
overlap. Use DM Books for rules and stat blocks, and Lore for campaign history and settings.
The citation displays the PDF's explicit page label when available and always links using
its one-based PDF page number.

The world-scoped document, source and search routes live under
`/api/v2/worlds/{world_id}/library`. They require world management authority. Re-uploading
the same bytes with the same title, edition and section reuses the document. A queue
connection failure can be retried by uploading the same file again.

The AI DM's instruction planner searches both sections in parallel with local full-text
retrieval. It receives bounded matching excerpts alongside its authorized world facts
and records the exact source and chunk hashes that it received. The configured model
receives those excerpts. Use the local model configuration when the excerpts should stay
on the machine. Keyword search and PDF indexing do not require that model.

## In-world parties

Submit party actions through `POST /api/v2/commands` with the acting `embodied_entity_id`
and the usual run, branch, and idempotency fields.

- `tabletop.party.create` takes `{name, goal, motive?}`. The founding body becomes the first
  member and leader. The motive is `DUTY`, `CURIOSITY`, `CARE` (the default), or `RECOVERY`.
  The `party_id` is returned in the result.
- `tabletop.party.invite` takes `{party_id, invitee_id, role?}`. A member can invite a capable body
  within one grid step when both can see each other. The invitation carries the offered goal.
  Roles are `COMPANION` (default), `FRIEND`, `RIVAL`, `HIRELING` or `DEPENDENT`. The party's
  optional `roles` map records non-default roles by member ID until departure. An invitation
  role describes the proposed arrangement. It cannot set trust, attraction, control or pay.
- `tabletop.party.respond` takes `{invitation_id, accept, expected_goal?}` from the invited body's controller.
  Supply the offered goal on acceptance to reject a changed charter, as the NPC runner does.
  When `terms_changed` is true, decline and request a fresh invitation.
  Accepting requires a still-present, perceivable inviter who remains a member. Declining
  consumes the invitation without adding the body. A fresh accepted invitation after a
  departure produces a reunion event with the prior departure event ID.
- `tabletop.party.leave` takes `{party_id, reason, hostile?}`. The member leaves voluntarily and
  their outstanding invitations are withdrawn. If a leader leaves, the earliest remaining member
  takes the lead. A hostile exit records the character's stated break in the event history.
- `tabletop.party.plan` takes `{party_id, goal, waypoint?}` from the current leader. A waypoint
  has `x`, `y`, optional `z`, and optional `zone_id`. Its event ID identifies the plan.
- `tabletop.party.follow` takes `{party_id, plan_event_id, follow}`. Each member makes its own
  choice for that exact plan. A new plan requires fresh agreement. An interested autonomous
  follower can favor ordinary steps toward a waypoint on the same floor and in the same zone.
- `tabletop.party.transfer_leadership` takes `{party_id, successor_id}` from the current leader.
  A capable nearby member can take responsibility for the charter. Body control is unchanged.
- `tabletop.party.supplies` takes `{party_id, direction, amount, item?}`. `DEPOSIT` and `WITHDRAW`
  move owned goods or gold between the acting body and a shared cache at its first deposit site.
  Members must stand at the cache to use it. Omit `item` to move gold.

The body-scoped `/scene` response includes `parties` for that body's memberships and
`party_invitations` for its pending invitations. The party view contains the charter, leader,
member IDs, agreed travel plan and contributed supplies. A member can share what they know
through ordinary speech. Only recipients who hear the statement receive its testimony under the
normal perception rules. Private departure reasons remain scoped to their source. Party actions
currently use the typed API.

An active autonomous character with a pinned character persona can respond to a nearby inviter.
The runner considers the offered motive, the invited character's traits, and hostility that
character witnessed. A resident can accept or decline through its existing autonomous controller.
The model sees up to eight nearby invitations with their offered goals and local references.
Absent or distant inviters leave room for nearby choices. The server owns the invitation ID,
command parameters, and authorization.

### Creatures and handlers

Use the existing command API. This release has no dedicated creature editor.

1. Configure the branch clock for the run. When forking a trial, bind its copied clock
   to the new run before attempting a timed action. Choose a living, capable `NPC` or `CREATURE`
   body with HP and a position. Keep its entity ID. For autonomous decisions, attach a
   character card, pin its character persona and enable the body's autonomous controller
   as for a resident. Start the clock, projector and character worker. Choose a creature
   without an active population routine if you want this controller to handle offscreen turns.
2. With `entity.control`, submit `tabletop.creature.configure` once. For an ownerless hound,
   use the following parameters, replacing the placeholder with its existing UUID.

   ```json
   {
     "target_id": "<hound>",
     "intelligence": "REASONING",
     "temperament": "STEADY",
     "instinct": "SOCIAL",
     "training": ["FOLLOW", "STAY"]
   }
   ```

   Optional `owner_id` names another body. Intelligence can also be `INSTINCTIVE`.
   Other temperaments are `TIMID` and `BOLD`. Other instincts are `EXPLORE` and `SHELTER`.
   Limits are 64 creatures per branch and 64 linked or remembered contacts per creature.
3. Grant a handler with `tabletop.creature.link` and parameters
   `{"target_id":"<hound>","person_id":"<handler>","kind":"HANDLER","grant":true}`.
   Use `false` to revoke only that link and cancel its outstanding order.
   `TRAVEL` can guide social creatures toward a visible companion. `RIDER`, `SUMMONER`,
   `MAGIC` and `CARETAKER` record independent relationships. Physical riding and timed
   summons are separate work. These links never grant account or body control.
4. From the adjacent handler's controlled body, send `tabletop.creature.order` with
   `{"target_id":"<hound>","instruction":"FOLLOW"}`. Alternatives are `STAY` and `ROAM`.
   Both participants must see each other and the creature must hear the signal.
   A successful request returns `ASKED` and an `order_id`. Watch the visible entity's
   `creature` view for `pending_order_id` and your own `last_answer`. Earlier answers can
   remain visible while a new request is pending. The creature can refuse. A controller
   answering directly uses `tabletop.creature.answer` with `order_id` and boolean `accept`
   from the creature's body. The original request and any accepted instruction expire after
   120 simulated seconds. The creature can wait with `tabletop.creature.wait` or take
   ordinary steps. Only committed movement changes its position.
5. To feed a hungry creature, use `tabletop.creature.care` with `target_id` from an
   adjacent body carrying `food`. Each meal grants 20 trust and 10 loyalty to that
   caregiver, both capped at 100. To adopt an ownerless creature, earn 20 trust and send
   `tabletop.creature.ownership` with `target_id` and `action` set to `ADOPT`.
   An owner can `ABANDON`, `OFFER` to a nearby `successor_id`, or `CANCEL` an offer.
   The offered successor accepts with `ADOPT` while near both participants. Transfer
   leaves independent handler grants intact. Revoke a grant explicitly when needed.

The operator catalog exposes registration, links, care, ownership and requests with
their normal authority checks. The creature's answer and wait are excluded from that menu.
The DM can inspect traits and roles with `world.inspect`. Player scenes omit other
people's relationships, private bond scores and unseen creatures' current activity.

### Playing with autonomous residents

Use an NPC that has a character card, pinned character persona, authorized autonomous
controller and running world clock. Run the normal character runner and projector. Invite
the resident through the party commands above. A party seat never starts a controller.
The runner defers to the offscreen routine when that routine owns the resident's time.
The six-seat demonstration host has its own cast and does not enable every background extra.

The resident considers its own evidence, visible threats and losses, plans, due commitments
and the offer. With deliberation configured it may pick a permitted option. Otherwise
the scored policy decides. A departing member can accept another party's invitation
on a later turn. A truce or surrender is a spoken offer and stops the resident's attacks
while remembered, until attacked again. Other combatants still decide what to do.
An encounter stays open until ended through the normal encounter controls.

For a direct appeal use `tabletop.dialogue.speak`. For example, after offering a
`HIRELING` role send the following parameters, replacing the placeholder with the
resident's entity UUID.

```json
{
  "text": "I will pay you five gold.",
  "address": { "listener_id": "<nearby resident UUID>" }
}
```

The fallback recognizes a limited set of English phrases. For pay use “pay you”,
“offer you” or “wages of” with a positive amount and gold, silver, copper or coins.
The NPC can ask for terms or decline. State the offer after the invitation and
before the next decision if possible. Use normal trade actions for actual payment.

To use an existing social roll, give the exact words as the method of a
`tabletop.check.attempt` targeting that listener. After a DM resolves a rolled
Persuasion, Deception, Intimidation, Bargaining or Flirting check, add its `attempt_id`
inside `address` on the speech command. The server rechecks contact and the original
scene. A new command cannot reuse the delivery. A retry with the same key returns
the original receipt. The listener hears an assured, hesitant or mixed delivery only
if the sound reaches them. Nearby people may hear the words. The goal, roll, skill and
listener identifier are excluded from the sensory payload. A confident lie remains
testimony. Interest requires the listener's own positive attraction and willingness.
No check obliges an NPC or a player to agree.

Quest contract `tabletop-quests-2.1.0` uses `POST /api/v2/commands`.

- Manager `tabletop.quest.configure`: `{giver_id, title, description, objectives, reward_gold?,
  reward_items?, alternate_giver_ids?, alternate_approaches?, required_items?, transferable?}`.
  Completing all objectives of any one approach satisfies the task. Each alternate approach
  has a `title` and `objectives`. `required_items` checks carried inventory when a body accepts.
  Rewards reserve the original giver's available gold and inventory at creation. Titles and
  descriptions are public in-world text.
- Objectives each have `description` plus one discriminated definition: `kind: "MOVE"` with
  `x,y,zone_id?,z?`; `kind: "DEFEAT"` with distinct `target_ids` (all must be defeated once);
  `kind: "TRADE"` with `side: "BUY"|"SELL",counterparty_id,item,quantity`; or `kind: "WEED"`
  with `units`. Targets/counterparties must exist in the same branch. DEFEAT means a genuine
  positive-to-zero HP outcome caused by the owner's attack/spell, not necessarily permanent death.
- Controlled `tabletop.quest.accept`, `tabletop.quest.advance` and `tabletop.quest.claim` accept
  only `{quest_id}`. Accept records the body responsible for the task. Advance only reviews
  recorded status. Objective progress and reward amounts come from the registered quest rules.
- Controlled `tabletop.quest.offer_transfer` takes `{quest_id, recipient_id}` from the current
  holder of a transferable active or ready quest. The named recipient can inspect the nearby
  holder and use the ordinary `accept` command. The existing progress travels with the quest,
  and the transfer consumes the offer. The recipient must meet its item prerequisites.
- Manager `tabletop.quest.cancel` accepts `{quest_id}` and returns any unsettled funded reward once.

Initial acceptance and claim require a capable, visible, adjacent contact. The command checks the
original giver first, followed by the declared alternates. An authorized alternate can present or
settle the quest after the original giver dies, using the existing escrow. Transfer interactions
require contact between the current holder and recipient. These exchanges reserve both bodies for
six seconds and enforce encounter/readiness checks. Claim and cancellation retain terminal state.
Offscreen WEED progress counts only newly committed work after acceptance, excluding action-busy,
blocked or pre-acceptance work. The ordinary command receipt remains the retry authority.
Scenes expose nearby `quest_offers` as public descriptions/rewards; only the observing body's
`quests` includes its journal, with active tasks first and up to 32 recent entries. Full terminal
history remains canonical. Source commands, raw target/counterparty IDs and owner metadata are
excluded from these views. Fiction context version `character-context-1.6.0` replaces quest IDs
with local task references. The console prepares `/quest accept|status|claim <quest id>` intents
from the offer or personal journal; choosing a button focuses the draft and sending commits.
Both views list required items and all visible approaches. The personal journal shows each
objective's recorded progress, including the alternate approach that made a quest ready.
This wires enforcement and observed opportunities; autonomous goal selection remains checklist F.

Trade contract `tabletop-trade-2.0.0` uses these typed commands through `POST /api/v2/commands`:

- `tabletop.economy.configure_offer`: world-manager capability `entity.control`, with
  `{maker_id, side: "SELL"|"BUY", item, quantity, unit_price, valid_for_seconds?}`.
- `tabletop.economy.offer`: controlled capable maker with `entity.act`; same terms without
  `maker_id`. SELL reserves its inventory; BUY reserves its gold. Default lifetime is 86400 seconds.
- `tabletop.economy.trade`: controlled capable taker, `{offer_id, quantity?}`. Quantity defaults to
  one. No caller-supplied price, item, counterparty or direction is accepted. A zero-price gift
  still requires an explicit maker offer. Contact, perception, funds/stock, encounter and both
  bodies' readiness are checked atomically; the exchange occupies both bodies for six seconds.
- `tabletop.economy.withdraw_offer`: controlled maker, `{offer_id}`; normal action cost.
- `tabletop.economy.cancel_offer`: manager cancellation, `{offer_id}`; no physical action cost.

Unused escrow returns on cancellation/expiry and active offer state is removed. Old committed
trade receipts still replay on their original key; new requests must use the offer contract.
The perceived scene exposes `trade_offers` only on inspected contact-range makers (and one's own
body): offer ID, side, item, available quantity and unit price. No private book, source command,
run provenance or expiration metadata is exposed. Context version `character-context-1.6.0`
uses fiction references instead of offer IDs. This exposes opportunities without yet adding an
autonomous trading policy. In the console, choose a quote, then send the prepared intent, or use
`/trade <offer id> [quantity]`, `/offer buy|sell <item> <quantity> <unit price>` and
`/withdraw <offer id>`. Stale quote rejection preserves the draft and refresh never invents offers.

Rules `tabletop-action-rules-1.2.0` derive attacks from a canonical body's ability scores,
equipped registered weapon and training. Unarmed/spear attacks use Strength; a shortsword uses
Dexterity when it is higher. Attack bonus is the ability modifier plus proficiency if trained;
damage bonus is that ability modifier. Proficiency is 0..6 and scores are 1..30. Poison/fear still
apply disadvantage, and existing perception, range, incapacity, clock/initiative and resource
checks remain mandatory. Old flat bonus fields cannot override a body with configured scores.

New character bodies pin starting scores, level-derived proficiency (2..6) and training for all
three registered weapons. No class gate prevents using owned gear; an untrained weapon simply
omits proficiency. Legacy bodies without scores retain their explicit old flat profile until
an authorized manager configures them; no mutable card data is consulted to guess their stats.

`tabletop.body.configure` is a manager-only typed definition command requiring world-scoped
`action.propose` and `entity.control`. Parameters are `entity_id`, `ability_scores` (the six named
scores, omitted entries default 10), `proficiency_bonus` (default 2), `trained_weapons` (up to 3
registered IDs), `known_spells` (up to 2 registered ARCANE_BOLT/MEND IDs) and `equipped_weapon`
(default UNARMED). The defaults are the project's starting definition, not caller-selected attack
rolls or damage. A configured non-unarmed weapon must already be owned. The command cannot
change HP/mana/inventory, revive a body, supply an attack bonus or invent weapon/spell rules.
It preserves existing action costs and conditions. Use `tabletop.resources.configure` separately
for known resource capacities. Retries return the original definition receipt without resetting
subsequent equipment or resources.

`/equip UNARMED|SHORTSWORD|SPEAR` submits controlled `tabletop.equipment.equip` with only
`weapon_id`. A capable, authorized body may ready its owned weapon under ordinary six-second
action/initiative enforcement. Unknown, unowned, already equipped or forged-stat attempts fail
without writes. Successful changes emit a sight-scoped in-world description, not internal rules
metadata. The live sheet exposes only allowlisted own-body scores and derived bonuses through
its existing state request; authored-card values never stand in for unavailable canonical stats.

World managers submit `tabletop.encounter.start` with only `participants` (2..64 distinct living
body UUIDs), requiring world-scoped `action.propose` and `entity.control`. A current run clock is
required. The kernel allocates a recorded action seed and rolls d20 + floor((DEX−10)/2) from each
canonical body's ability scores; legacy bodies without that field use DEX10. Sort descending by
total, then bonus, then UUID. New character bindings pin their authored starting scores into the
body; later card edits cannot rewrite ability scores or an already rolled order.

Policy `tabletop-initiative-1.0.0` gives each participant a six-second window in that fixed order,
repeating on the shared clock. Starting an encounter does not advance time. Physical actions still
reserve their ordinary body-owned duration; fast movement may use multiple steps in a window,
while a six-second action consumes its readiness. Speech and camera changes remain legal off turn.
A missed, sleeping, incapacitated or dead participant's window passes as time advances. Other
bodies continue working and living; clock boundaries enforce participant readiness for offscreen
work too. These continuous-time rules do not implement a separate frozen-world turn engine.

Out-of-turn attempts return `invalid_operation`400 without writes or costs; runners wait without
spending failure/step budgets. Concurrent attempts serialize under the branch lock and retries
return the original receipt. Players see only their own `action_wait_seconds`, never other
bodies' initiative rolls, encounter IDs, future windows or seed provenance in sensory context.
Physical interaction with someone in a different/unjoined encounter is rejected. A body cannot
belong to overlapping encounters or begin manual rest during combat. World managers choose all
participants without class/party restrictions; to change the roster, stop and start an encounter.

`tabletop.encounter.stop` accepts only `encounter_id` under the same manager capabilities. It
removes the active projection while preserving append-only command/event history and receipts;
it does not refund body action costs. A current-run manager can end a previous run's stale
encounter. There may be32 active encounters; completed fights do not consume a lifetime quota.

The console accepts `/stabilize <perceived target name or id>`, submitting
`tabletop.combat.stabilize` with strict `target_id` parameters. A capable controlled body must
be adjacent to a visible living body at 0 HP. Successful first aid stabilizes it and reserves
six simulated seconds; rejected/repeated actions do not spend time twice. Cast/invoke MEND can
also rescue a living 0-HP body with known positive maximum HP, but never revive a dead one.

New damage-induced defeats retain private physical seed provenance and pending death saves.
Every six seconds, a d20 of 10+ succeeds, a natural 1 adds two failures and a natural 20 restores
1 HP. Three successes stabilize; three failures mark death. Stable bodies with known positive
maximum HP recover 1 HP after one simulated hour. Existing unrelated conditions remain intact.
Pending saves on clockless branches start when their clock first advances. Old zero-HP bodies
without a new defeat record are not assigned fabricated past rolls; first aid remains available.
Clock advance, retry and restart preserve the same indexed saves. Save seeds/counters are not
part of sensory scene/context contracts. Whole-section C acceptance remains a separate gate.

`/rest short|long` submits the controlled `tabletop.rest.start` intent, with only `kind` set to
`SHORT` or `LONG`. The current run's configured clock, positive HP, capability and entity control
are required. A busy body or one with an active manual activity/enabled routine cannot start.
The existing canonical activity owns progress: starting rest grants no instant resources and does
not advance global time. Successful physical effort or taking damage cancels a manual rest;
speech and camera changes do not. Incapacity or displacement cancels it on clock reconciliation.
An authorized manager can also cancel through the existing `tabletop.activity.cancel` command.

`tabletop-rest-1.0.0` awards a one-time ceil(max_hp/4) HP benefit after 3600 uninterrupted seconds.
After 28800 seconds, a long rest restores HP/mana to known caps if at least 86400 seconds have passed
since the prior long-rest benefit. It also receives the earlier hourly benefit. An ineligible
long rest still reduces fatigue; it cannot refill mana early. These are the project's versioned
rules, not a claim to implement every tabletop ruleset. Recovery never removes independent
conditions, revives a dead/downed body, or infers missing capacity from mutable character cards.
Offscreen routine REST/SLEEP uses the same uninterrupted thresholds and cooldown. Interruptions
reset recovery eligibility; accumulated gardening/routine work retains its separate progress.

Newly bound bodies initialize `max_mana` from starting mana. Legacy bodies with unknown caps do
not receive invented refills. A world manager may submit `tabletop.resources.configure` with
strict `entity_id`, `max_hp` (1..100000) and `max_mana` (0..100000), requiring `entity.control` and
`action.propose`. Raising caps does not refill resources; lowering below current HP/mana is
rejected atomically. Players cannot use this command to change their own caps. Trials remain
isolated, and retries return the original receipt without resetting progress or granting twice.

`tabletop.condition.apply` is a registered typed command for world managers. Its strict parameters
are `target_id`, `condition` and `duration_seconds` (1..86400). Conditions are case-insensitive
`stunned`, `incapacitated`, `unconscious`, `paralyzed`, `poisoned` or `frightened`; death is not a
temporary condition. The target must exist in the branch, and that branch must have the current
run's clock. Required world capabilities are `entity.control` and `action.propose`; another
world's DM role grants no authority. The result reports `effect_id`, target, condition and absolute
`expires_seconds`. Clients cannot choose source IDs/expiry, and at most32 timed sources fit per body.
Retries return the original receipt even after expiry; they do not reapply the condition.

`tabletop.divine.bless` retains `target_id`, `blessing` and `duration_turns`. With a matching clock,
each turn lasts six simulated seconds and the result includes `expires_seconds`. Separate grants
expire independently. Without a clock, the legacy remaining-turn record is retained until the
first clock advance anchors it. Blessings remain descriptive grants; no new stat bonus is inferred
from their names. Current permanent conditions and historical receipts remain unchanged.

The live sheet reports active condition names through its existing typed fields; private creating
command/run metadata is excluded. Clock advancement processes intermediate boundaries, so an NPC
stunned for five seconds during a ten-second advance can only work for the remaining five.

On a configured clock, successful controlled physical commands reserve per-body action time. Physical
actions cost six simulated seconds and a five-foot movement step costs
ceil(30/body speed), at least one second. Callers cannot choose these costs. Before readiness,
new actions return existing `invalid_operation`400 without writes; retrying an already committed
idempotency key returns its original receipt. Paused clocks can be advanced explicitly by their
authorized operator; actions do not move global time. Unconfigured worlds stay untimed.
Speech, console interpretation and quest bookkeeping do not spend physical action time. The
camera/control-mode command is presentation only: it does not wait for readiness, wake a body,
or consume/reset its action budget. Controlled-entity authorization still applies. The
own-body `PerceivedEntity.action_wait_seconds` reports remaining readiness; it is null for
other bodies. Character proposals omit impossible candidates and unattended runners wait without
spending budgets, including proposal/commit races. A guard expires at its six-second boundary
through either a clock tick or explicit advance. This does not add full initiative, timed
condition/blessing definitions or death/recovery policy.

`PATCH /api/v2/player/characters/<character_id>` rejects supplied `status`, `current_hit_points`,
`maximum_hit_points`, `armor_class`, `speed` or `ability_scores` after `entity_id` is bound. A non-null `world_id`
that differs from the bound world is also rejected. This applies to administrators as well as
owners and returns the existing `invalid_operation`400 without partial identity/card writes.
Use authorized world actions for current physical effects. Same-world/identity edits remain
supported; unbound cards retain their starting-stat controls. Existing null-as-omitted PATCH
semantics are preserved, so null cannot detach a body or clear its world through this route.

`GET /api/v2/player/characters/<character_id>/live-state` returns `character_id`, authored
`card_version`, `source` (AUTHORED or KERNEL), and optional typed `body`. KERNEL body fields include
world/branch/entity IDs, projection_version, HP/max HP, status, armor, speed, mana, owned inventory,
equipped weapon, learned spell IDs and conditions. The projection includes carried `gold`,
optional `max_mana`, `ability_modifiers`, `initiative_bonus` and `training`. The top-level
body field `proficiency_bonus` is the applied bonus for the equipped item. The training
object holds the base bonus and trained items. `spell_rules` lists only learned spells.
Active `death_saves` expose status and counters at zero HP. The
world's canonical branch is authoritative. Status distinguishes ALIVE, ASLEEP, INCAPACITATED,
DEFEATED and DEAD. Reading neither changes card data nor commits a simulation action.

The caller must own the card or be an administrator, retain world access, and control/inspect the
bound body under the existing scene authority rules. Other owners and revoked roles receive 403.
Unbound cards return AUTHORED with a null body. Missing bound metadata or projection returns
409 with `character_body_unavailable`. Success and errors use `Cache-Control: no-store`.

The Player Dashboard reads this endpoint for the selected sheet. Bound resources are read-only;
unbound cards retain starting HP/status controls after an explicit AUTHORED response. A visible
tab polls serially every five seconds; visibility changes and Refresh request fresh state.
Changing character or leaving the sheet aborts and discards obsolete reads. Errors clear displayed
resources rather than falling back to card values; 401/403 stop automatic polling until manual
Refresh. Background reads preserve unsaved identity edits. Refresh characters separately reloads
the card library and membership list.

Voluntary controlled commands reject incapacitated bodies consistently. A valid human command
can wake ordinary sleep, including attack/cast/invoke; an invalid attempt does not wake or spend
resources. Autonomous sleepers retain the existing suspension behavior. Own scene status reports
`INCAPACITATED` or `DEAD` for the action catalog; other bodies' private condition lists are not
exposed through this mapping. MEND cannot resurrect a dead body with stale positive HP.

`POST /api/v2/cognition/decide` supports `mode: "CHARACTER"` with required `world_id`, `branch_id`,
`run_id`, `embodied_entity_id` and `idempotency_key`. No other fields are accepted. The response
is the existing character receipt (`execution_mode: "PROPOSAL_ONLY"`, `committed: false`) with
`Cache-Control: no-store`. The same key/scope/actor on the entity-scoped `/character-proposals`
route returns the same receipt. Identity, scene, history and actions are server-derived; kernel
submission is a separate authorized step. Omitted mode preserves the privileged legacy
EVALUATION request/201 response; explicit `mode: "EVALUATION"` is also accepted.

The Flask application serves the React client and a JSON API from the same origin. Browser pages
live under `/v2/*`; API resources live under `/api/v2/*`. UUIDs are serialized as strings and
timestamps use ISO 8601.

Attack contract 2.1.0 allocates physical roll seeds on the server. The optional proposal `seed`
remains decision/evaluation provenance and cannot select a live attack roll. Submit a new
idempotency key for a distinct action; retry the original key to recover its original outcome.
Authorized canonical command receipts include private `result.randomness` provenance. Character
observations and generated dialogue receive only their masked physical facts, never this proof.

## Authentication

### Browser sessions

`POST /api/v2/auth/login` accepts a username and password. A successful response sets the
HTTP-only `ttdm_session` cookie with `SameSite=Lax`; HTTPS deployments also receive the `Secure`
flag. The server stores only a hash of the session token.

Login remains public but applies the same write-origin checks as authenticated browser writes.
Cross-site Fetch Metadata, a foreign or opaque Origin, and malformed Origin ports are rejected
before credentials can create a session cookie. Same-origin and headerless automation login work.

Useful routes:

| Method and route | Purpose |
| --- | --- |
| `POST /api/v2/auth/login` | create a 12-hour session |
| `GET /api/v2/auth/session` | return the authenticated account and role summary |
| `POST /api/v2/auth/change-password` | replace the current password and rotate sessions |
| `POST /api/v2/auth/logout` | revoke the current session and clear the cookie |
| `GET /api/v2/profile` | retrieve the current profile |
| `PUT /api/v2/profile` | replace editable profile fields |

The bootstrap `admin` / `admin123` credential is accepted only as an installation entry point.
That account has `password_change_required=true`; all protected application routes except session
inspection, password change, logout, and health return `403` until the password is replaced.

### Automation compatibility

Local automation may send `X-TTDM-Operator-Token` with the value configured in
`TTDM_OPERATOR_TOKEN`. The operator token is a machine-level compatibility boundary, not a user
account and not a substitute for player/DM role assignment. Requests without a cookie or token
are accepted only under the fail-closed loopback Host/Origin policy.

In reference mode without an operator token, a request carrying a
`ttdm_session` cookie uses normal session validation and the signed-in
account's permissions. Invalid operator headers, including non-ASCII
values, do not grant privileged access. The A2A agent card advertises
Bearer authentication using `httpAuthSecurityScheme` and `securityRequirements`.

In a peer observation, a row in `scene.surroundings` can include
`landmark: true` when that observer can classify the object as a landmark.
An absent flag does not establish what an unidentified presence is.
The top-level `speech_references` map lets a director compare identified
people when scene ordinals change. Its opaque values are specific to
the observer, binding, run and perceived name. They do not identify
anonymous figures or serve as action targets.

## Roles and authorization

- `ADMIN` is global.
- `DM` and `PLAYER` are assigned per world.
- A combined DM + Player account simply has both world roles.

The frontend hides unavailable workspaces, the API enforces the matching product role, the
simulation layer resolves world-scoped actor authority, and PostgreSQL RLS checks protected rows.
UI visibility is never treated as authorization.

## Discovery and health

| Method and route | Purpose |
| --- | --- |
| `GET /healthz` or `/api/v2/health/live` | process liveness |
| `GET /readyz` or `/api/v2/health/ready` | dependency and migration readiness |
| `GET /api/v2/worlds/{world_id}/operator/status` | authenticated campaign progress and worker diagnostics |
| `GET /api/v2/meta` | runtime mode and contract metadata |
| `GET /api/v2/bootstrap` | worlds, active context, authenticated actor, and client bootstrap data |
| `GET /api/v2/commands/contracts` | registered typed command schemas |
| `GET /api/v2/personas/schema` | persona dimensions, dependencies, and constraints |

Readiness returns `503` with per-dependency details if a configured PostgreSQL, Redis, Qdrant, or
migration check is unavailable.

Campaign status requires a signed-in world manager with `world.read.all` and `entity.control`.
It returns the current branch, continuation epoch, clock executor, time, next due time, and
clock phase. The durable response includes due work and retry or lease timing, projector backlog
and age, and aggregate task failures or expired leases for that world. Responses use `no-store`.
Worker pulses reflect successful passes through the separate processes. Operator model availability
reflects a recent result from the operator worker, with `UNKNOWN` before any observation or after
it expires. The response contains no task instructions, provider configuration, or event payloads.

## Administrator workflow

1. Sign in and complete the mandatory password change.
2. Open Admin Dashboard and create accounts with a temporary password.
3. Assign `ADMIN` globally only when platform administration is required.
4. Grant `DM`, `PLAYER`, or both for each relevant world.
5. Create or inspect worlds, actors, entities, runs, snapshots, and trial branches in Control
   Plane.
6. Review append-only account activity in the admin audit view.

Account routes:

```text
GET    /api/v2/admin/users
POST   /api/v2/admin/users
PATCH  /api/v2/admin/users/{user_id}
DELETE /api/v2/admin/users/{user_id}
PUT    /api/v2/admin/users/{user_id}/password
PUT    /api/v2/admin/users/{user_id}/roles
PUT    /api/v2/admin/users/{user_id}/worlds/{world_id}/roles
GET    /api/v2/admin/audit
```

The final administrator cannot remove their own last admin role, disable themself, or delete
themself, and the last administrator who can still sign in cannot have their role removed, be
disabled, or be deleted by anyone. Disabled administrators do not count toward that guard, because
a disabled administrator cannot administer anything. Password resets revoke the user's active
sessions and require another password change.

Five failed logins lock an account for fifteen minutes. Attempts during an active lock
do not extend it. After expiry the count restarts and five new failures can trigger another lock.

## Player workflow

1. An administrator grants the account `PLAYER` for a world.
2. The player opens Player Dashboard and chooses that world.
3. They create a character by:
   - building one from editable fields;
   - generating one deterministically from a seed; or
   - importing a JSON character template.
4. The dashboard displays class, ancestry, background, level, hit points, armor class, movement,
   ability scores, and `ALIVE`, `DEAD`, or `RETIRED` status.
5. Accept a player invitation, then have the DM assign the playable character.

Routes:

```text
GET    /api/v2/player/characters
POST   /api/v2/player/characters
PATCH  /api/v2/player/characters/{character_id}
DELETE /api/v2/player/characters/{character_id}
GET    /api/v2/games
GET    /api/v2/games/invitations
POST   /api/v2/games/{game_id}/invitation
GET    /api/v2/games/{game_id}/sessions
```

Character writes are owner-scoped unless an administrator is acting through an administrative
flow. Imported templates are parsed and validated before persistence.

Character create/import and patch accept `authored_identity`: `backstory` (up to 12,000 characters)
and `motives`, `values`, `bonds`, `secrets`, `initial_known_facts` (each up to 20 nonempty strings
of 500 characters). Unknown identity fields, non-string entries, and over-limit input fail before
persistence. Whitespace is trimmed. Patch replaces the complete identity when supplied; omitting
it preserves the existing identity. An empty object clears it. Character sheet edits cannot use
the reserved `_authored_identity_v1` storage key. Legacy records receive an empty identity.

Responses include the typed identity and `card_version`, a SHA-256 content identifier over the
card schema, name, species, class, background, level, ability scores, and authored identity.
Wounds, status, ownership, world/body assignment, equipment, and timestamps do not alter this
identity version. This identifies current content; it is not an archive of prior cards or a
replacement for canonical entity state. Existing private JSON sheet storage persists the identity
without a schema migration. DM assignment lookups still return summaries only.

Starting knowledge is player-authored fiction, not a verified world fact or a sourced memory.
This change does not feed the identity into model prompts, minds, lore retrieval, or live decisions;
trusted approval and explicit persona/mind/body bindings remain required.

When a DM assigns a character to a game membership, the portal character is linked to a kernel
embodied entity. The player receives `entity.act` plus control of that specific body; this never
confers administrative `entity.control` over the world.

## Perception-scoped game workflow

The Player Game Console never reads canonical entity positions or the raw event ledger. It lists
authorized embodied viewpoints and loads a `PerceivedScene`:

```text
GET /api/v2/worlds/{world_id}/viewpoints
GET /api/v2/worlds/{world_id}/branches/{branch_id}/entities/{entity_id}/scene
GET /api/v2/events/{event_id}/perceptions       # privileged inspection only
```

Normal prose submits `tabletop.dialogue.speak`, an embodied sound emission. The console supports
`/move`, `/attack`, `/guard`, `/stabilize`, `/cast` and `/invoke` through their typed movement/combat/magic
contracts. Unknown slash commands show those supported actions, retain the draft and make no
command request. API callers can explicitly submit uninterpreted OOC/interface text through
`tabletop.console.submit`; recording that proposal does not execute a physical action.
The scene contains only current perceived entities and subjective
observation presentations, with detail levels from anonymous `PRESENCE` through `INSPECTED`.

Accepted embodied `POST /api/v2/commands` receipts include `scene_refresh` with `world_id`,
`branch_id`, `observer_entity_id`, `event_id`, and the committed `projection_version`. The client
reads the same scene with `?after_event_id={event_id}`; the response adds `refresh` containing
`event_id`, `ready`, and `observed`. Normal scene reads omit this metadata. Scene responses use
`Cache-Control: no-store`. The cursor is authorized for the submitting actor and exact body and
timeline; it grants no additional visibility. `ready` requires the expected subjective observation
when the frozen event-time grant produces one. Unperceived actions are ready without inventing
an observation. Durable reads hydrate a request-local mind snapshot from the RLS repository, so
separate projector processes are visible without replacing the API's shared projector cache.

The console polls every 200 ms for at most eight seconds after acceptance, requiring both the
canonical version and observation boundary. Only authorized observations enter the feed, keyed
by source event. A timeout or read failure reports that the action was accepted and offers a
read-only retry. Writes and post-acceptance reads never fall back to successful demo data.

Continuous console updates use serial, cancellable polling every 2.5 seconds while visible,
plus focus/online resynchronization. Reads remain perception-scoped. Older versions and obsolete
responses cannot replace newer scenes, while newly projected observations at the same version
still appear. The chosen body stays pinned; changing an unavailable assignment requires an
explicit character choice, clearing drafts, accepted-action cursors and observations. Background
refresh preserves the current draft/focus. Interrupted reads label the last confirmed scene and
disable actions. Authorization failures clear it and stop polling until an explicit retry.
The human scene response includes `experience_ready`; actions wait for the body's already
committed observations to finish projecting. This interface metadata never enters character
cognition. Missing runs/bodies, inspect-only views, unsupported commands and stale control are
actionable states. Initial live read failures also never become demo scenes.

DMs configure map presentation through the normal command endpoint:

```json
{
  "command_type": "tabletop.map.configure",
  "world_id": "<world UUID>",
  "branch_id": "<branch UUID>",
  "run_id": "<run UUID>",
  "idempotency_key": "map-world-v1",
  "parameters": {
    "zone_id": "world", "name": "Harbor yard",
    "min_x": -4, "max_x": 4, "min_y": -4, "max_y": 4,
    "image_path": null
  }
}
```

Bounds are inclusive grid-cell coordinates, with tokens at cell centers. Optional images must
be local `/static/` assets and are public presentation for viewers of that perceived zone. This
does not create physics zones or reveal hidden entities. Each branch supports up to 128 maps.
The human scene response adds only perceived-zone `map_presentations`; these never enter character
cognition. The console offers known-zone selection and every perceived entity with known
coordinates. Unpositioned entities stay in the list without an invented location. Without usable
configured extents it explicitly auto-fits a coordinate grid to known positions rather than
clamping different coordinates onto an edge.
World/viewpoint changes cancel pending reads and clear drafts, focus selection, and receipt state;
late command responses cannot populate the new viewpoint. Local actions trigger a refresh.
The visible console also polls every 2.5 seconds for changes made by other clients.

## Dungeon Master workflow

1. An administrator grants `DM` for a world.
2. The DM creates a hosted game for that world.
3. They set status, description, player limit, safety notes, and house rules.
4. They invite eligible users as Player or Co-DM, assign characters, and track membership status.
5. They schedule sessions, update public notes, and maintain DM-only notes.

Routes:

```text
GET    /api/v2/games
GET    /api/v2/dm/worlds/{world_id}/eligible-users
GET    /api/v2/dm/games/{game_id}/users/{user_id}/characters
POST   /api/v2/dm/games
PATCH  /api/v2/dm/games/{game_id}
DELETE /api/v2/dm/games/{game_id}
PUT    /api/v2/dm/games/{game_id}/members
DELETE /api/v2/dm/games/{game_id}/members/{user_id}
POST   /api/v2/dm/games/{game_id}/sessions
PATCH  /api/v2/dm/games/{game_id}/sessions/{session_id}
```

DM notes do not appear in player responses. Co-DM membership requires the user's DM world role;
Player membership requires the Player world role.

Use `?view=dm` for managed tables and `?view=player` for joined player tables. The player
dashboard also requests sessions with `?view=player`, including for dual-role users.
The eligible-user response contains only `user_id`, `profile.display_name` and the requested
world's roles. A current world role and a matching game role are checked on each request.

Invitations reserve one of 1–20 player places. Co-DMs do not occupy player places. A PUT may
suggest a character, but an INVITED seat has no session access or new body grant.
On older installations a pending invitation may already control a body. If the game reports
that existing grant, the DM must remove the seat and invite again before the player responds.
Removing it leaves the character and its history intact. A separate accepted assignment for
the same character keeps its control. The invitee
answers via POST with `accept` (boolean), `membership_role` and the exact suggested
`character_id` or null. Decline records LEFT and frees capacity. Acceptance records JOINED.
The DM then selects a character and updates the member to make the seat READY. Switching roles
requires fresh consent. A host who holds the player role can directly assign their own READY seat.
DELETE records REMOVED. Revoke assignments before deleting a hosted game.

Session POST creates a new row. PATCH requires a matching game and session or returns 404.
Send a time with offset in `scheduled_for`, or null to clear it. Fields omitted on PATCH remain
unchanged. Status accepts SCHEDULED, LIVE, PAUSED, COMPLETED and CANCELLED.

The roster editor explicitly selects Player or Co-DM. Its character lookup requires game-host authority
and a target account with Player authority in that world; it returns only character ID, name,
class, level, and status for characters belonging to that player and either this world or no
world yet. It excludes character sheets and backstory. Assignment rejects missing characters,
wrong owners, and characters bound to another world. Choosing Co-DM clears the character selection.

Assignment checks for an unfinished canonical LIVE run before any preparation. Body creation and
card/persona binding are retryable preparation stages: a staged body has no human controller.
The final seat edit and `tabletop.entity.set_controllers` commit together. A failed final edit
leaves the prior seat/control intact; retry reuses the prepared body and binding. Existing join
times survive retries. Switching characters revokes the old body's control unless another game
still assigns it to the same human.

Deleting a member explicitly removes that human seat. On last-seat removal it keeps the body,
resources, card, persona and experience, clears human control, pauses any autonomous runtime and
increments its epoch to fence queued actions. The account's independent world roles remain.
After fresh acceptance, reassigning the same character restores human control and preserves history. Removal is
different from a player handing off to an autonomous stand-in or disconnecting from a browser.

Changing the selected user or membership role immediately clears old character choices and lookup
errors, and disables player saves until the new lookup settles. Obsolete responses cannot replace
the current user's choices. Changing games remounts the roster editor for that game.

## World and command workflow

Control-plane collections:

```text
/api/v2/worlds
/api/v2/actors
/api/v2/worlds/{world_id}/actors
/api/v2/worlds/{world_id}/entities
/api/v2/runs
/api/v2/worlds/{world_id}/runs
/api/v2/snapshots
/api/v2/worlds/{world_id}/snapshots
/api/v2/branches
```

Submit a typed command:

```http
POST /api/v2/commands
Content-Type: application/json

{
  "world_id": "...",
  "branch_id": "...",
  "run_id": "...",
  "embodied_entity_id": "...",
  "command_type": "tabletop.spatial.move",
  "parameters": {"dx": -1, "dy": 0},
  "idempotency_key": "player-turn-42-move-1",
  "seed": 42
}
```

The kernel validates that the run belongs to the world and branch, resolves the command schema,
checks world-scoped capability and entity control, commits one transaction, and returns a receipt
with state/event provenance. Reuse an idempotency key only to retry the exact same logical command.

### Battlefield control modes

The command registry includes engine-neutral hooks for one continuous battle world:

```text
tabletop.battlefield.set_control_mode
tabletop.battlefield.issue_squad_order
```

`set_control_mode` accepts `TACTICAL`, `THIRD_PERSON`, or `FIRST_PERSON`. It changes the
commander's control-mode projection without replacing the entity, weapon, health, squad, enemies,
or encounter. `issue_squad_order` accepts `FOLLOW`, `HOLD`, `FOCUS`, `SPREAD`, or `REGROUP` and
keeps follower AI active while the leader is under direct control.

Future renderers consume `BattlefieldFrame` values built from an explicit authorized visible
entity set and return `BattlefieldControlInput` values for translation into these and other typed
commands. Camera mode does not grant event or entity visibility. See
[Battlefield control modes and renderer hooks](BATTLEFIELD_CONTROL_AND_RENDERER_HOOKS.md).

The server derives a browser user's actor from the signed-in account.
Browsers may omit `actor_id`. Sending a different one is rejected with
`permission_denied`. Only the operator token may name another actor, through the request body or
`X-TTDM-Actor-ID`, because automation has no account of its own. The same rule governs every route
that resolves authority or visibility from an actor: `GET /api/v2/events`,
`GET /api/v2/entities/{entity_id}/mind`, `POST /api/v2/cognition/decide`, and
`POST /api/v2/events/{event_id}/observe`.

Read visible events with `GET /api/v2/events?world_id=...&branch_id=...`. Create a snapshot-based
trial with `POST /api/v2/snapshots/{snapshot_id}/branches`, inspect replay with
`GET /api/v2/branches/{branch_id}/replay`, and submit an approved consequence package through
`POST /api/v2/branches/{branch_id}/promotions`.

### Snapshots and trials

`POST /api/v2/worlds/{world_id}/snapshots` accepts an optional `branch_id`, defaulting to the
canonical branch. It requires current world-scoped `run.branch` authority and captures snapshot
contract 2.1 with frozen entity identity, controller and private metadata. The selected branch must
belong to that world. Branch creation uses the exact snapshot ID and seed; retries preserve an
existing trial's progress. Nested trials retain trial-only entities and historical secrets.
Snapshot bodies stay in the private artifact store; public scenes never receive this metadata.

Legacy 2.0 snapshots remain readable for replay. Creating a new trial from one returns
`invalid_operation` with an instruction to capture a new snapshot, because historical entity
metadata cannot be reconstructed safely. Existing persisted trials remain available. For a durable
campaign checkpoint and a revised continuation, use [the checkpoint workflow](CAMPAIGN_CHECKPOINTS.md).

### Checkpoint holds

Use `/api/v2/worlds/{world_id}/branches/{branch_id}/checkpoint-holds` to hold a canonical
branch before checkpoint capture. `POST` with `{"request_id": "<uuid>"}` pins the current
projection version, hash, command ordinal, event sequence and simulated time. The same ID
replays the existing hold. A different request while a hold is active returns
`checkpoint_hold_conflict` (409). The route requires current `run.branch`, `world.read.all`
and `mind.read.all` authority in the requested world.

`GET` on the collection returns the active hold, or `{"hold": null}`. `GET /{request_id}`
returns a specific hold. While `DRAINING`, `pending_events` counts unpublished outbox rows
from the pinned branch prefix. `READY` means that prefix has finished projecting. New actions
and controller transitions return `branch_checkpoint_held` (409) while either state is active.
Authorized old command and handoff receipts can still be retried.

`POST /{request_id}/release` resumes the branch. Release is idempotent, and a released request
returns its existing receipt if submitted again. PostgreSQL keeps the hold and prefix across
API and worker restarts. See the [campaign checkpoint contract](CAMPAIGN_CHECKPOINTS.md) for
capture, retention and revision requirements.

### Campaign checkpoint capture

In the PostgreSQL runtime, `POST /{request_id}/capture` under the branch's checkpoint-hold
collection accepts `{"label": "Before the ferry raid"}`. The caller also needs current
`entity.read.secret` authority in that world. Capture requires a `READY` hold and a matching
projection and ledger boundary. It verifies pinned local population and decision artifacts before
publishing the archive and returns its checkpoint ID, label, boundary and integrity digests.

`GET /api/v2/worlds/{world_id}/branches/{branch_id}/campaign-checkpoints/{checkpoint_id}`
verifies the stored bytes and returns the private receipt metadata. The archive contents stay in
the server's artifact store. A repeat capture of the same request and label returns the original
receipt, including after release. A different label for that request returns 409. Release the hold
when play or simulation should resume.

### Automatic checkpoints

In PostgreSQL, a world manager can `PUT /api/v2/worlds/{world_id}/branches/{branch_id}/checkpoint-schedule`
with a new `rule_id`, a `label`, and either `interval_seconds`, `event_types`, or both. The interval
uses simulated time measured from the rule's creation. `event_types` matches committed event
types such as `tabletop.dialogue.speak`. A clock advance that crosses multiple intervals creates
one checkpoint at the committed cut. When an API writes several commands atomically, the archive
uses the final cut and records the particular event that triggered it.

`GET` returns the active rule or `{"rule": null}`. Supply its ID as `expected_rule_id` when replacing
it. `POST /{rule_id}/retire` retires the matching rule and retains its history. Automatic capture
uses the same hold and private archive routes for inspection. The world runner captures and
releases the hold after the projector drains the prefix. The archived boundary records both the
originating event and the rule ID.

### Checkpoint retention

World managers can inspect and change the active branch policy with `GET` and `PUT`
at `/api/v2/worlds/{world_id}/branches/{branch_id}/checkpoint-retention`. Set a fresh
`policy_id` and `keep_automatic` between 1 and 1000, or use `null` to keep every archive.
Supply `expected_policy_id` when replacing a policy. Older policy versions remain in the
audit history.

For the same branch, `PUT /campaign-checkpoints/{checkpoint_id}/pin` accepts
`{"pinned": true}` or `{"pinned": false}`. Apply the policy explicitly with
`POST /checkpoint-retention/apply` and its `policy_id`. It verifies the newest
completed scheduled archives before retiring older unpinned archives. Manual checkpoints
remain retained. The response lists newly retired checkpoint IDs and the number of archive
files still pending cleanup. Repeat the apply request after a cleanup failure. Reading a
retired archive returns 409. The original capture receipt remains available on a same-label
retry of the capture request.

### Prepare a timeline revision

An operator with private checkpoint access and canonical commit authority can send
`POST /api/v2/worlds/{world_id}/branches/{branch_id}/timeline-revision-plans`
with `request_id`, `source_checkpoint_id`, `expected_epoch`, and a private `reason`.
Select `FRESH_SEED` to derive a distinct reproducible run seed, or set
`seed_policy: REUSE_CHECKPOINT_SEED` to reuse the archived run seed. Include
`source_live_run_id` to disambiguate a checkpoint with several live runs and no clock.

The receipt identifies the checkpoint, the prospective branch and run, seed policy,
candidate state hash and archived versions. Preparing leaves the current timeline moving.
The operator can read the receipt with `GET /{request_id}` or cancel their plan with
`POST /{request_id}/cancel` under the same path. The request ID is idempotent. A
prepared plan protects the checkpoint while it is available for revision.

Include `corrections` in the prepare request to apply the typed facts below during
activation. Preparation validates each fact against the restored candidate and binds
the corrected state hash using the plan's private `reason`.

Use `POST /{request_id}/activate` under the same path to start the rewind. A 202
response means the current branch is held while its outstanding perception work drains.
Repeat the request to finish activation. A successful response identifies the successor
branch, run and epoch. The new branch starts paused and holds the restored state.
Activation commits an operator-only `kernel.campaign.activate_revision` event in the same
transaction as the new continuation. Use the revision endpoint to invoke this command. The
request returns the same receipt after a restart or a dropped response.
An older prepared plan that cannot restore its pending tabletop mechanics returns 409.
Cancel that plan and prepare a fresh revision from the same checkpoint.
If the plan included corrections, `receipt.state_hash` is the restored baseline hash
and `receipt.correction` returns the committed `event_id` and corrected `state_hash`.
Cancelling a pending plan releases its hold. Operators can audit the archived branch.
Once resumed, ordinary commands can target the restored run through any API process.

Before resume, an authorized operator can submit `tabletop.timeline.correct` to
`POST /api/v2/commands` with the successor world, branch and run. Supply its
`expected_epoch`, `expected_state_hash`, a private `reason`, and one to sixteen
`corrections`. Each entry chooses one entity and one fact. `HIT_POINTS` accepts
`entity_id` and `hit_points` within the living body's hit-point limits. `POSITION`
accepts `entity_id`, `x`, and `y` within the body's current zone, subject to obstacles.
The whole command is rejected if a fact is invalid, repeated, or stale. The ordinary
command idempotency key returns the original receipt on retry.

`tabletop.recovery.resurrect` accepts `target_id` and an optional `hit_points` that
defaults to 1. It needs operator authority and an existing dead body on the canonical
timeline. Witnesses in range can see the resurrection. Earlier memories and quest
outcomes remain part of that timeline.

Use `POST /{request_id}/resume` on the completed revision plan with a fresh resume
`request_id` and the restored `expected_epoch`. The default resumes the archived
clock if the branch has one. Set `run_clock: false` to keep time paused. Controller
modes are reconciled against current ownership and grants. The receipt reports which
controllers are human, autonomous, or paused. Repeating the same request returns that receipt.

### Temporary character protection

A world manager submits `tabletop.protection.configure` to `POST /api/v2/commands` on the
canonical world, branch, and run. Leave `embodied_entity_id` out. Parameters are
`entity_id` for a living body, `expected_revision` (0 for the first rule), `scope`
(`ANY_DAMAGE`, `MELEE`, or `SPELL`), `behavior` (`NONLETHAL` or `PAUSE`), a private
`reason`, and a future `expires_seconds` on this run's clock. Optional `until_scene_id`
names an unfinished authored scene and ends protection as soon as that scene completes.
A missed scene leaves the hard time limit in effect. Use `tabletop.protection.cancel` with
`entity_id` and the current `expected_revision` to remove a rule. Both commands increment the
revision and return the original receipt on an exact idempotent retry.

`NONLETHAL` lets a qualifying hit land with enough damage to leave 1 HP. Characters perceive
the ordinary attack or spell effect. `PAUSE` declines the qualifying action, consumes no mana
or action time, and pauses automatic time and autonomous characters. The submitting client gets
an unsuccessful action receipt and nearby characters get no sensory event. The private world
projection records the reason and links any intervention to its event. Once the operator has
resolved the conflict, use the normal clock configuration to resume with the current epoch.
After rewinding to a checkpoint before a character's death, set the rule on the successor
before resuming. The archived timeline keeps its original outcome.

### Campaign operator tools

Use `GET /api/v2/worlds/{world_id}/branches/{branch_id}/operator/tools` for the tool names,
parameter schemas, and run or body requirements allowed by your world grant. The inventory marks
which services are available in the current storage mode. The same contracts govern programmatic
operator calls. The [tool inventory](verification/section-l/tool-inventory.md) maps these tools to
the ordinary DM workflows.

Send `POST` to that path with `/{tool_name}` appended. A call includes an `idempotency_key`
and `parameters`. Typed command tools also need `run_id`, and controlled-body tools need
`body_id`. The server binds the authenticated actor and world. Checkpoint and revision tools
use their own stable request IDs inside `parameters`. Continue to address the original source
branch for revision status and resume.

Command receipts report `status`, the committed `event_id`, and the resulting `state_hash`.
A branch service can return HTTP 202 with `PENDING` while its existing checkpoint or revision
boundary drains. Read `checkpoint.status` or repeat `revision.activate` with the same request
ID. Use `checkpoint.list` with an optional exact `label` to locate a retained cut and
`checkpoint.inspect` to verify it. Use `world.inspect` to check current facts and
`event.inspect` with an event ID in the requested branch to examine the recorded cause.

### Campaign operator principal

A world manager can read `GET /api/v2/worlds/{world_id}/operator/principal` for the world,
service actor ID, and current grant. A world administrator uses `PUT` on the same route with
`{"enabled": true}` to grant ordinary management. Set `"allow_revision": true` explicitly to
include checkpoint, timeline, correction and resurrection tools. Send `{"enabled": false}` to
revoke the service actor's world capabilities. Each world has its own actor ID. An authenticated
human still uses their own actor for the public campaign tool calls.

The service uses the fixed grants listed in the [operator grant inventory](verification/section-l/principal-grant.md).
Models supply tool selections and parameters through the operator service. The server authenticates
and binds the service actor to its world before executing the same command adapters.

### Durable campaign operator tasks

With PostgreSQL migrations through 035 applied and the world's operator principal enabled, submit
`POST /api/v2/worlds/{world_id}/operator/tasks` as a world manager. Provide an `instruction`,
an `idempotency_key`, the active canonical `branch_id` and `run_id`, and up to 32 typed
`steps`. Each step names an inventory `tool` and supplies `parameters` and, where required,
`body_id`. An optional `depends_on` list holds up to sixteen existing task IDs in the same world.
An optional `outcome` uses the `world.verify` request shape. The worker checks it on the active
timeline as the final step.
Use the same request body and key to recover the existing task.

The worker advances the active branch and run after a revision activation. Steps default to
`"branch": "ACTIVE"`. Use `"branch": "ORIGINAL"` when a later revision status or resume
tool still needs the source branch. Queue jobs retain their completed receipts through restart
or an explicit retry.

Read the collection or `/{task_id}` under the same path to inspect progress, verified receipts,
and the current failure code. Use `POST /{task_id}/cancel` to stop future steps. A step already
leased may finish and record its effect. Use `POST /{task_id}/retry` to continue a failed or
blocked task at its first unfinished step. The runner command is `python main.py operator-runner`.
When a body is still finishing a timed action, the worker waits and retries the same typed step.
The task retains verified receipts and reports `action_wait_limit` if the wait is exhausted.

A typed or generated plan may use `task.delegate` with an `instruction` and up to eight typed
`steps` in its `parameters`. The child runs under the same world grant and fixed branch/run.
Children may execute ordinary world tools in that scope. Nested delegation and checkpoint or
revision tools are rejected. The parent waits for the child and records its durable receipt.
The child appears in task status with `parent_task_id` and `delegated_step`. Cancelling the
parent cancels its unstarted child. If the child is blocked, fix the cause and retry the parent
and child through their normal task endpoints.

### Natural-language operator instructions

Submit the same durable task request with `steps` omitted to have the configured operator
model propose a plan. The runner validates its tools against the current grant and persists the
plan and required outcome before execution. Set `outcome` to the conditions you want the worker
to verify. For a standalone instruction such as “Create three rival factions,” the worker can derive
the required count and record the starting factions itself. It requires the new factions to be
distinct, mutually rival, and the only additions to the starting roster. “Run until the Courier
reaches the Capital Gate” can resolve a unique named body and an authored zone or `LANDMARK` entity.
“Return before the raid, keep the Ferryman alive, continue” can resolve a named body, a labelled
checkpoint and a completed story scene. The worker checks the restored timeline, active protection,
and continued story. A saved plan and outcome survive worker restart. Task status shows the step
and outcome receipts.

A materially ambiguous request returns `progress.question` with status `BLOCKED`. The world
manager sends `POST /{task_id}/clarification` under the same operator task path with
`expected_revision` from the task and an `answer`. That answer becomes part of the durable
instruction record. When the worker reports `outcome_required`, include the typed `outcome` in
the clarification. Unfinished plans saved before the outcome requirement also ask for conditions
before continuing and retain their earlier verified receipts. Instructions originate with the
authenticated manager. Character speech continues through the ordinary game and perception APIs.

Set `TTDM_OPERATOR_MODE=openai-compatible` on the operator worker and supply the endpoint and
model described in [Operations](OPERATIONS.md#campaign-dm-model). Typed tasks can run with the
model off. A transient provider error or malformed plan can requeue the task for up to two
fresh attempts. Private progress reports `planning_issue` and `planning_retries`. Every retry
checks the active timeline and remaining run budget. An exhausted task or a disallowed tool
blocks with a stable cause in its private status.
Start a natural-language instruction with `Read-only:` to limit both planning and validation
to inspection and verification tools. This also applies to any automatic planning retries.

Generated plans can replace their unfinished steps after an unavailable party contact or
protection target, or a failed quest-status check. The
operator task retains earlier receipts and the original outcome. Its private progress includes
the superseded plan and the reason for replacing it. These retries use current world facts and
the existing run budget. If the remaining steps cannot satisfy the original goal, the task can
ask the manager for clarification.

Start the instruction with `Quest route:` and supply one typed `QUEST_STATUS` condition of
`READY` to choose among authored movement approaches for a quest owned by a body the AI DM
controls. The model receives option labels and returns a choice.
The worker supplies the typed movements and verifies the original readiness goal. This route
picker can traverse the current zone and elevation. If a movement becomes blocked, the worker
refreshes the choices from the current world. If a replacement has no reachable movement
approach that fits the instruction, it can ask the manager for a route or controlled body.
Use an ordinary instruction when the AI DM needs to perform other kinds of work alongside the
quest.

### Authoritative operator goals

Use `world.verify` in a task or call it through the operator tool API. Send one or more
`conditions` with kinds `FACTION_RIVALRY`, `CLOCK_ARRIVAL`, `BODY_ALIVE`, `BODY_PROTECTED`,
`CLOCK_RUNNING`, `STORY_STAGE`, `QUEST_STATUS`, `PARTY_INVITATION`, or `RESTORED_CHECKPOINT`.
A quest check takes `quest_id` and the required `status`. An invitation check takes `party_id`
and eligible `invitee_ids`. An invitation must be pending or accepted for one of those bodies.
A restoration check takes `checkpoint_id`
and an optional `source_branch_id`. It uses the active branch's activation event under timeline
authority. A protection check requires a live rule covering all damage sources. The receipt
includes the snapshot hash, simulated seconds and each observed value. `wait_until_seconds` keeps
an unmet check pending while the active clock runs before that boundary. An arrival check with no
deadline waits while the clock runs toward the exact target. A stopped clock or elapsed deadline
reports the unmet conditions. Tasks preserve the failed step number and last receipt for retry.

To run until a destination, use `tabletop.clock.configure` with `paused: false`,
`seconds_per_tick` of at most 60, and `until_arrival` with `entity_id`, `zone_id`, and optional
`point` containing `x`, `y`, and optional `z`. Use the same target for a `CLOCK_ARRIVAL` check.
The clock records `arrived_at` and pauses at the first matching simulated second.

### World-scoped reads

World records report `canonical_branch_id` and `continuation_epoch`. The current live run
belongs to that canonical branch. Creating an evaluation trial leaves these fields unchanged.

`GET /worlds/{world_id}/viewpoints` returns the authorized `items` and a fresh `timeline` with
`branch_id`, `continuation_epoch` and the unfinished live `run` summary, if one exists. The console
uses this scope for scene and controller calls. A new timeline invalidates old command cursors
and starts its own projection version sequence.

Every world-scoped route requires `ADMIN`, or a `DM` or `PLAYER` grant **for that world**. Roles
are never unioned across worlds, so a Player in one world reads nothing of another. Collection
routes (`/api/v2/worlds`, `/api/v2/runs`, `/api/v2/branches`, `/api/v2/snapshots`,
`/api/v2/events`) return only the caller's worlds rather than failing, so a world the caller
cannot read is invisible instead of merely unreadable.

`GET` and `POST /api/v2/actors` require `ADMIN`: an actor carries world capabilities, so minting
one is minting authority.

### Product roles and simulation capabilities

Product roles never *are* kernel capabilities; they are translated into explicit world grants by
`identity.repository.kernel_authority`, which is the single source of truth for both the durable
`sim.actor_capabilities` rows and the in-process authority table.

| Product role | Actor role | Capabilities |
| --- | --- | --- |
| `ADMIN` (global, every world) | `ADMIN` | world read, propose, commit, entity create/control, read secret, faction, divine, branch, evaluate, promote, mind read/write |
| `DM` (per world) | `GM` | the administrator set without `metric.evaluate` and `canonical.promote` |
| `PLAYER` (per world) | `PLAYER` | `world.read`, `action.propose`, `action.commit` |

A Player may therefore speak and act at the table, but holds no `entity.control`, so they can only
act through entities explicitly granted to their actor, and they can never read hidden state,
branch a run, or promote a trial. Granting or revoking a role re-provisions that actor's authority
for the caller's next sign-in.

## Persona and cognition workflow

Persona routes support list/create/generate, immutable version inspection, compilation, and
prompt assembly:

```text
/api/v2/personas
/api/v2/personas/generate
/api/v2/personas/{persona_id}
/api/v2/personas/{persona_id}/versions
/api/v2/personas/{persona_id}/compile
/api/v2/personas/{persona_id}/prompt
```

Generation records schema, generator, ruleset, seed, fixed values, and per-field provenance. A
compiled profile exposes policy weights and starting state without dumping the full schema into a
model prompt.

Cognition routes:

```text
POST /api/v2/cognition/decide
POST /api/v2/events/{event_id}/observe
GET  /api/v2/entities/{entity_id}/mind
POST /api/v2/entities/{entity_id}/relationships
GET  /api/v2/entities/{entity_id}/runtime
PUT  /api/v2/entities/{entity_id}/runtime
```

Observations must derive from visible canonical/trial events. Relationship changes require a
same-world, same-branch source event. A decision returns a trace and proposal; it does not mutate
world state until the proposal enters `/commands`.

For controlled relationship updates, omit `event_type` to derive `conversation` from heard speech
by the target or `attacked` from a perceived damaging attack by that target against the observer.
If supplied, `event_type` must match this fixed classification. Frozen physical grants and masks
govern eligibility; raw event ACLs and caller-authored observation overrides cannot invent evidence.
Unsupported promise/rescue/humiliation classifications are rejected. Only explicit world-scoped
`mind.write.all` callers retain authored subjective overrides with custom deltas/modifiers. Exact
historical retries return their original record without resetting later relationship changes.
Durable updates load current vectors from storage and retain compare-and-set conflict checks.

Mind inspection applies the same server-side world and actor checks in reference and durable
storage. It requires the entity's controller or a world-scoped `mind.read.all`/`mind.write.all`
capability. A browser-supplied actor ID cannot borrow another actor's access.

## Character knowledge

`GET /api/v2/worlds/{world_id}/branches/{branch_id}/entities/{entity_id}/knowledge` accepts
`query` (at most 400 characters), `limit` (1–20, default 5) and optional `run_id`. It uses the same
authorized trusted context as `/context`, returns `Cache-Control: no-store`, and labels retrieved
items as subjective testimony, experience or recollection rather than canonical truth. Source
card edits do not alter the character's pinned starting claims until an explicit authorized rebind.

Retrieval searches only this body's validated same-branch physical experience and adopted starting
claims. Facts older than the recent 80-observation window remain searchable; arbitrary stored
memory summaries, hidden masks, operator notes, other worlds and other branches never supply text.
Public world lore and a matching global/vector search result do not establish character knowledge.
Reference and durable readers with broad scene inspection but no body control or `mind.read.all`
receive no private experience, memories, card identity or learned lore for another body.

Context reads, retrieval and autonomous proposals share a sensory projection barrier. A pending
source returns the existing `character_context_pending` response (409); retry after the projector
catches up. Retrying the original command can recover reference projection without another event.
The kernel suppresses physical emission and audience resolution for operator/director, evaluation,
checkpoint, correction and protection tags. Such records remain operator audit data.

Context version 1.4, proposal policy 1.4 and dialogue prompt 1.1 record these inputs. Generated
dialogue can retrieve older relevant testimony and cites its original source events in its private
receipt. Model requests contain fiction-only recollection references, never source IDs, controller
metadata or card hashes. Existing immutable proposal receipts retain their original inputs/results.
This boundary does not implement a revised canonical continuation; complete rewind remains section I.

## Population workflow

1. Generate a pool for an explicit world and branch.
2. Check cohort feasibility before a required-strata run.
3. Sample with fixed seeds and record weights/strata.
4. Materialize selected people.
5. Activate only people entering the relevance window.
6. Deactivate to a compressed persistent state when they leave it.

Routes are grouped below `/api/v2/populations`, including `definitions`, `generate`, `sample`,
`cohorts/feasibility`, `materialize`, member activation/deactivation, and transition history.
Lifecycle writes cannot retarget a pool to the currently selected UI world.

## Scenario, run, and calibration workflow

Scenario definitions are immutable `(scenario_id, version)` records. A run chooses an explicit
version or the greatest semantic version, snapshots the base world, creates isolated trial
branches, samples the cohort, executes trials, applies versioned verifiers, and aggregates facts.
Scenario Lab pins the selected ID and version together. Each live report must match both.
The offline onboarding preview is available only when loading the registry in demo mode.

In **Scenario Lab**, choose the scenario and version, cohort size and seeds. Select
**Run scenario**. If the registry advertises `queue_available`, the console sends
`queue: true` and the selected version. The server returns HTTP 202 with a job.
Check its status even after a successful submission. The tab remembers the job ID
across reloads and polls the job endpoint until the attempt stops. **Stop** cancels
waiting work immediately and requests cancellation of running work at a safe boundary.
**Retry** starts a fresh attempt of the pinned request after failure or cancellation.
There are at most three attempts, including the initial run. Repeating the same launch
returns the same job. Changing the selected version clears the previous report.

Without the queue flag the API executes inline for compatibility. Inline success returns
HTTP 201. Inline execution failure returns HTTP 400 with `scenario_failed` and a
sanitized job. Queued execution failures appear on the job as `FAILED`. A queued retry
returns HTTP 202 with the updated job. Queueing requires both PostgreSQL and Redis.

```text
GET/POST /api/v2/scenarios
POST     /api/v2/scenarios/{scenario_id}/run
GET      /api/v2/jobs
GET      /api/v2/jobs/{job_id}
POST     /api/v2/jobs/{job_id}/cancel
POST     /api/v2/jobs/{job_id}/retry
GET      /api/v2/trials/{trial_id}
GET      /api/v2/reports
GET      /api/v2/reports/{report_id}
POST     /api/v2/trials/compare
```

Registering a calibrated version requires three calls.

1. `POST /api/v2/calibration/compare` creates a proposal from synthetic metrics and versioned
   evidence.
2. `POST /api/v2/calibration/{report_id}/review` records `APPROVED` or `REJECTED`.
3. `POST /api/v2/calibration/{report_id}/promote` registers an approved immutable version.

Promotion does not silently reassign any live entity runtime.

## Telemetry and privacy

Telemetry is disabled by default. Settings and capture routes live below `/api/v2/telemetry`.
Capture requires opt-in and a consent version. Sensitive keys are redacted. Export, import,
selective deletion, and retention purge are explicit operations. No external telemetry sink is
configured by this repository.

## Persona purpose

`POST /api/v2/personas` and `POST /api/v2/personas/generate` accept an optional `purpose`:
`CHARACTER` or `SIMULATED_PLAYTESTER` (the default for new identities). Manual successor creation
inherits the existing persona or parent version's purpose when omitted and rejects an explicit
purpose change; use a new identity for a different purpose. For example, generate an identity with
`{"seed": 31, "purpose": "CHARACTER", "fixed": {"risk_tolerance": "LOW"}}`.
Blueprint/detail/version and compile responses include the purpose. Invalid values return `400`
before saving a persona. Compile and prompt routes derive purpose from the stored blueprint;
they do not accept a purpose override. The existing Persona Studio generation form uses the
playtester default; explicit character-purpose selection is currently available through the API.

Character compilation includes core/world traits and excludes player/interface dimensions from
both deep traits and requested prompt traits. It seeds no onboarding goals, GM relationship,
interface capability, or evaluation retrieval filter. Playtester compilation retains existing
evaluation behavior. Purpose does not confer authority, bind a persona to a body, or validate
caller-supplied situation text; those are separate campaign knowledge/control requirements.

## Character context and evaluation boundary

`GET /api/v2/player/characters/{character_id}/history` returns immutable authored-card revisions
for the owner or an administrator. Each has `revision_id`, `revision_number`, `recorded_at`, the
authored `content`, and its existing deterministic `card_version`. Wounds, status, controller/body
association, and timestamps do not create card revisions. Deleting an unbound saved card also
deletes its private authored history; bound history is retained and the card can instead be retired.

An initial Player roster assignment automatically creates a character binding after the existing
typed body-spawn path. Existing bindings survive roster retries and card edits. Old installations
retain their current cards as revision 1; retrying a roster assignment initializes a missing binding.

```text
GET  /api/v2/worlds/{world}/branches/{branch}/entities/{body}/character-binding?run_id={run}
POST /api/v2/worlds/{world}/branches/{branch}/entities/{body}/character-binding
```

The POST body contains `character_id`, `run_id`, `card_revision_id`, optional `persona_version_id`,
and `replaces_binding_id` (null only for the first binding). The selected card must already be
associated with that world/body. The caller needs body control and `entity.act`, or world-scoped
`mind.write.all`, plus canonical commit/trial proposal authority. Selecting a persona never grants
control. Only `CHARACTER` profiles are accepted. Omitting a persona selects a deterministic
card-seeded baseline; it is not semantic backstory inference or human-history imitation.

Bindings pin the exact compiled persona version/compiler and an immutable card revision, with
composite world/branch/run/body/mind lineage. Replacement uses compare-and-swap: a stale parent
fails; an identical retry returns the original binding without making an old binding current.
Concurrent replacements serialize, and a failed first binding rolls back neutral-mind creation.
Existing memories, beliefs, relationships, goals, and runtime assignments are preserved. Binding
is private controller configuration; it emits no sensory event and changes no canonical projection.
These operations do not make the existing roster/spawn operation atomic (checklist A2).

`GET /api/v2/worlds/{world_id}/branches/{branch_id}/entities/{entity_id}/context` uses the same
world/viewpoint authorization as the perceived scene. It returns a versioned evidence hash,
projection version, and a model-facing `situation`. Frozen event-time grants and source events
must match the observer/world/branch; operator-tagged events, unbacked beliefs, and memory-summary
overrides cannot add facts. The model-facing situation excludes controller, ledger, and timeline
metadata. Context version `character-context-1.8.1` includes the pinned self-authored identity only
when the caller controls the body or holds `mind.read.all`; broad scene inspection alone does not
grant private identity access. `binding` is operational response metadata outside `situation`.
The situation's `identity` contains fiction and explicitly labeled `starting_knowledge_claims`;
authored claims are not added to observations, beliefs, memories, or canonical truth. Other bodies'
secrets, binding IDs, account/control settings, and persona/compiler IDs never enter that fiction.
Specify `?run_id={run}` when reading a non-default run; multiple live runs require explicit selection.
This endpoint is read-only. `action_candidates` can include cardinal movement, dialogue, combat,
guard, registered spells, and relevant party actions. Each candidate depends on the current body,
visible situation and scoped authority. Inspect-only viewpoints return no executable choices.
The current `action_catalog_version` is `tabletop-character-actions-1.7.1`. Candidates carry typed
command parameters outside `situation`, and their action labels contain fiction only.

These choices are attempts, not guaranteed outcomes. The provider never reads hidden obstacles
or hidden entities to remove choices; otherwise the catalog itself would reveal unknown facts.
The kernel must revalidate authority, lineage, and rules on submission. No model or read request
commits an action. Durable reads hydrate fresh canonical and subjective projections. The context
read itself does not wait for
dependent observations; trusted proposal generation and the runner enforce that barrier before
choosing an action.

`POST /api/v2/cognition/decide` accepts caller-authored situations/actions only for privileged
`SIMULATED_PLAYTESTER` evaluation (administrator session or automation boundary, still subject to
world/body checks). Its response identifies `mode: EVALUATION` and `committed: false`.
Other browser accounts and `CHARACTER` personas receive `403`. Trusted character proposals
use the server-owned binding and context; the evaluation request cannot invent a binding by
choosing a persona ID. Binding alone does not enable live decisions. Human Game Console commands
continue through their existing kernel path.

### Trusted character proposals

`POST /api/v2/worlds/{world}/branches/{branch}/entities/{body}/character-proposals`
accepts only `{"run_id": "{run}", "idempotency_key": "logical-decision-key"}`. Unknown fields,
including situations, actions, personas, runtime configuration, and seeds, are rejected.
The caller must control this body and hold its world-scoped movement/proposal capabilities,
including commit authority on a canonical branch. DM inspection authority alone is insufficient.
New decisions require an active run and an exact version-pinned CHARACTER binding.

The server assembles the same trusted context as the context read, then uses the pinned compiled
persona and perceived action catalog with local deterministic utility policy. Human profiles guide
choices; an explicitly configured provider can express selected speech in free form. This does not
add a narrative planner or full tactical planning.
Before generation, every sensory event with a frozen grant for this body must have its dependent
observation persisted. Otherwise the response is `409 character_context_pending`; retry the same
key after projection catches up. Operator records are outside this barrier and character fiction.

The response contains `authorship: CHARACTER_POLICY`, `execution_mode: PROPOSAL_ONLY`,
`committed: false`, pinned binding metadata, evidence hash, versions, server-derived seed,
and `outcome.proposal`. Operational provenance is outside the model-facing situation. Receipts
contain no context/backstory copy. This is policy-generated evidence, never human preference data.
The same world/branch/run/body/actor/key returns the original receipt, even after world changes,
rebinding, or a durable restart; current body control/capabilities are checked again before retry.
Use a new key for a new decision.

Migration 006 stores each immutable private receipt and decision trace atomically. Requests serialize
on the authorized run and branch; a request-local durable snapshot avoids stale worker caches.
Reference mode serializes proposal reads against command publication. A receipt does not grant
permission to execute later. Submit `outcome.proposal` through `POST /api/v2/commands` to request
normal kernel revalidation and idempotent execution. The proposal endpoint never advances time,
changes runtime assignments, or automatically submits a command. The separate controller/runner
workflow below adds exclusive epochs and bounded scheduling. See the current
[speech and combat choice profiles](#speech-and-combat-choice-profiles) for evidence used by stand-ins.

## Controller handoff and runner

`GET /api/v2/worlds/{world}/branches/{branch}/entities/{body}/control/recap?run_id={run}`
returns `{available, entries}` for the authorized character. Entries are the latest 12 narrated
experiences from the last autonomous window. An active window ends at the read's locked boundary.
A takeover closes the window at its own revision. Historical handoffs without recorded boundaries
return `available: false`. Entries carry their own frozen observation sources.
If observations in that window are still projecting, the route returns
`409 character_context_pending`. Retry after projection catches up.

For `POST /api/v2/commands`, the server derives the private ledger origin from the authenticated
input path and registered command. Direct human body actions use `HUMAN_INPUT`. Submitted
advice uses `POLICY_ADVICE`. Management commands and operator automation use `OPERATOR`.
The runner marks an autonomous action for a human-controlled player body `STAND_IN`. Other autonomous
bodies use `NPC_POLICY` or `NPC_MODEL` according to the recorded decision. `DIRECTOR` is reserved
for typed story direction and has no current command route. The current controller and world grant
still govern whether a command can commit. The origin stays private and only accepted manual
choices are eligible for the existing human preference profiles.

`GET /api/v2/worlds/{world}/branches/{branch}/entities/{body}/control?run_id={run}` reads private
controller status for the body owner or a world-scoped `mind.write.all` operator. An unconfigured
body returns `control: null`; use expected epoch zero for its first handoff.

This example posts an AUTONOMOUS handoff to the same path. A HUMAN handoff can also
include the optional `disconnect_after_seconds` setting described below.

```json
{
  "run_id": "UUID",
  "expected_epoch": 0,
  "mode": "AUTONOMOUS",
  "idempotency_key": "one-logical-handoff",
  "max_steps": 20,
  "interval_ms": 1000
}
```

Modes are HUMAN, AUTONOMOUS, and PAUSED. Handoffs are restricted to canonical LIVE runs. The owner
or authorized operator must hold execution capabilities before enabling autonomy. The action
budget is 1–1,000 and interval is 100–60,000 ms. Each handoff increments the exclusive controller
epoch; a stale expected epoch returns `409 controller_changed`. Retry an uncertain operation with
its original key. The browser rereads current control so an old receipt cannot overwrite later state.

The body retains its human owner, persona, pinned card, and mind. A separate AGENT receives minimal
world capabilities and entity-scoped private context/command grants. Its proposals and ledger rows
carry CHARACTER_POLICY authorship, controller epoch, step, and decision-trace/pinned-identity
attribution. They are not human preference evidence. Handoffs have private append-only receipts,
never emit sensory events, and do not change the character context hash.

Every new managed command must carry the epoch observed by its controller. The typed console
adapter sends `control_epoch`; autonomous commands also carry `control_step`. The server never
upgrades a delayed command by stamping a fresh epoch. Unmanaged legacy bodies retain their
existing behavior. Kernel fencing occurs inside the same branch/state lock as canonical mutation.
Old controllers cannot act after takeover; committed retries cannot advance the world or step twice.

`python main.py runner` processes due autonomous controllers using trusted pinned context and
local utility candidates and optional configured speech generation, then submits through the kernel.
No browser cookie is used. Canonical commit and budget advance share one database transaction.
Epoch/step proposal keys survive crashes and concurrent workers. Observations still flow through
the frozen perception outbox, and the next decision waits for them. If a physical handler rejects
a proposal against a newer branch revision, the runner rebuilds context and chooses again for
the same step. The private controller status shows `action_invalidated`. The runner permits
up to three retries within the step's failure count. The attempt is included in the proposal
key and checked by the kernel. Other action failures pause with `action_failed`. Pending
observations defer every 250 ms and pause after 40 unsuccessful checks. A successful action
clears the failure count. The action budget pauses with `step_limit`. Resume a paused body with
a new handoff key and the current epoch.

The autonomous runner can start a recovery plan when a capable character is critically wounded,
perceives an adjacent attacker, and has a valid self-heal available. It takes one step away,
rebuilds context, and uses MEND when the threat is no longer adjacent and healing is still urgent.
If conditions change, the runner reassesses and returns to ordinary choices. The private receipt
records the goal, bodily needs, completed step count, and preceding command. Completion and
interruption both start a two-decision cooldown in that controller epoch.

The Game Console exposes Let character act, Pause autonomy, Take control, and an action limit.
It polls status, refreshes the authorized scene on progress, and disables human submission until
takeover. Saved mode survives browser closure and process restart. By default a disconnected
player retains manual control. An owner can opt in with `disconnect_after_seconds` set to 15–600
on a `HUMAN` handoff, or pass `null` to disable it. Omitting the field retains the saved policy.
`POST /control/presence` accepts `{run_id, expected_epoch}` and refreshes the deadline for the
authenticated current player. The console renews it while playing that body.

An expired deadline starts bounded autonomy using the same dedicated executor. Timeout changes
the epoch, and the returning browser shows **Take control**. A reconnect before a timeout handoff
can renew the current epoch. A paused campaign stops autonomous action commits. Controller retry
and due times use operational wall time. The [world clock](#world-time-and-offscreen-activities)
advances simulated time and offscreen work independently of connected browsers.

Runtime GET reads durable assignments fresh and adds controller metadata for managed bodies.
Handoff atomically selects HUMAN or UTILITY while preserving runtime configuration. Legacy runtime
PUT cannot bypass explicit handoff for a managed body.

### Bounded character recovery

Autonomous decision policy `character-proposal-policy-1.5.0` checks the body's recent committed
actions in the current controller epoch. After four alternating visits to the same two cells in
one zone, it skips another step into that cycle. After three zero-damage strikes against the
same perceived threat, it skips that melee target for the next choice. After four witnessed
speech events in a same-run causal chain, it skips a fifth reply. A new chain can start from a
later independent line.

The decision engine scores the remaining choices with the same persona, history, and active
plan. Authorized private proposal receipts include `recovery.reasons` and
`recovery.skipped_actions`. If the plan has no eligible recovery, controller inspection reports
`PAUSED` and one of `no_movement_progress`, `repeated_ineffective_attack`, or `conversation_loop`
in `control.last_error`. A normal explicit handoff starts a new recovery window.

## Movement behavior profiles

`GET /api/v2/worlds/{world}/branches/{branch}/entities/{body}/behavior-profile?run_id={run}`
is a private, read-only, no-store inspection for the body controller or a world-scoped mind reader.
It returns a content-addressed `profile_id`, policy version, exact player/character/binding scope,
matching source-event IDs, sample count, confidence, direction scores and reviewable contradictions.
Generated proposal receipts freeze this same profile under `behavior`; an exact proposal retry
returns its original profile even after further human actions. Profile metadata never enters
character-context `situation`, speech, memories or sensory events.

Migration 008 stores only new accepted, untraced HUMAN_INPUT cardinal movement in canonical LIVE
runs, through the bound body's human owner. Server-derived `input_origin` distinguishes manual
input, submitted policy advice, and operator automation independently from controller authority.
Client origin labels cannot authorize training. Historical commands remain UNSPECIFIED and are
not backfilled as human evidence. Direct kernel callers must explicitly supply trusted input origin.

The kernel captures its locked pre-command perceived spatial features, offered movement attempts,
chosen direction and binding. Evidence insertion shares the command/event/outbox transaction.
Rollback and duplicate submissions cannot create partial or repeated preference evidence. Neither
hidden obstacles nor other characters' secrets are used to filter or score options.
If subjective observations are pending during a human command, it can still commit and record
physical movement evidence. Speech and combat choice evidence require the complete context.
Character policy proposals wait for the pending observations.

The current policy compares the latest 256 samples in this exact world/branch/run/body/player/
character. It matches perceived zone, injury, company count, relative quadrants and distance buckets.
Confidence is `matching_samples / (matching_samples + 3)`. Comparable demonstrated direction
frequencies guide movement; current persona curiosity/risk weights supply approach/avoid behavior,
with fallback influence reduced as comparable human evidence gains confidence.
The pinned card's backstory, motives and values also supply a bounded English tendency vocabulary:
cautious/caution/careful/avoid/survive/survival versus curious/curiosity/explore/exploration/discover/
discovery/sociable. This is explicit rule-based inference, not general semantic understanding.
Card secrets and starting lore do not become behavioral instructions. Repeated opposing human
movement creates a private conflict notice for card/history review. All four actions remain typed
attempts; every chosen action still passes the kernel's current authorization and collision checks.

Other branches, runs, players, bodies and characters are excluded. Full rewind/promotion evidence
restoration, negative/rejected-choice learning, unrestricted dialogue, relationships, tactical plans and broad
backstory interpretation remain checklist work. No new provider credential is required.

## Speech and combat choice profiles

The trusted catalog adds fact-free GREET, ASK, DEESCALATE and ASSERT templates at WHISPER, NORMAL,
LOUD or SHOUT volume when a perceived conversational turn or attack has not yet been answered.
After the character replies, it cannot answer itself indefinitely. This is intent/volume selection,
not free-form dialogue generation or verbatim imitation. The default language is common.

A validated observation of an attack against this body identifies known threats. Only currently
visible, apparently capable threats within one grid step become basic melee candidates (up to
eight). Four movement attempts remain available for advance, maneuver or withdrawal; the normal
kernel checks reach, health, authority and current controller epoch on submission. Hidden armor,
unseen targets and private state never rank candidates. No spell or damage build is inferred.
Known threats currently persist while visible/capable; richer ceasefire/relationship/goal policies
remain planned. Normal dialogue or mere presence does not authorize an autonomous attack.

`GET /api/v2/worlds/{world}/branches/{branch}/entities/{body}/choice-profile?run_id={run}` is a
private no-store inspection with the same body/mind authorization as behavior-profile. It returns
version `speech-combat-behavior-1.4.0`, confidence, matching source IDs, per-candidate scores and
conflicts. Receipts freeze this profile separately under `choices`; legacy `behavior` hashes and
receipts stay readable. Speech/combat matching includes perceived layout, injury, company, threat
count and conversation readiness. Calm movement keeps its existing policy; active conversation
combat, and assistance choices use contextual choice scores instead of unrelated calm-direction
habits. Assistance contexts must offer the same kinds of healing, including self-healing when
available. The catalog offers help only to visible, wounded recipients in MEND range who
previously healed this character and whom the character has not observed attacking them.
It considers up to two recipients, nearest first.
The private `action_sample_counts` field shows how often each kind of action was available in a
comparable example. Repeatedly passing on an available action lowers its score. Actions absent
from the examples retain their pinned fallback scores.

Migration 020 records contextual help options alongside the chosen human action. The profile
uses only the selected world, branch, live run, player, character and body. Archived, trial,
superseded or sibling timelines keep their own history. A profile rebuilt on a new branch or run
starts with that timeline's own examples.

Migration 009 records new accepted human replies, known-threat basic attacks and contextual
movement choices atomically with their canonical source event. Speech preferences store only
classified intent and volume, never utterance text or claims. An explicit bounded English classifier
recognizes greeting/question/de-escalation/assertion cues. Compiled risk/conflict/social/directness
traits and pinned peaceful/aggressive card tendencies provide fallbacks; repeated demonstrated
choices gain influence with confidence. These are reproducible rules, not general language
understanding. Historical unknown/pre-catalog context is not reconstructed or backfilled.

Combat commands now emit physical sight/sound observations. Event-time subject visibility masks
participant IDs; hit/damage require inspected sight of both participants. Sound-only witnesses
receive an anonymous disturbance, including behind walls or when participants are invisible.
Character context validates their frozen grants before using them. Eligible observations follow
canonical source-event order before taking the bounded window, even when timestamps tie.
Operator/profile/handoff metadata is kept
outside sensory fiction, character prompts and speech. Full tactical plans, learned arbitrary
phrasing, spell selection, narrative planning and complete timeline restoration remain open.

## Model-assisted character decisions

Character advice and the unattended runner can consult an operator-configured OpenAI-compatible
provider when the local policy has closely scored choices. The provider receives the body's
scoped fiction and eligible action names. Targeted choices use the same anonymous references
as the bodies in the scene. The provider selects a name. The kernel receives the
corresponding typed proposal with parameters built by TableTop DM. A clear local choice or active
plan step can proceed directly. Configure the provider in [Operations](OPERATIONS.md#optional-decision-model).

The privileged evaluation route uses the configured provider when its runtime kind matches an
explicit `LOCAL_LLM` or `HOSTED_LLM` assignment. A decision receipt records the selected action,
policy and prompt version, model label, request count, and any token usage reported by the endpoint.
An invalid choice, unavailable service, or exceeded request limit falls back to scored utility.
Evaluation and advice return proposals. The live runner submits through ordinary command authority.

## Generated dialogue and tactical choices

An autonomous character can answer its latest permitted speech observation from the current run
when its controller is due. The reply keeps the policy's selected language and volume. An active
plan or stronger tactical choice can take priority. When a reply is selected, the private proposal
receipt records its source observation and due time. The committed `tabletop.dialogue.speak` event
links to the originating utterance and continues its correlation. A character's own committed
speech consumes the pending reply. Workers reconstruct this from stored experience after restart.

Prompt `character-dialogue-1.3.0` supplies an anonymous reference to the exact utterance being
answered. Generated replies cite that experience and use the ordinary speech command and frozen
hearing rules. When generation is unavailable, the local speech choice uses the same reply lineage.

Migration 017 adds private cadence to comparable human speech evidence. At least two matching
replies and a strict majority can establish brief, balanced, or elaborate cadence. The private
choice profile retains the supporting event IDs. A provider receives the cadence category with the
selected intent and volume. Replies outside that cadence use the corresponding local line.

Context `character-context-1.8.1` includes the body's own mana/reach/learned spell IDs and inspected
guard stance. Other bodies' mana/reach/spell knowledge stay hidden. Catalog
`tabletop-character-actions-1.7.1` supports party responses and consensual waypoint travel.
The combat actions include:

- `tabletop.combat.guard` takes `{}`. A capable unguarded body gains two armor against the next
  physical attack; that attempt consumes the guard, including a miss. Guards do not stack.
- `tabletop.combat.attack` takes only `target_id`. Rules `tabletop-action-rules-1.2.0` resolve
  UNARMED/SHORTSWORD (1d6, reach one) or an owned SPEAR (1d8, reach two), ability/training bonuses,
  and poisoned/frightened disadvantage. Legacy unarmed body reach remains supported. A living,
  awake, capable attacker needs a different visible, living target within the same zone/reach.
  Caller bonuses/dice are rejected. Logical action seeds and configured-clock readiness are
  allocated by the kernel; clocked initiative, conditions and death/recovery use the shared policies
  described above. Legacy scoreless bodies retain their explicit flat profile until configured.
  Selling the final equipped weapon copy atomically switches the seller to UNARMED. Legacy
  unavailable equipment keeps scene/context reads available and suppresses impossible melee
  candidates; the attack handler still rejects an unavailable loadout.
- `tabletop.magic.invoke` and `tabletop.magic.cast` take only `spell_id` and `target_id`.
  ARCANE_BOLT costs two mana,
  deals three damage and reaches six grid steps. MEND costs two mana, heals four up to maximum
  health and reaches two steps. Both require a capable caster and current same-zone visible living
  targets; MEND can rescue a 0-HP body and ordinary spells cannot resurrect a dead one. Callers
  cannot supply power, cost, range or extra fields. The caster must have learned the registered
  spell; an explicit empty `known_spells` list permits none. Legacy bodies without that field and
  new cards that omit it retain both starter spells. There is no class/protagonist gate.
- Autonomy offers damaging spells only against perceived attackers, MEND for its own wounds,
  and guard in threat situations. Injury favors healing/withdrawal; range, wounds, demonstrated
  choices and persona/card tendencies influence priority. All execution rechecks live state.

The console accepts `/guard`, `/invoke ARCANE_BOLT|MEND <perceived target name or id>`
and the same `/cast` syntax. Merge and deploy this compiled bundle together with the 2.0.0 API;
the preceding console's arbitrary `/cast` syntax is rejected by the new API. New roster-spawned
bodies validate optional nonnegative `character.sheet.mana` (default zero) and registered
`character.sheet.known_spells` before roster mutation. Later card edits and roster retries do not
refill resources or teach a running body spells. Old committed requests return their original
scoped receipt even if they contain retired parameters; new requests must use contract 2.0.0.
Choice version `speech-combat-behavior-1.1.0` and migration 010 extend guard/spell history while
retaining old 1.0.0 evidence and frozen profiles. Ally strategy, resurrection, broader spell and
loadout systems, ceasefires and full tactical planning remain open.

To generate free-form utterances, set `TTDM_DIALOGUE_MODE=openai-compatible`, explicitly choose
`TTDM_DIALOGUE_BASE_URL` (API base ending in `/v1`) and `TTDM_DIALOGUE_MODEL`, and provide
`TTDM_DIALOGUE_API_KEY` only if that endpoint needs bearer authentication. Defaults are off/blank:
no endpoint, model or key is chosen. Restart API and runner with matching configuration.

The adapter calls `/chat/completions` with bounded messages/output and JSON mode. It accepts only
spoken text and known experience references. Model output cannot choose a command, target,
effect, volume, language, claims or deltas. History/persona first select intent and volume;
generation expresses the choice from sanitized identity, motives, values, authorized experience
and recollections. Private card secrets, hidden world state and account/control/profile/ledger
IDs are excluded. The latest incoming speech reference must support the reply. Explicit
metafiction/UUIDs, repeated utterances, stage directions, extra fields, unknown sources, incomplete
responses and network failures use the bounded template fallback. This is not a semantic proof of
every sentence: generated text remains fallible testimony and creates no automatic belief claims
or canonical facts beyond the act of speaking.

Private receipts add `dialogue.status` (GENERATED/FALLBACK), source-event references, output hash,
configured model and the prompt version used for that reply (currently `character-dialogue-1.3.0`).
Receipts omit the endpoint, key and full prompt. Exact retries after restart return the
frozen receipt without another HTTP call. Synthetic
speech never trains human evidence. Outages do not retry within a decision; request a new key
after recovery for fresh generation. Existing budgets, projection barriers and epoch fences apply.
Generation is serialized within proposal creation and bounded by timeout; slow providers can delay
other work on that branch.

Compatibility settings are `TTDM_DIALOGUE_TOKEN_PARAMETER=max_tokens|max_completion_tokens`,
`TTDM_DIALOGUE_JSON_MODE=0|1`, `TTDM_DIALOGUE_SEND_SEED=0|1`,
`TTDM_DIALOGUE_RUNTIME_KIND=LOCAL_LLM|HOSTED_LLM`, `TTDM_DIALOGUE_TIMEOUT` (0–30 seconds, exclusive
of zero), and `TTDM_DIALOGUE_MAX_TOKENS` (32–1024). Defaults are in [.env.example](../.env.example).
The endpoint must support the selected options; see the [official Chat Completions contract](https://developers.openai.com/api/reference/resources/chat/subresources/completions/methods/create).
Model outputs are not promised bitwise deterministic even with seeds; saved proposals/events retain
the accepted utterance for replay. Spontaneous conversations and narrative/world planning remain open.

## Scoped narration

`POST /api/v2/worlds/{world_id}/branches/{branch_id}/narration` accepts `run_id`, `audience`,
an optional `limit` from 1 to 32 (default 12), and an optional `after_event_id`. With no cursor
the response contains the latest eligible lines in event order. Use `next_after_event_id`
to request later lines from the same scope. A cursor outside that scope returns 404.

| Audience | Authority and source |
| --- | --- |
| `OPERATOR` | World-wide read capability. Renders selected committed movement, speech, strikes, and spells across the requested run. |
| `SPECTATOR` | Requires `observer_entity_id` and access to that body. Renders visual facts from its event-time masked observations. |
| `CHARACTER` | Requires `observer_entity_id` and access to that body. Renders the body's event-time masked experience, including speech it heard. |

Each entry has a stable `narration_id`, `source_event_id`, timestamp, and rendering `version`.
Viewpoint entries include the `source_observation_id`. Speech is quoted as testimony. With
durable asynchronous projection, a witnessed event becomes eligible after its observation is
projected. A late projection can precede a saved cursor. Keep earlier cursors for the same
run and audience. Resume from a still-authorized cursor before the gap and page forward,
deduplicating on `narration_id`. Reading the latest window alone misses a line if 32 newer
lines are already eligible. Without a suitable earlier cursor, use an authorized event history
to investigate the gap. This endpoint alone cannot guarantee complete backfill.

`GET /api/v2/worlds/{world_id}/branches/{branch_id}/narration/{narration_id}` retrieves a
retained entry for the requesting actor under current world and viewpoint permissions. Both
routes use `Cache-Control: no-store`. Narration is derived locally from typed facts and stays
outside canonical commands and character cognition.
If a rewind archives the branch before narration is saved, the POST returns 403.
Operators with current audit access can retrieve their previously retained archived entries by ID.
If a rewind archives the branch during a player GET, the durable lookup hides the old entry.
Narration and character knowledge on the successor use observations retained at the checkpoint.

## World time and offscreen activities

World managers can inspect typed activity rows in the branch clock response. Each row includes
`started_seconds`, `due_seconds`, `updated_seconds`, `progress_seconds`, `entity_id`, `status`,
`reason`, `inputs`, and `outputs`. The clock stores an expected completion second for runnable
work, a null due time during an interruption or cancellation, and the actual finish second
after completion. Inputs and outputs are cumulative for that activity ID. Food is recorded
only when a meal completes. Rest records actual recoveries within the body's limits.

`cause` records why the activity started. When a routine switches from work to a meal,
the meal's cause is `HUNGER` and the suspended work records that cause and its exact simulated
second in `last_interruption`. Work resumes with the same ID and progress. It clears the current
wait reason and keeps the recorded interruption.

When one advance replaces a phase, the clock command result and its restricted event include
that phase's last record in `activity_records`. Earlier records for the same ID describe earlier
cumulative totals. Player scenes still carry the perceived activity summary. Older stored
rows acquire timing and accounting fields as the kernel next updates them. The kernel does not
estimate historical resource transfers.

The durable world runner supplies a lease token to `tabletop.clock.tick`. The assigned executor
can submit a due tick without a token while no worker holds an active lease. A previous token
cannot authorize new work after reassignment, expiry or completion. A committed idempotency key
returns its original receipt. Clock configuration creates or cancels the pending step together
with changes to the clock. Trial clocks stay isolated from the canonical worker.

World time is an integer number of simulated seconds per branch. New worlds have no running
clock. Configure one explicitly, initially paused. Clock state, pending weather and current
activities live in the existing canonical projection: the normal kernel transaction commits
progress, physical effects, receipt, event and outbox together. Clock storage uses existing tables;
the population binding workflow below adds migration 011.

Setup uses the existing authenticated JSON APIs:

1. An administrator creates an actor with `POST /api/v2/actors`: `kind: AGENT`, an explicit
   `world_id`, and only `world.read`, `action.propose`, `action.commit` capabilities. No browser
   account or cookie is reused by the worker. The executor must have these grants in this world.
2. Submit `tabletop.clock.configure` through `POST /api/v2/commands`, with world/branch/run IDs,
   a new `idempotency_key` and these parameters:

   ```json
   {
     "expected_epoch": 0,
     "executor_actor_id": "the-agent-uuid",
     "paused": true,
     "seconds_per_tick": 1,
     "offline_policy": "FREEZE",
     "max_catch_up_ticks": 10,
     "until_seconds": null,
     "wall_time": "current-time-in-UTC-with-offset"
   }
   ```

3. Submit `tabletop.activity.start` with `entity_id`, `kind: WEED` or `REST`, and
   `duration_seconds` (1–86,400; default 3,600). The body must exist and be capable. One current
   activity per body prevents parallel duplicate output. Replacement requires completion/cancel.
4. Optionally submit `tabletop.weather.schedule` with `zone_id`, `due_seconds` and `raining`.
   The zone must exist (`world` is the default zone); past scheduling is rejected. Equal-time
   schedules follow insertion order, with a stable identifier tie-break. `tabletop.weather.cancel`
   takes `schedule_id` while it is pending.
5. Reconfigure using `expected_epoch: 1`, the same executor, current UTC and `paused: false`.
   Every reconfiguration increments the epoch, preserves simulated time/work and resets the next
   operational tick. Optional `until_seconds` stops exactly at a future simulated boundary.
6. Start `uv run tabletop-dm world-runner`; managed Compose startup includes that service.
   It only drives explicitly enabled canonical LIVE clocks. Multiple processes can share the
   assigned executor; the branch lock, epoch/step and one logical retry key commit each step once.

Clock/activity/weather management requires world `entity.control` authority plus normal command
capabilities. Players cannot advance time, schedule rain, or inspect pending offscreen work.
`GET /api/v2/worlds/{world_id}/branches/{branch_id}/clock` returns current clock, activities,
weather and pending weather to authorized world managers from a fresh durable snapshot. It does
not claim worker liveness. All new commands are discoverable in `/api/v2/commands/contracts`.
Whole-branch replay also requires `world.read.all`; a Player world role alone cannot read raw
projections, pending work or clock control metadata through that inspection route.
Clock inspection and replay use fresh durable snapshots and `Cache-Control: no-store`, including
when another worker advanced the branch after this API process started.

In **Clock & activity**, choose **Conversation pacing → Adaptive** or send the boolean
`adaptive: true` with `tabletop.clock.configure`. Send the setting on each configuration,
including pause and resume. The API defaults to fixed speed when omitted. The console
offers adaptive pacing on first configuration and reads the saved mode for existing clocks.
New Last Lantern games enable it when creating the clock.

One operational UTC second makes a tick due. `seconds_per_tick` (1–3,600) controls the
fixed speed or the adaptive quiet speed. During adaptive dialogue the branch advances one
second every four due ticks. A committed `tabletop.dialogue.speak` reserves 2–12 game
seconds of that pace, depending on line length. Only a later end extends the interval.
Active initiative in this run overrides dialogue at one second per tick. Fast ticks stop at
scheduled story openings. A newly offered choice gets up to 12 normal seconds and a final
second before expiry. Neither a choice nor an answer is submitted automatically.

The private clock read can include `conversation_until` (end in world seconds) and
`conversation_ticks` (1–3 earned ticks). Zero values are omitted. They are server-owned.
Delayed ticks during dialogue or initiative discard the backlog. Outside these intervals,
FREEZE discards missed operational ticks, including downtime.
It advances once and schedules the next tick after the supplied current UTC. CATCH_UP processes
missed ticks in order, at most `max_catch_up_ticks` (1–60) per command. Later polls continue
catch-up until a protected boundary. The kernel records wall time separately from simulated time.
Reconfiguration resets that operational boundary, so paused time is not later caught up.

Pause using a new configure command with the current epoch and `paused: true`. A configured clock
pause also suspends unattended character runners without spending their failure budget. The kernel
fences captured character proposals at commit. Worlds without clocks retain their previous behavior.
The typed `WorldClockPaused` rejection is an expected suspension, including pauses during model
generation; it preserves controller mode, step and failure budget so resume needs no new handoff.
Human/operator commands remain explicit instantaneous actions. Action duration, initiative and
scaling character cooldowns with simulated speed remain C3 work. The character observation barrier
continues to apply; clock/configuration events emit no fictional observations.

For deterministic stepping, `tabletop.clock.advance` requires a paused clock, `expected_epoch`,
`expected_seconds` and `to_seconds`; it moves forward at most one simulated day. Clock and weather
boundaries are processed in stable order. Advance is available on isolated trial branches after
explicit configuration for that trial run; the background worker never drives trials.

WEED accrues one abstract `weeded_units` counter per working simulated second on the canonical
body. REST reduces its existing `fatigue` by one per second, capped at zero. Work stops at its
duration. Rain pauses WEED only; incapacity or moving away pauses either activity. Waiting work
resumes when its physical conditions clear. `tabletop.activity.cancel` requires both `entity_id`
and the current `activity_id`, protecting a replacement job from stale cancellation. Current rows
are replaced only by a new authorized start; prior transitions remain in the append-only ledger.
The initial limits are 256 activity bodies and 128 pending weather changes per branch.

Progress depends on elapsed simulated time, never camera visibility. Rain starting and stopping
inside a large advance splits work at those exact boundaries. Returning players receive only an
inspected body's current kind/status/progress and visible work output through the existing scene;
hidden bodies and pending schedules stay hidden. The console renders that activity on entity rows.
Visible-tab polling, reconnect and post-action scene refresh load it across clients.
Operator clock epochs, UTC, executor IDs, schedule and activity IDs, and control metadata stay
outside character fiction.

Offscreen work uses bounded registered jobs. The [population routines](#population-binding-and-npc-routines)
below add lifecycle-aware resident activities, including travel, sleep, meals, and social attendance.
The [campaign checkpoint workflow](CAMPAIGN_CHECKPOINTS.md) covers durable timeline restoration.

## Population binding and NPC routines

Population generation/materialization and the new binding convenience route retain the existing
global-admin gate. Typed population and routine commands require world-scoped `entity.control`,
`action.propose` and canonical commit authority. Players cannot inspect private population state.

1. Configure a branch clock and its explicitly granted AGENT executor using the world-time workflow.
2. Generate a population and materialize the desired members with the existing population routes.
3. Create or choose an existing canonical body using normal entity commands. Set its actual health,
   inventory and location deliberately. Source population finances never replace body resources.
4. Bind once with
   `POST /api/v2/populations/{population_id}/members/{persona_id}/bind`:

   ```json
   {
     "entity_id": "<existing body UUID>",
     "run_id": "<clock's live run UUID>",
     "expected_source_version": 1,
     "idempotency_key": "bind-gardener-1"
   }
   ```

   The server reads the source; the command transaction locks and verifies its version and full
   hash. Population identity is provenance, separate from the body's pinned CHARACTER persona,
   authored card and mind. Bodies and population identities each bind once in a branch. Binding
   is canonical-only; trial snapshots inherit their own branch-local live metadata.
   Consequence promotion can carry live lifecycle changes but cannot create, erase or rebind
   a source identity. Restore a [campaign checkpoint](CAMPAIGN_CHECKPOINTS.md) to continue from
   a recorded earlier embodiment boundary.
5. Submit `tabletop.routine.configure` through `POST /api/v2/commands` with parameters:

   ```json
   {
     "entity_id": "<bound body UUID>",
     "expected_version": 0,
     "enabled": true,
     "work_seconds": 1800,
     "rest_seconds": 600,
     "meal_seconds": 5,
     "fatigue_limit": 3600,
     "hunger_limit": 14400,
     "relevance_radius": 12,
     "relevance_anchors": []
   }
   ```

   Work/rest periods are 60–86400 seconds; meals are 5–3600 seconds. Initial version is zero;
   subsequent configuration requires the current version and deliberately replaces the routine.
   Cancel any manual activity first. Disable the routine before starting/cancelling manual work.
   Up to 32 routines and 256 bound members are supported per branch.
6. Resume the clock and run `world-runner`, or use paused manual clock advances. No browser is
   required. WEED produces one `weeded_units` and one fatigue per working second; REST removes
   one fatigue per second. Hunger grows one per living routine second. EAT consumes exactly one
   `inventory.food` on completion and relieves 14400 hunger. Missing food waits with `NO_FOOD`;
   authorized replenishment resumes the same partial meal. Routines do not create free food or
   import archived finances. Rain, displacement and incapacitation preserve partial work.

`GET /api/v2/worlds/{world_id}/branches/{branch_id}/population` is a fresh, `no-store`, world-manager
inspection of bindings, routines and canonical transitions. Existing population member, counts,
activation/deactivation, bulk activation and transition routes read the canonical bound member.
Bound legacy transitions reject replacement state, use simulated time rather than client
`world_step`, and set an explicit relevance override. Use `tabletop.population.level` with
`persona_id`, `expected_version`, `level` and `relevance: "AUTO"` to restore automatic relevance.

Automatic relevance uses capable same-zone bodies within the configured 3D radius. Explicit
anchors may be any existing body; empty anchors use other physically embodied controllers.
Relevance changes are reconciled at the start of elapsed time, using the current simulated instant;
tick size and unrelated weather boundaries do not move their transition timestamps.
Human connection and camera state are absent from the calculation. ACTIVE/MATERIALIZED changes
use `PopulationLifecycle`, preserve mental metadata, and never recreate a body or reset its job.
The same physical routine persists across relevance changes. To add detailed actions for a bound
NPC, associate its card, pin a CHARACTER profile, and set `AUTONOMOUS` through the existing
[controller handoff](#controller-handoff-and-runner). The character runner chooses and submits
ordinary typed actions while the NPC is physically relevant or the manager sets it `ACTIVE`.
Outside that window the world clock continues the background routine and the character runner
preserves its controller budget. Current positions are checked again at commit, including when the
party leaves after a decision was prepared. Human actions retain their existing role and body checks.
Characters see inspected physical activity. Population IDs, lifecycle levels, schedules and private
source cognition stay operator-side.

The routine vocabulary includes gardening, rest, meals, local travel, daily sleep and social
attendance. The daily planner below chooses bounded activities from authored goals, needs and
interruptions. Health at or below zero stops work. Hunger drives meals without applying starvation
damage.

## Travel, sleep and social obligations

Add an optional `life` field to `tabletop.routine.configure`, using its current `expected_version`:

```json
{
  "entity_id": "<bound body UUID>",
  "expected_version": 1,
  "life": {
    "home": {"x": 3, "y": 0, "z": 0, "zone_id": "world"},
    "workplace": {"x": 1, "y": 0, "z": 0, "zone_id": "world"},
    "step_seconds": 60,
    "sleep_start_seconds": 79200,
    "sleep_seconds": 28800,
    "danger_quiet_seconds": 300
  }
}
```

This replaces the configured routine; omitted fields use the normal routine defaults. Omit `life`
or set it to `null` to return to work/rest/meals. The day is 86400 simulated seconds; the example
sleeps from 22:00 until 06:00, including across midnight. At initial simulated time zero it is
already the previous night's sleep window. A sleeper first travels home, so late arrival reduces
actual sleep before the fixed wake time. Sleep removes two fatigue per actual sleeping second.

Travel takes 1–300 seconds per cardinal grid step, stays in the body's current zone/elevation and
uses the same collision rules as manual movement. Home/work destinations must be unblocked at
configuration. Routing searches at most 4096 nodes and 256 steps; it waits with `PATH_BLOCKED`
when no route fits that bound and can reroute unfinished travel if obstacles change. Actual
position and traversed steps persist. Manual displacement pauses with `MOVED`, preserving work;
return to the expected location or explicitly reconfigure. This does not implement portals or
general cross-zone navigation. Hunger still uses the body's finite inventory.

Sleep normally takes priority over appointments; hunger takes priority during waking time. A
drop in the body's health wakes/interrupts it until the configured quiet interval passes. Zero
health stops progress. An accepted human action can wake its own sleeping body; rejected actions
do not. Actual damaging attacks also wake sleepers immediately. Sleepers receive no ordinary
sight/sound observations; waking actions freeze perception against their event-time post-state,
and waking later never reveals old events. The character runner and captured policy submissions
wait without spending controller steps while asleep, then may resume when awake. No class, faction
or protagonist restriction applies.

Schedule a commitment with `tabletop.obligation.schedule` through the normal command endpoint:

```json
{
  "participants": ["<body UUID>", "<other body UUID>"],
  "place": {"x": 3, "y": 0, "z": 0, "zone_id": "world"},
  "starts_seconds": 43200,
  "duration_seconds": 300,
  "grace_seconds": 300,
  "lead_seconds": 300,
  "repeat_seconds": 86400,
  "wake_for_obligation": false,
  "radius": 1
}
```

Participants are 2–8 unique existing bodies. Life-plan participants depart at start minus lead time;
others can attend if already present, without being moved or having their activities replaced.
Everyone must be capable, awake and within the physical radius in the same zone/elevation. Progress
only accrues jointly after the scheduled start. A meeting can start through start plus grace, but
must complete by start plus grace plus duration; an unavailable partner or competing need can
interrupt it or cause a miss. Sleep wins unless `wake_for_obligation` is explicitly true. Attendance
does not fabricate speech, memories or relationship changes.

Starts must be within seven simulated days. Optional repetition is 600–604800 seconds, with enough
space for the entire attendance/lead window; overlapping participant commitments are rejected,
including future repeating conflicts. Up to 128 obligation records are supported per branch.
Each recurring record retains occurrence, progress, completion/miss counters and its latest outcome.
`tabletop.obligation.cancel` accepts `obligation_id` and `expected_occurrence`; it stops future
attendance/recurrence and lets the body resume its previous work or commute.

The privileged population inspection now includes `obligations`. Character scenes/context only
show inspected physical activity and actual positions; destination, route, appointment IDs, sleep
schedule, and private phase/attendance state are excluded. New activity progress is qualitative,
so the console does not reveal how far an NPC is from a private future goal. The existing worker,
pause/downtime policy, atomicity, idempotency and trial isolation remain in force. No SQL migration
after 011 or additional service/provider is required. Detailed travel observations, tactical
responses, motive-driven planning and full timeline correction remain separate checklist work.

## Daily goal planning

Add optional `planning` inside a routine's `life` configuration, replacing the routine with its
current `expected_version` as usual. Existing life plans without this field retain their behavior.

```json
{
  "planning": {
    "retry_seconds": 300,
    "goals": [
      {
        "goal_id": "garden",
        "kind": "WEED",
        "place": {"x": 1, "y": 0},
        "seconds_per_day": 14400,
        "priority": 80
      },
      {
        "goal_id": "reading",
        "kind": "REST",
        "place": {"x": 3, "y": 0},
        "seconds_per_day": 1800,
        "priority": 20
      }
    ]
  }
}
```

This fragment belongs inside `life` and already includes the `planning` key. Configure 1–8 unique lowercase
goal IDs (letters, digits and underscores; start with a letter, at most 40 characters), WEED or
REST kinds, local same-elevation destinations, daily durations of 1–86400 seconds, priorities
1–100 and a 10–3600 second retry interval. These are intentions, not guaranteed outcomes. The
planner selects the highest-priority feasible goal, then shorter Manhattan distance and goal ID;
it commits to that goal until completion or a causal interruption. Different priorities can produce
different daily choices without inventing an occupation, personality or knowledge for a body.

Own injury/manual wake triggers the existing quiet interval: the NPC seeks its configured home
and rests before returning to daily activity. Otherwise sleep, hunger with real carried food,
fatigue recovery, and due appointments precede discretionary goals. Rain prevents gardening;
other feasible goals remain available. With no feasible goal, or hunger without food, the NPC
heads home and rests. This does not generate food, heal injuries, find hidden attackers or
automatically buy supplies. Actual replenishment lets meals resume on the next clock command.

Blocked goals are reconsidered on fixed simulated-time retry boundaries; feasible alternatives
can run meanwhile. Retry boundaries preserve unfinished homeward steps even when retries are
shorter than a movement step, including across restart. Manual displacement causes a fresh physical route back to the selected goal,
preserving partial work instead of requiring reconfiguration. Home can also be unreachable, in
which case travel waits with `PATH_BLOCKED`. Existing local path bounds and collision rules apply.
Social attendance still requires real awake participants and may be missed during competing needs.

Only actual WEED/REST time at a goal counts against its daily quota. Travel, meals, emergency
recovery and interruptions do not fulfill it. At midnight the bounded daily counters reset;
canonical health, food, position, lifetime work and unfinished needs remain on the same body.
Daily goals do not accumulate a backlog or unlimited history. Disabling or replacing the routine
deliberately resets its intentions, as with earlier routine configuration.

Private population inspection includes `routines[body].planner`: policy version, current day,
per-goal elapsed time, last choice/reason and decision sequence. These records and goal IDs,
priorities and quotas never enter the player scene or character context. The console continues
showing inspected physical work, rest, sleep and travel using existing activity labels.

Policy `npc-daily-planning-1.1.0` runs inside `npc-routines-1.3.0` and the existing authorized clock
transaction; projection, effects, command/event/outbox, retries and replay remain atomic. No new
migration, worker, provider or port is required. Without optional motivation below, this bounded
physical planner uses authored priorities. The separate, authorized character controller handles
bounded detailed actions when the NPC is relevant.

## Belief and persona driven NPC goals

Daily planning can additionally rank its finite goal menu using the NPC's pinned identity and
own perceived evidence. This is opt-in: set `life.planning.motivated` to `true`. Existing routines
retain their authored priorities when this flag is absent. No model provider is required.

Set up an existing canonical NPC body as follows:

1. Create a saved character card through the existing character API with the intended identity
   and backstory. As the world's DM/Admin, send PUT to
   `/api/v2/dm/worlds/{world}/branches/{branch}/entities/{entity}/character-card` with
   `{"character_id":"<saved-card UUID>"}`. It requires `entity.control` and `mind.write.all`.
   A non-admin DM must also own the selected card or have it already assigned to this world;
   destination-world authority does not permit taking another user's private unassigned card.
   The repository checks this against the locked card before association or returning its content.
   A card/body association cannot move to a different body or replace another card. Retrying the
   same association returns the saved record. It creates no account, roster seat, body or resources.
2. Compile and pin a CHARACTER persona through the existing `character-binding` endpoint,
   including the card revision. Keep the population source/body binding as its separate setup step.
3. Configure a life plan and daily goals through the normal versioned routine command. Each goal
   may declare `"motive":"DUTY"`, `"CURIOSITY"`, `"CARE"` or `"RECOVERY"`. Defaults are DUTY for
   WEED and RECOVERY for REST. Set `"motivated":true` alongside the planning goals/retry interval.
4. Grant the configured clock executor world-scoped `mind.read.all` explicitly, in addition to
   its existing clock capabilities. An actor controlling the particular body with `entity.act`
   may read its own mind instead. Keep the perception projector running: an unprojected experience,
   unavailable pin, or missing grant rejects the clock command atomically rather than guessing.

Policy `npc-goal-motivation-1.0.0` adds LOW/MEDIUM/HIGH trait weights of -20/0/+20 per trait to
authored priorities: DUTY uses conscientiousness/achievement priority, CURIOSITY curiosity/openness,
CARE agreeableness/community loyalty, and RECOVERY security priority/patience. Need, sleep and
appointment constraints still precede discretionary goals. A changed relevant belief may interrupt
a committed goal while retaining its actual partial work and daily fulfillment.

Two structured claim forms from normal perceived events currently influence motivation:

- `subject_type: "entity"`, `subject_id: <this NPC body>`, `predicate: "motive_importance"`,
  `value: {"motive":"CARE","importance":80}` adjusts that motive by confidence times the signed
  integer importance (-100 through 100). It expresses subjective importance, not canonical fact.
- `subject_type: "place"`, `predicate: "place_danger"`,
  `value: {"place":<normal local Place object>,"dangerous":true}` can exclude goals at that place.
  LOW/MEDIUM/HIGH risk tolerance requires confidence at least 0.25/0.5/0.75. A later matching
  non-danger belief can reopen it; a believed-unsafe home is not used as a fallback destination.

The claim must match an active belief of this NPC and its frozen source observation. Confidence
cannot exceed source/claim confidence. Unheard, foreign, malformed, contradicted and unsourced
inputs are ignored. Active motivation retains its validated source evidence even after more than
80 newer unrelated events; the model-facing recent-experience window remains bounded at 80.
Existing belief revision keeps the latest active value for each subject and
predicate; it does not store simultaneous importance values for different motives on one subject.
This policy does not interpret arbitrary prose into beliefs or invent new occupations/goals.

Manager inspection exposes private motivation provenance and chosen goals. Player scenes expose
only physical activity/progress. Choice inputs and effects commit together; replay and exact retry
use the original frozen inputs even if later beliefs differ. Trials still require their own valid
scope/pin and remain isolated. Motivation reuses schema 011; snapshot identity additionally
requires migration 012. No new UI form or provider is enabled.

## Error contract

Errors use a JSON body with a stable `error` code and, where safe, a human-readable detail.
Common status meanings:

- `400`: invalid input, invariant violation, or invalid lifecycle transition;
- `401`: no valid browser session or automation token;
- `403`: password change required, missing role/capability, invisible evidence, or disallowed
  branch operation;
- `404`: resource is absent or not visible to the caller;
- `409 character_context_pending`: retry character advice after subjective projection catches up;
- `409 controller_changed`: reload control before making a new logical handoff;
- `409`: idempotency, uniqueness, version, or state-hash conflict;
- `503`: configured dependencies or migrations are not ready.
