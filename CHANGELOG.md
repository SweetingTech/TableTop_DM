# Changelog

- Guild Master Trial 04 adds private intention histories, listener-specific
  drafts, demand-driven parallel decisions, model-selected planning time,
  a read-only host view and optional shared spending reservations. Existing
  worlds, gameplay APIs and the hosted scheduler are unchanged.

- Added opt-in continuous activity receipts, scoped progress observations and a
  Guild Master runner with progressive speech, independent decisions, private
  checkpoints and offline host replay. The hosted clock still defaults to legacy
  behavior. No migration or replacement of prior games is required.

- Added opt-in Guild Master conversation trials with repeated independent decisions,
  interruptible exchanges, private thoughts, ongoing walks and receipt-verified logs.
  The fixed and adaptive dinner runs use identical inputs. The lab also supports an
  ordinary evening and a road escort. No production clock or storage changes.

- Added adaptive pacing to the campaign clock and enabled it for new Last Lantern games.
  Spoken lines temporarily slow shared time to ¼ speed, initiative takes priority at 1×,
  and quiet periods return to the configured speed. The worker remembers partial seconds
  across pause and restart. Existing clocks retain their speed.

- In fair activity escorts a player can cut in on a heard line or hold
  a private thought while walking. Deliberately waiting preserves the
  subject and the original question for a fresh decision.
- Players can hear overlapping speech during an unfinished phrase and
  decide privately whether to continue, pause or abandon it. Added a
  six-player Scenario Lab trial with receipt and hearing checks.

- Fair activity turns now let independent pairs speak at once, including
  near moving bystanders. New Last Lantern rooms account for overlapping
  voices, speech volume and local noise when recording who heard each line.

- In activity escorts a player who explicitly allows nearby passersby
  to hear can keep speaking to the same listener as the crowd changes.
  A new danger, missing listener or invalid handoff still interrupts them.

- Last Lantern's mixed preset uses Gemini 2.5 Flash-Lite for Cinder and
  Serev's backup. The optional LM Studio fallback supports direct Glimmer
  answers and preserves explicit Ollama assignments.

- New activity escorts give simultaneous speakers a bounded window and
  account for missed opportunities. Walking can continue while a speaker
  finishes. A voluntary listening choice carries no uncommitted words.

- Added speaking turns for each audience in activity escorts.
  Players can choose an original or newer heard line. Live map bubbles
  reveal committed words progressively. Replay remains immediate.

- Added an opt-in activity scheduler and private conversation purposes for
  new Princess Escort sessions. Step 76 remains the default. A statement
  can prompt a comment without consuming an open question.

- Shortened the controller interval for new Last Lantern model players.
  Preserved an explicit request to listen during physical recovery and
  rechecked a chosen step when a companion or the traveller moves.
  Existing tables retain their settings.

- Preserved a speaker's permission to continue a public remark when
  known companions change position. Rechecked the original listener,
  voice, speaker, control assignment and observed events before dispatch.
  A personal label no longer exempts a handoff from guard checks.

- Separated recovery from speaking, retained accepted trips through
  conversation and kept heard questions across separation and restart.
  A change of controller cancels automatic continuation. A new character
  starts with their own memory.
- Added optional escort formation and visible party waypoints. A fallen
  or ambiguously identified companion cannot confirm protective coverage.
- Moved exploration inference off the player scheduler. The AI DM can
  consider two disjoint checks together and verifies each proposal again
  before submitting it. Partial sounds no longer disclose spoken words.

- Fixed a five-minute gap in player observations when the delivery
  worker briefly encountered a lock on its own event. Affected players
  can now hear the next line as soon as the event is processed.

- Hosted escort players check who they are addressing, leave a short
  beat between quick replies and can mark a walking remark as public
  to companions already in view. Other groups can keep moving.

- Hosted escort players can keep a conversation in mind while moving,
  defer or drop an unfinished topic, and choose a personal aside even
  when a step is blocked. Directed warnings still interrupt travel.

- Hosted escorts distinguish unrelated conversation from a warning, keep
  personal questions across changes of objective and give interrupted
  speakers another choice even when they had no named listener. Elara and
  the captain can respond to questions between planned appearances.

- Hosted escorts can draw on their own bonds, previous replies and witnessed
  help when deciding whether to speak. Independent pairs can consider replies
  concurrently. A remark explicitly addressed to someone else leaves an open
  question pending. Private counts separate each seat's choices and outcomes.
- Hosted escorts can answer while walking or listen before composing
  a reply on a busy road. A blocked step can preserve
  the intended listener for a new decision. The host distinguishes a
  failed movement proposal from a stale speech attempt. Ordinary road
  steps can refresh sooner. No migration or model reassignment is needed.

- The mixed preset now uses Tencent HY4.1 Flash for Serev. Existing tables
  keep their primary and backup selections. A player can consider how an
  intended step will affect the voice needed to reach a companion. The host
  checks the result immediately after a successful step. No migration is required.

- Hosted escorts now check arrivals against each player's sight and allow
  more time for companions making progress. A busy conversation can still
  leave room for a voluntary remark while moving. An interrupted speaker
  can reconsider on a fresh menu. No migration is required.

- Hosted escort players can choose a normal voice, a loud call or a shout
  when distance matters. A changed conversation can interrupt a draft
  without losing who the player wanted to address. Players can reconsider
  a side trip at an early meeting or a rally. No migration is required.

- Continuing a finished game works when the system clock gave its parent
  the same start time. An unrelated session with that timestamp still
  blocks continuation.

- Hosted players on an escort can choose a remark alongside a move.
  The game checks the listeners again after the step and records speech
  separately. Players can remember a plan to reunite or stay apart.
  The gathering window includes independent players who chose to meet.
  No migration is required.

- Last Lantern keeps an accepted journey through casual conversation and
  checks for repeated journeys even after a player loses sight of the
  traveller. The mixed preset now offers Nemotron 3.5 Lightning for Serev.
  Existing saved model selections remain unchanged. The closing window
  now counts independent players who have started the same journey.
  Short Lightning and DeepSeek V4 Flash decisions request no hidden reasoning.
  Players can reconsider a step past a chosen stop or a conflicting
  direction to a uniquely identifiable landmark.

- Fixed a hosted player promising to meet at one place and automatically
  starting a trip somewhere else. Route choices now show names. Players
  can reconsider uncertain commitments and use their own sighting of the
  traveller to find company when an escort stop is unfamiliar. A reversed
  compass heading to a visible place gets a private second look.

- Last Lantern remembers a hosted character's personal route across
  conversations and restarts. Observed landmarks and outcomes have a
  longer lifetime than active trips. Optional speech can be drafted in
  motion, with fresh checks before delivery.
- Added a live and replay **Chat map** with speaker bubbles, recorded
  direct listeners, and **Show on map** links in the host's session feed.

- The escort host lets characters stay at a completed gathering or choose
  to leave on a fresh observation. Quiet turns retain the current goal.
  Losing sight of the traveller preserves a previously witnessed ending.
- An optional observer-specific speech revision distinguishes a repeated
  warning from old dialogue leaving the observation window. A changed
  conversation can interrupt a trip and prompt a fresh decision. No
  migration or new capability is required.

- Players can consider talking while a companion decides whether to move.
  A dedicated exchange keeps the floor and overlapping lines still require
  a fresh observation before delivery. Waiting after a remark leaves room
  for a later reply.
- The escort host can retain an independent step after distant movement.
  Private diagnostics now separate dropped steps, routes, work and speech,
  with a reason for each refusal. No changes to the database or grants.
- The director wakes for a ready player's deadline, distinguishes the
  traveller's arrival from the player's location and keeps the stand-down
  control label out of generated dialogue.
- The escort host can recheck an outdated draft without reserving its
  listeners. A rejected draft leaves their turn unchanged.

- The escort and shipment now keep a private record of what happened to
  each recent commitment. A player can choose the same action again after
  an interruption, change plans or wait. Only a matching receipt counts.
- Nearby players can take other actions while someone drafts speech. The
  host checks controller cooldowns alongside world readiness before polling
  players. This uses the existing database and private save format.

- Hosted escort volunteers remember their own plans through pauses and
  changes of scene. They can reconsider a handoff if companions move,
  compare spoken offers with witnessed work and choose to go their own way.
- The optional Last Lantern host reuses clean PostgreSQL connections while
  rebuilding each observation. Private timings separate the peer request
  from waiting for witness evidence. No schema changes are required.

- [Two six-player escort runs](docs/verification/last-lantern/2026-12-22-escort.md)
  reached the quay. After the second run, hosted volunteers gained a fresh
  choice at the edge of escort range. The director can reject a mistaken
  report about companions on the same tile, retire completed routes and
  offer a stranded traveller one call for help. The follow-up also trims
  authorization reads. Its gameplay impact still needs a live comparison.

- Escort volunteers can regroup at the crossing and after arrival. The
  director retires superseded requests and processes NPC speech while other
  seats act. Player observations skip unrelated maps and can proceed once
  their own evidence is ready.

- A fresh Last Lantern table can play a princess escort. Players decide
  whether to join, scout, guard, help, negotiate, attack or withdraw.
  Companions remember who shared a report. The director can refresh a
  changed turn before making a proposal.

- Hosted players in The Missing Shipment remember who asked a question,
  recall their accepted replies and keep completed work separate from old
  requests. They can reconsider a detour before retracing a journey. Local
  transcript searches respect the listener and the start of the assignment.
  Clear sightings of shared work now include the helper's visible name
  at the time of the action.

- In The Missing Shipment, nearby speakers can take turns listening while
  other groups keep acting. A companion taking a step within earshot can
  preserve a valid line. The private save tracks each speech choice through
  delivery, interruption, filtering or a failed request.

- The Missing Shipment keeps player questions and witness interviews pending
  across model failures. Each fallback gets a fresh observation. The director
  counts failed routes, stale drafts and deliberate silence separately and
  checks delivery before recording a reply.

- Last Lantern supports a separate primary and secondary model for the DM and
  each hosted player. It tracks failed decisions and temporarily skips affected
  routes before trying the local fallback. Ready and paused tables can change
  models without starting a game or replacing the characters.

- Independent Last Lantern groups can observe, decide and submit in parallel.
  Players can choose a next action with their own speech and reconsider if
  interrupted. Windows saves tolerate temporary sharing conflicts. A2A and
  perception workers reuse clean database connections within a request or batch.
- The A2A agent card declares bearer authentication with the A2A 1.0
  `securitySchemes` and `securityRequirements` fields, so version 1.0
  clients can discover that the `/a2a` endpoint requires a key. No
  migration is required.
- An operator token header containing non-ASCII characters is rejected as an
  ordinary invalid credential instead of raising an internal server error. No
  migration is required.
- The readiness endpoint reports a stalled Qdrant connection as a structured
  `503` with the dependency listed as unavailable instead of returning an
  internal server error. No migration is required.
- In local reference mode without an operator token, a request with a session
  cookie is authenticated by that session instead of being granted the loopback
  administrator, so role restrictions and the forced password change still
  apply. Cookie-less loopback requests keep the documented reference behavior.
  No migration is required.
- Pytest config adds the repository root to `pythonpath`, so the CI commands and
  contract tests can import `scripts` and `tests` under pytest 9's default
  import mode. No migration is required.

- Last Lantern exploration continues when one player pauses or loses seat
  access. The host sees a warning and visiting agents retain their own turns.

- The AI DM now asks for missing decisions before using an applicable book
  rule. A clear attempt can still use the book's ability and difficulty.
  Existing rulings retain their original prompt version.

- Residents retain unanswered conversations and distinguish direct threats from
  warnings. Same-named actions retain separate targets. An unplaced creature waits.
  A waking witness needs a present body, a location and functioning senses.
  Opaque grid corners block sight. Existing grants and saves require no migration.
- The world clock rejects an unrepresentable initial due time and stops scanning
  at arrival. Ruling records validate the question or suggestion before display.
  Device dictation, attributed speech and conflicting book claims now have
  repeatable tests using isolated worlds.

- Existing NPC and creature bodies can remember several caregivers and decide whether
  to follow, stay or roam. Owners can offer, transfer or give up ownership. Handler
  permissions, companionship and controller assignments remain separate. The clock
  advances needs while the owner is away. Setup uses the command API and existing
  character controller. No migration is required.

- Autonomous residents can reconsider an invitation or a travel plan, ask about wages,
  leave a party, change sides, offer a truce, yield or retreat. A speaker can voluntarily
  deliver the words of a resolved social check to a nearby listener. Only that listener
  receives the delivery cue. Roles and spoken promises grant neither control nor payment.
  Existing cards and saves need no migration.

- Added opt-in live AI DM rulings in the Game Console, A2A player menu
  and autonomous decision runner. The worker uses the current scene,
  character sheets, private books and lore. It can ask for clarification,
  suggest an existing action, call a check or decline an unsupported
  request. Players retain the next decision. No migration is required.

- Added general attempts, voluntary help, withdrawal and DM rulings to the
  command API. Skill training is configurable per body. A granted campaign
  operator can inspect and resolve pending attempts. Controllers can read
  their character's latest ruling for a specific run. No migration is needed.

- Faster private turns load the acting character's history and avoid duplicate
  host observations. In The Missing Shipment, hosted players may speak to
  companions, respond to questions and use leads they personally heard.
  The host rechecks pending speech when another character acts.

- [The Missing Shipment](docs/LAST_LANTERN.md#the-missing-shipment) starts a
  new session in the same harbor. Players can share clues, repair a cart together,
  or carry separate loads. The director overlaps decisions, checks movement
  step by step and pauses after the ending or three hours.

- Last Lantern exploration now gives the DM recurring decisions when the company
  retraces its steps or a task changes. Players can accept nearby work, choose
  an approach and collect a reward. Added a timed hour, seat-specific backup
  models for mixed tables and fresh observations after an unconfirmed step.

- Continue a completed game from **Dungeon Master → Sessions** or restart the
  Last Lantern director with **Continue adventure**. The next session keeps the
  party, world and prior sheets. New playable saves can be loaded after switching
  tables. Older replay-only archives still work as recordings.

- The Last Lantern now includes a live harbor map, a searchable private ledger,
  rolling notes and read-only replay of current and archived tables. Hosted travellers
  remember recent conversation and places, search their own older experiences and
  can follow a declared route on subsequent legal turns.

- [The Last Lantern](docs/LAST_LANTERN.md) now ships with the Compose installation.
  Start with `--lantern` for six recreated sheets, independent or model-driven seats,
  a live host feed, exploration, pause and resume, and a verified return to the inn.
  The director now reads OpenRouter defaults from the host's private `.env`, offers
  a six-model preset and per-seat overrides, and displays the model behind each
  seat's last decision. Configured Ollama can take over after a provider failure.

- Peers can form travelling parties by invitation and respond to witnessed attacks
  on companions. Host tools can pick a nearby challenge, verify the party's return
  and close a single session. Completed sessions have a private DM sheet download.

- A2A players can pursue individual landmarks across turns and application restarts.
  The host policy handles solo travel and split parties, and renders movement from
  accepted results. Ordinary speech remains separate from physical actions.

- The enrolling host can continue an exhausted A2A player in a live campaign.
  The original key and character history survive the handoff. Manual pauses,
  removals and player-selected limits still apply.

- A2A players can open conversations and hear attributed replies. Long-running worlds
  skip unperceived clock ticks when loading a peer turn. Full replay stays intact.

- Add opt-in OpenRouter defaults for the AI DM and base game models, temporary
  Ollama recovery for subsequent decisions, and a separate host command for artwork.
  Git and Docker exclude private environment files and their common variants.

- A DM can admit late arrivals into an installed campaign with
  [one checked command](docs/API_AND_WORKFLOWS.md#admit-late-arrivals). Players keep
  their existing sheets, controllers and history.

- Support Muse Spark 1.1 through OpenRouter for connection tests, character creation,
  AI DM planning and character requests. Keep ability validation in the game.

- Choose local or hosted models in **Admin Dashboard → AI providers**. Configure separate
  roles for the AI DM, character creation, dialogue and decisions. Store keys in a private
  Docker volume. Visiting A2A players continue using their own AI.

- Add AI players directly to hosted games. The local author and A2A players share
  the homebrew creation rules and permanent rolls. Hosts can increase capacity by one,
  review the starting sheet and remove a seat. Migration 039 isolates non-login owners.
- Prevent background scenario trials from restoring revoked permissions or marking
  another process's running inline job as failed.

- Add an optional inbound A2A player connection. Hermes can read an assigned character's
  current homebrew stats, choose actions and speak. Manual takeover revokes access. A
  restored timeline waits for a new connection. Show matching homebrew details on the
  player sheet and A2A connection, including training, initiative, gold, learned spell
  rules, mana capacity and active death saves.

- Pin Scenario Lab runs and displayed reports to the selected version. Keep offline
  preview separate from live submission failures and hide internal job diagnostics.
  Run managed jobs through the existing worker with progress, cancellation, explicit
  retries and recovery of interrupted attempts. Keep inline API use compatible.

- Require invitation consent before assigning a character or granting co-DM access. Serialize
  player reservations, recheck current world roles and keep sessions under their own game.
  Add public and private session editing, account history and a phone-sized world switcher.

- Give the AI DM a compact menu of reachable authored quest routes. Validate its choice, check
  each move against current state, and confirm quest readiness from committed evidence.

- Let a running AI DM plan replace its unfinished steps after an unavailable target or failed
  condition. Keep the original outcome and verified actions across restart.

- Replan bounded AI DM tasks after recoverable model failures. Retry temporary body cooldowns
  through the original typed action and preserve verified task receipts.

- Add private campaign PDF uploads and local, page-cited full-text retrieval for DM Books
  and Lore. The AI DM records which excerpts were supplied with its planning context.

- Restore new-world creation after a campaign rewind. Metadata sync seeds newly created
  branches and preserves existing projections under the current row-level rules.

- Let autonomous characters take an offered story route or physically walk away. The character's
  pinned card and comparable human play inform the choice. Migration 037 retains accepted human
  route decisions as behavior evidence.

- Document a repeatable autonomous campaign playtest with local LM Studio or Ollama, and reconcile
  the operator, player, and deployment guides with shipped behavior.
- Accept a single Markdown JSON block from prompt-only model providers while preserving typed
  validation of the reported actions and plans.

- Support reserved characters in PostgreSQL and Redis credentials when starting the Docker
  Compose stack.

- Keep the player scene available when a prior observation is missing from the current event
  sequence, and preserve the order of the remaining observations.

- Wait for integration dependencies to report readiness and include `identity` and `infra` in the
  CI type gate.

- Add world-manager campaign status with the active timeline, clock and queue diagnostics,
  worker heartbeats, and observed operator model availability.

- Bound world and AI DM worker scheduling, reserve AI planning calls against a durable run budget,
  and stop exhausted final-verification polls with a retryable blocked task.

- Keep the private recap visible when taking control resets the stand-in's action counter.

- Add the Campaign Console for setup, world-clock and resident activity controls, private AI DM
  instructions and audit, checkpoint restoration and temporary protection, and spectator story.
- Show the player's stand-in movement confidence and open their private recap after confirmed
  takeover.

- Refresh the player console from the current timeline after a rewind and clear the previous
  timeline's scene, action cursor and control state.

- Add offline backup of campaign storage with verified restore into a separate Compose project.

- Require a verified campaign outcome before a generated AI DM task completes. Recover the saved
  plan, verified steps and outcome across an actual operator worker process restart.

- Verify operator task outcomes against the active campaign and stop the world clock at an
  actual arrival. The optional timeline grant now supports checkpoint inspection, revision,
  protection and resume through the AI DM task runner.

- Add scoped child tasks to the campaign operator queue. Delegated steps persist across worker
  restarts and publish verified child receipts to their parent task.

- Add opt-in OpenAI-compatible campaign DM planning, persisted typed plans, and material
  clarifications through the authenticated operator task API.

- Add private, durable campaign operator tasks with scoped ordered steps, verified receipts,
  dependency scheduling, cancellation, retry, and recovery from an expired worker lease.

- Add a dedicated campaign DM service actor with an explicit per-world management grant,
  optional timeline authority, and durable revocation.

- Add the authenticated campaign operator tool inventory for existing world, body, story, clock,
  protection, checkpoint and timeline revision operations.

- Add private, revision-checked temporary protection for living characters. Melee and damaging
  spells can resolve nonlethally or pause the world before a defeat, including on a restored run.

- Run authored story set pieces on the campaign clock. Required raids affect local stock,
  nearby informants offer choices, and later scenes can depend on the route characters choose.

- Add follower petitions and delayed divine responses with scoped knowledge, power costs,
  cooldowns and simulated expiry.

- Let authorized faction leaders schedule paid local scouting and supply gathering. Resolve
  those plans on the world clock against scoped intelligence, stock, and current leadership.

- Add a typed campaign setup transaction for the world definition, initial cast and character
  placement. Validate references before the command creates bodies or writes the definition.

- Fence narration requests that finish after their timeline is archived. Keep existing
  operator audit entries and verify successor narration and knowledge after restart.

- Apply prepared corrections atomically with rewind activation. The revision returns the
  archived baseline hash and the committed correction receipt.

- Add audited corrections to a paused rewind and witnessed resurrection on a live
  timeline. Verify both outcomes against the same raid death and affected quest.

- Restore active encounters, offers, death saves, action reservations and timed conditions
  on the successor run. Preserve their original rolls, sources, and simulated deadlines.

- Resume an activated timeline with a durable retry receipt. Reauthorize the archived
  controllers, restart the world clock on the new branch, and fence stale writes.
  Match controller handoff lock order and keep checkpoint outbox drain working across
  backward wall-clock adjustments.

- Activate a prepared rewind in one database transaction. Restore the paused branch
  and its retained witnesses, choices and population, then switch the active pointer.
  The registered activation command records a private event and queues its publication.

- Prepare branch-local copies of retained physical grants and subjective state.
  Rewind plans bind that reconstruction before activation.

- Prepare private, durable rewind plans from a verified checkpoint. Plans bind the
  active epoch, new run identity, seed policy and candidate state while play continues.

- Verify archived event, command, and perception prefixes and pinned file artifacts when
  reopening a campaign checkpoint or confirming the retained copies before cleanup.

- Record one active canonical continuation per world, with an epoch and durable lineage.
  World loading, run selection, and clock work follow that continuation.

- Add opt-in retention for scheduled campaign checkpoints. Preserve manual and pinned archives,
  verify the newest retained copies, and record retirement before cleaning up archive files.

- Schedule campaign checkpoints on the simulated clock or at matching committed events. The
  world runner finishes the held archive and resumes the branch after projection completes.
- Capture a private, integrity-checked campaign archive from a ready checkpoint hold. Migration 022
  binds the named receipt to its exact world, branch, request, projection and projected prefix.
- Hold a canonical branch at a fixed checkpoint boundary while its existing perceptions finish
  projecting. Migration 021 preserves the hold across API and worker restarts.
- Let funded quests designate alternate contacts and approaches, require specific items, and
  transfer responsibility with consent while preserving progress and single-payout escrow.
- Add party plans, consensual waypoint travel, leadership changes, and a physically located cache
  funded by members' own supplies.
- Let autonomous residents answer party invitations from the proposed motive and their own
  experiences. Restore pinned character traits for live decisions after a PostgreSQL restart.
- Record in-world party invites, consent, departures, hostile exits, and reunions through the
  controlled body. Residents can join a party without a player account.
- Score human preferences using choices the player actually had. Options never offered keep the
  character's fallback. Verify solo, mixed, and all-autonomous control in one durable campaign.
- Use PostgreSQL time for durable presence deadlines so clock skew does not reject renewals or
  end a player's turn early.
- Learn whether the player favors self-healing or helping a character who previously mended
  them. Migration 020 preserves earlier choice evidence and records comparable alternatives.
- Show a private recap of the character's witnessed experience between handoff and takeover.
  Migration 019 records exact committed revision bounds for new handoffs.
- Add opt-in disconnect timeout and explicit reconnect takeover in Character control. Migration
  018 protects the private presence deadline and preserves the existing controller epoch fence.
- Learn a private speech cadence from comparable committed human replies. Use it with a
  configured dialogue provider and deterministic fallback. Migration 017 preserves older evidence.
- Record private stand-in, NPC policy, and NPC model decision origins through the existing
  controller workflow. Migration 016 preserves previous classifications and human-history rules.
- Bound stalled character decisions using committed movement, ineffective strikes, and witnessed
  speech chains. Record attempted recovery privately and pause when the current plan has no option.
- Add operator, spectator, and character narration from committed events. Migration 015
  retains each line with its source and enforces actor-scoped access across restart.
- Rebuild a character's decision after a committed world change invalidates a queued action.
  Fence superseded attempts across workers and restarts, and pause when the retry budget is spent.
- Carry a critically wounded character's withdrawal and healing plan across worker restart.
  Recheck perceived threats and bodily needs before each action and record the private cooldown.
- Add optional OpenAI-compatible action selection for the API and runner. Bound provider input,
  deadline and retries, record reported usage, and use deterministic utility during outages.
- Schedule replies from the character's own perceived speech. Link each committed response to
  the utterance it answers and consume the cue after the response commits.

- Persist runnable activity due times and actual resource inputs and outputs. Clock events retain
  accounting for work, meals, rest, travel, sleep, and social phases replaced within one advance.
- Record why a routine switches activities and retain the interruption cause and time when
  the original work resumes.
- Refresh the GitHub README, add campaign artwork, and bring the campaign checklist and operator
  guides up to date.

- Let population-bound NPCs use their authorized detailed character actions during physical
  interactions. Their persistent routines continue offscreen. Recheck relevance at commit and
  preserve the controller budget while a party is away.

- Lease durable clock work in PostgreSQL, recover abandoned steps, and commit each tick and its
  successor together. Apply migration 014 before upgrading.
- Project each branch's observations in event order across workers and retries. Human commands
  remain available during projection lag, with contextual choice evidence recorded only when ready.
  Delayed observations survive controller changes using current world-scoped projection authority.

- Revalidate private receipt inspection through the existing actor/world-scoped database
  capability function. Separate-process DM revocation now fences new and cached HTTP results
  even when the original API retains a cached grant. Preserve canonical receipt/replay bytes;
  verify actual revocation, current-grant inspection, restart, retries and no duplicate writes.

- Omit private quest/offer projection deltas from ordinary HTTP command receipts, including
  cached retries. Preserve full canonical/durable/replay results and exact-world read-all
  inspection. Verify public/privileged presentation and immutable internal evidence bytes.

- Replace self-reported quest counters with immutable funded objectives and same-transaction
  evidence derived from movement, unique defeats, accepted trades and new offscreen weeding.
  Add controlled physical acceptance/once-only reward claims and manager cancellation/refund.
  Keep private target/source/owner metadata out of public scenes and fiction context; expose
  nearby offers and an owner-only journal through typed console intents. Preserve old receipts,
  reject caller progress/reward terms and verify authority, restart, provenance, replay, rollback,
  worker races and actual desktop/mobile play. Autonomous quest pursuit remains later work.

- Replace caller-priced trades with maker-authorized offers backed by carried item/gold escrow.
  Add controlled posting/withdrawal and manager configuration/cancellation; accept only offer
  references and quantities at physical contact. Reserve both bodies' action time and interrupt
  rest. Refund unused escrow once on cancellation/clock expiry. Expose perceived quotes through
  typed console intents and fiction-safe context; verify parity, rejection, conservation,
  concurrency, restart/replay/rollback and actual desktop/mobile behavior.

- Derive attacks from canonical STR/finesse DEX, training and owned weapon definitions. Add strict
  manager body configuration and ordinary controlled `/equip` intent; preserve legacy scoreless
  profiles until explicit conversion. Show live body abilities and bonuses on the player sheet,
  retain authored card isolation, and emit in-world equipment observations. Verify canonical
  seeded outcomes, authority/forgery rejection, retry, restart/replay/rollback and actual UI.

- Add kernel-seeded initiative and fixed six-second participant windows over the shared clock.
  Enforce the same turn/readiness rules for human and autonomous actions, preserve offscreen work,
  reject overlapping/bypassed encounters and keep private order/seed metadata out of sensory scenes.
  Pin starting ability scores to canonical bodies and reject bound-card stat rewrites. Verify
  actual runner waiting, concurrent transactions, restart/replay/rollback and live console behavior.

- Add controlled `/rest short|long` over canonical activities, shared HP/mana recovery for
  offscreen NPC rest/sleep, uninterrupted thresholds and a daily long-rest interval. Interrupt
  recovery on physical effort/damage, keep authored cards separate and add manager-only resource
  capacity configuration without refills. Verify restart, rollback, replay, parity and live UI.

- Add shared-clock death saves from recorded physical-action seeds, first aid and 0-HP healing.
  Persist save/recovery boundaries with ordinary canonical state, retain retry/replay and atomic
  rollback, and prevent new dead/unconscious sensory grants. Expose `/stabilize` in the console.

- Reject unknown Game Console slash commands with supported-action guidance, preserving the
  draft and making no command request. Verify the rejection in parser/API regressions and the
  two-client PostgreSQL browser journey.

- Synchronize perception-scoped console scenes with bounded visible-tab polling, reconnect,
  obsolete-response protection and explicit unavailable/stale/projection-pending states.
  Preserve background drafts and isolate body changes. Replace the fixed map/four-token cap
  with per-zone presentation and known coordinates; keep interface metadata out of cognition.
  Recognize complete stored-precision observations without rewriting evidence or widening masks.

- Make character assignment prepare an uncontrolled body/binding before atomically publishing
  its roster seat and typed human-control grant. Retry failures without duplicating bodies or
  persona bindings. Reassignment/last-seat removal revoke prior control and fence paused runners
  while preserving physical state/history and independent world roles. Migration013 closes
  stale runtime-owner RLS delegation; shared seats retain their grant.

- Add authorized, bounded timed conditions with independent sources and clock expiry. Preserve
  permanent conditions and make temporary effects participate in existing incapacity and combat
  rules. Expire divine blessings in six-second turns, including deterministic anchoring of old
  grants. Split clock advances at readiness/effect/weather boundaries so offscreen activities,
  routines and social attendance pause for the correct interval. Preserve missing-health guards.

- Keep battlefield camera/control-mode changes outside physical readiness, incapacity and wakeup
  checks while retaining entity-control authorization. Changing presentation never spends or
  resets action time, wakes a sleeping body, or changes body resources.

- Reserve per-body action readiness atomically on configured world clocks, with server-owned
  durations and movement speed costs shared by human and autonomous commands. Expire timed guards
  through clock ticks/advances; preserve retry/restart/replay and suspend waiting stand-ins without
  spending controller budgets. Expose readiness only in the body's own scene. Full initiative,
  condition/blessing expiry and death/recovery remain open C3 work.

- Wire the Player Dashboard to canonical character state with visible-tab polling, manual refresh,
  cancelled obsolete requests and explicit loading/error states. Display live resources read-only
  for bound bodies; retain starting-resource edits for unbound cards and preserve identity drafts
  across polling. Stop denied polling until refresh and clear unavailable resource values.

- Reject HP/status/max-HP/armor/speed changes through authored-card editing after embodiment,
  including administrator requests, and prevent world retargeting through that path. Reject mixed
  resource/identity updates atomically; preserve identity edits, unbound-card setup and existing
  PATCH-null semantics. Live values remain owned by authorized kernel actions.

- Add an owner/world/body-authorized canonical character-state read, with typed allowlisted
  resources, branch/version provenance and no-store success/error responses. Keep the authored
  card unchanged; distinguish unbound cards from unavailable bound bodies. The player sheet now
  consumes this projection and bound-card resource-edit protection enforces canonical ownership.

- Enforce common voluntary-action incapacity checks for movement, speech, defense and other
  controlled commands. Make human wake-by-action transactional for attacks/spells, preserve
  sleeping stand-in suspension, reject healing of dead bodies with stale positive HP, and expose
  incapacity only in the body's own scene to suppress impossible autonomous candidates.
  Registered controlled-command versions carry `+voluntary-body.1`. Full combat time remains open.
  Incapacitated stand-ins wait without spending failure/control budgets, including races during
  proposal generation, and can resume after recovery.

- Wire explicit CHARACTER mode on cognition/decide through the existing trusted scoped proposal
  response and receipt repository. Accept only scope/idempotency, resolve persona/history/actions
  on the server, preserve no-store/retry semantics and leave canonical mutation to submission.
  Keep legacy caller-authored situations/actions confined to privileged EVALUATION mode.

- Allocate physical-action randomness under the branch commit lock from the recorded run seed
  and logical command sequence. Ignore caller roll seeds, preserve policy trace seeds separately,
  and retain private versioned RNG proof for retries/replay. Legacy unseeded runs use zero;
  new runs record zero by default. No schema or frontend deployment change.

- Wire the console's cast alias to registered spell IDs, retain its accessible composer name
  after invalid input, and ship the current production bundle. Pair with the authoritative
  backend contract update; browser tests cover both aliases, health refresh and mobile layout.

- Clear the equipped weapon atomically when its final copy is sold. Keep legacy unavailable
  loadouts readable and omit impossible melee choices while retaining execution validation.

- Make new melee requests target-only and resolve registered owned weapons, body bonuses,
  visibility/reach and conditions inside the kernel. Unify cast/invoke under fixed versioned
  learned-spell rules; validate initial card knowledge/resources without overwriting live bodies.
  Preserve committed old-contract retries across upgrades. Merge/deploy the paired console
  adapter and compiled bundle together with this backend contract change.
  Shared combat time, action-seed allocation, sheet reconciliation and quest evidence remain open.

- Add character-scoped learned-lore retrieval and older-testimony grounding in generated dialogue,
  with pinned starting claims and a shared sensory projection barrier. Keep broad scene inspection
  separate from private mind access in reference and durable modes. Centralize non-sensory event
  suppression and filter global vector lore by world/visibility. No new schema or provider setup.

- Ground controlled relationship classifications in frozen physical evidence and preserve historical
  retry receipts without resetting later vectors. Keep privileged subjective overrides explicit.
- Freeze entity identity/controller/secrets in snapshot 2.1, restore nested trials from exact source
  metadata, and atomically persist scoped trial creation without resynchronizing world grants.
  Add migration 012 for metadata-distinct snapshot identity; legacy 2.0 artifacts remain readable
  but require a new capture for new trial restoration. Complete campaign checkpoints remain planned.
- Restore frozen entity metadata and exact snapshot identity for generic scenario cohorts before
  their first command, preserving distinct trial/run IDs and durable replay across restart.
  Make terminal trial upserts satisfy timestamp constraints before conflict handling, preserving
  original failure diagnostics. Enforce wheel smoke checks even with Python optimization enabled.

- Require source-card authority before NPC association, including locked-record validation and
  retries, and preserve active motivational belief evidence beyond the recent-experience window.

- Add opt-in belief/persona-driven NPC goal selection from pinned CHARACTER traits and validated
  same-body subjective evidence. Heard importance/danger claims can change priorities or interrupt
  work without changing canonical truth; private versioned inputs commit with clock effects for replay.
- Add explicit DM character-card association for existing NPC bodies without a player seat, and
  serialize competing associations while preserving authored card content. No new schema or provider.

- Reject long one-off commitment windows that overlap the first future recurring occurrence,
  in either scheduling order; retain exact touching-window compatibility and atomic rejection.

- Add opt-in bounded daily goal planning: prioritized local work/rest intentions with daily quotas,
  needs and appointments, physical shelter/recovery, blocked-route alternatives and interruption
  recovery. Persist private choices and partial fulfillment through the existing atomic world clock;
  midnight resets intentions without duplicating body resources. No new migration or provider.

- Add opt-in home/work travel, daily sleep windows and joint recurring social obligations to the
  existing world clock. Preserve partial work and actual positions across interruptions and restart;
  blocked routes, injuries, absent partners and food shortages produce causal waits or missed meetings.
- Suspend sleeping character policies without consuming control steps; human actions can wake them.
  Show only inspected physical activity, with future routes, schedules and attendance records private.

- Bind materialized population identities to one canonical body through a typed command with
  transactional source validation. Migration 011 freezes embodied source rows and rejects stale
  legacy transitions; the branch projection owns live lifecycle metadata.
- Add opt-in recurring NPC work/rest/meals, body-owned hunger/fatigue and finite food consumption,
  physical relevance transitions, and inspected eating in the console. Keep partial work across
  lifecycle changes, rain, shortage, incapacitation, worker races, replay and restart.

- Add opt-in persistent branch clocks and a world-runner CLI/Compose service, explicit FREEZE or
  bounded CATCH_UP, pause/stop boundaries and executor epoch/step fencing through atomic commands.
- Add persistent offscreen WEED/REST work, ordered scheduled rain, partial progress/cancellation
  and physical interruptions. Show only inspected current activity in scenes and console rows.
  Reuse existing RLS projections/ledger without a new migration; full population/routines remain open.

- Add optional configurable OpenAI-compatible generated character dialogue after history/persona
  intent selection, with sourced subjective input, typed output, private immutable provenance and
  bounded outage fallback. Leave provider/model/key selection and activation to the operator.
- Add typed one-attack guarding and server-owned ARCANE_BOLT/MEND presets, own-resource perception,
  tactical choice weighting, console commands and initial explicit card mana. Migration 010 extends
  private human evidence without changing old profiles, RLS authority or synthetic exclusion.

- Retain the durable control plane's bootstrap identity after authority reordering; fail closed
  on its loss instead of selecting an unrelated world's actor during synchronization.

- Mask combat details by event-time modality and participant visibility; order validated experience
  before truncating long equal-timestamp conversations to prevent repeated autonomous replies.

- Fixed autonomous scene refresh losing a step when the controller panel remounted during loading.

- Extend trusted character choices to contextual speech intent/volume, known-threat basic melee
  and withdrawal, driven by comparable human history plus pinned persona/card fallbacks. Preserve
  legacy movement profiles; freeze separate choice provenance in proposal receipts.
- Add migration 009 private append-only RLS choice evidence committed atomically with actions.
  Add physical combat perception and canonical observation ordering across timestamp ties/restarts.
  Open-ended dialogue, spells, full tactics and narrative planning remain unfinished.

- Wire comparable human movement history and pinned persona/card tendencies into character advice
  and the unattended runner. Add private content-addressed behavior profiles and conflict notices.
- Migration 008 records perception-scoped human movement evidence atomically with canonical actions;
  distinguish server-derived input origin from execution authority and exclude policy/operator
  actions from learning. Speech/combat imitation and complete timeline restoration remain planned.

## Spatial epistemics

- Added explicit `entity.act` authority and controlled-body requirements for embodied commands.
- Added a shared deterministic event finalizer and entity-scoped frozen `PerceptionGrant` records.
- Added migration 003 with append-only perception grants, belief evidence, provenance links, RLS,
  and retry-safe durable persistence.
- Added grid zones, portals, occluders, sight, sound, event-time context hashes, and embodied speech.
- Replaced the Player Game Console's canonical map/event reads with a viewpoint-scoped scene and
  observation feed; distant entities degrade to anonymous presences rather than leaking details.
- Added testimony provenance and selective memory consolidation so routine movement does not fill
  permanent memory.

This file records the current TableTop DM product line.

## Unreleased

### Planning

- Added a code-mapped autonomous campaign checklist covering world progression, player-history
  stand-ins, controller handoffs, open parties, timeline revision, story direction, and AI DM tools.
  The checklist describes planned work and does not add runtime functionality.

### Gameplay

- Added explicit human/autonomous/pause handoffs and a bounded character runner with dedicated
  AGENT authority, typed kernel submission, stale-controller epoch fencing, atomic step/budget
  accounting, durable retry/restart recovery, and Game Console controls. Migration 007 stores
  private controller state and append-only handoff provenance; transitions are never sensory.
  Managed commands must carry their observed epoch. The current runner uses local basic movement
  utility; narrative planning, world-clock activities, and player-history imitation remain planned.

- Hardened pre-run foundations: card revision ability scores are immutable and saved-character
  reads are defensive copies; spawning retries reach the kernel receipt lookup; snapshot trials
  exclude bodies created after their snapshot. Membership join timestamps honor normalized status.

- Added trusted CHARACTER proposal advice from pinned identity and perception-scoped experience.
  Server-owned seeds/actions and a sensory projection barrier feed local deterministic policy;
  migration 006 stores immutable private retry receipts and decision traces atomically. Advice
  leaves human control and canonical state unchanged; execution still requires a normal kernel
  command. Automatic scheduling, player-history imitation, and broader actions remain planned.

- Added migration 005 for immutable private authored-card history and version-pinned character
  persona/body/mind bindings. Initial roster assignment creates a missing binding; later edits
  require explicit successor adoption. Atomic/CAS persistence preserves existing experience and
  runtime selection. Trusted context exposes only pinned self fiction, with starting claims kept
  separate from learned facts. This does not yet enable unattended decisions or player imitation.

- Added a versioned server-owned basic movement-attempt catalog to authorized character context.
  Choices use perceived self state and world-scoped capabilities/body control, without class or
  protagonist restrictions or hidden-obstacle filtering. Kernel validation remains authoritative;
  inspect-only reads offer no executable choices. Full character decisions and the campaign runner
  remain unavailable pending identity, history, knowledge, and controller wiring.

- Fixed automatic scene refresh after accepted Game Console actions, including delayed external
  observation projection. The feed renders each perceived source event once; world/viewpoint
  switches clear local state and discard late responses. Accepted actions remain visibly accepted
  if a scene read fails, and retry only reloads the scene. Durable scene/context reads use fresh,
  request-local RLS snapshots without replacing the shared projector cache.

- Added validated character backstory, motives, values, bonds, character secrets, and starting
  knowledge claims to card creation/import/editing. Private sheet storage and a deterministic
  current-content version survive restart. Authored claims do not enter world truth or minds;
  historical card revisions and persona/mind/body bindings are supplied by migration 005.

- Added read-only embodied character context grounded in same-branch source events and frozen
  perception grants; shared its scene reader with the Game Console. Operator records, unbacked
  beliefs, and caller-authored memory summaries cannot add model-facing facts.
- Fixed current scene reads to honor blindness and sight acuity while retaining self/perception
  history; model-facing beliefs use consistent local subject references instead of kernel IDs.
- Restricted caller-authored cognition to privileged simulated-playtester evaluation and rejected
  live character requests until identity/context/action wiring is complete. Context reads currently
  expose only the basic movement-attempt catalog; authored backstories and the runner remain unfinished.
- Rejected non-finite/overflowing persona distribution weights and totals with the intended
  feasibility error before seeded sampling.

- Added explicit character and simulated-playtester persona purposes. Character compilation and
  prompt trait selection exclude player/interface metadata and onboarding/GM behavior; existing
  evaluation defaults retain historical persona IDs and version hashes.
- Added migration 004 to persist purpose and enforce matching blueprint/compiled-profile purpose,
  with clean-install, previous-schema upgrade, rollback, and restart checks. Added API purpose
  selection; autonomous live context and lore filtering remain planned campaign work.
- Cleared stale roster character choices and errors immediately on user/role changes and blocked
  player saves while the selected user's lookup is pending.

- Added explicit Player/Co-DM selection and playable character assignment to the DM roster,
  including existing-member updates, authorized character-summary lookup, and rejection of
  missing, wrong-owner, and cross-world character assignments.

### Security

- Enforced controller/world mind-inspection checks in reference mode as well as durable storage.
- Corrected frozen sensory grants for zero/invalid acuity and strongest-path sound propagation;
  new grants record resolver version `grid-spatial-perception-1.0.1`.

- Applied browser write-origin checks to public login before creating a session.
- Rejected differing compiled-profile retries at an existing immutable persona/version/compiler key.

- Bound every command, event read, cognition decision, observation, and mind inspection to the
  actor of the signed-in account. Previously the actor came from the request, so any authenticated
  account could act and read as any actor, including the administrator's, and the ledger recorded
  the impersonated actor rather than the caller. Only the operator/automation token may still name
  another actor.
- Required the Administrator role to list or create simulation actors. An actor carries world
  capabilities, so an unguarded `POST /api/v2/actors` was a capability mint.
- Added world-scoped authorization to every control-plane read, including
  `GET /api/v2/branches/{branch_id}/replay`. Worlds, runs, branches, snapshots, and events now list
  only the caller's worlds; roles are never unioned across worlds.
- Provisioned simulation authority from product roles through
  `identity.repository.kernel_authority`, so a `DM` or `PLAYER` grant reaches the kernel on the
  account's next sign-in in both reference and durable modes rather than only after a restart. A
  Player receives `world.read`, `action.propose`, and `action.commit`, and no entity control.
- Moved `/api/v2/trials` behind the Administrator boundary, replacing a routeless
  `/api/v2/experiments` prefix that guarded nothing.
- Excluded disabled administrators from the final-administrator guard, which could otherwise be
  satisfied by an account that cannot sign in and leave an installation with no usable
  administrator. The last administrator who can still sign in can no longer be disabled either.
- Stopped failed logins during an active lockout from extending it, and reset the failure count
  once a lockout lapses. Previously an attacker could hold any account locked indefinitely by
  guessing at the username, first by extending the window and then by re-locking it with a single
  attempt per window.

### Testing

- Added `tests/integration/test_durable_authorization.py`, asserting that session-bound actor
  binding, world scoping, event visibility, and actor minting reach the same outcomes against
  PostgreSQL and row-level security as they do in reference mode.
- Marked `tests/unit/identity/` and `tests/unit/domains/` with `pytest.mark.unit`. Neither carried
  a marker, so `pytest -m "unit or contracts"` — the fast gate and the CI lane — silently skipped
  all eight tests in them.

## 2.0.0 - 2026-08-20

### Platform and identity

- Added secure account login with HTTP-only sessions, forced first-login password replacement,
  password policy enforcement, failed-login lockout, and append-only identity audit records.
- Added global Administrator access and world-scoped Dungeon Master and Player roles, including
  combined DM + Player access.
- Added Administrator account management for creation, editing, enable/disable, deletion,
  password reset, global roles, and per-world roles.
- Added profile settings for display/legal name, email, date of birth, pronouns, timezone,
  locale, biography, avatar URI, password changes, and sign-out.

### Tabletop workspaces

- Added a Player Dashboard for saved characters, character statistics, alive/dead status,
  deterministic generation, manual building, and JSON template import.
- Added a Dungeon Master workspace for hosted games, game status, rosters, player-character
  assignments, session scheduling, safety notes, house rules, and private DM notes.
- Added a typed Game Console for dialogue, movement, combat, and spell proposals against
  canonical public state.
- Added the Control Plane, Persona Studio, Population Studio, Scenario Lab, Run Inspector, and
  Calibration workspaces with role-aware navigation.
- Added engine-neutral Tactical, Third Person, and First Person control-mode contracts over one
  battle state, five persistent squad-AI orders, unified aggregate/direct weapon statistics, and
  perception-scoped renderer/input ports for a future external engine.

### Simulation kernel

- Added a domain-neutral world/run/interaction kernel with world-scoped actors, capabilities,
  controlled entities, typed commands, deterministic handlers, atomic projections, append-only
  ledgers, visibility, snapshots, isolated branches, replay, and reviewed promotion.
- Added tabletop domain commands for entity creation, dialogue, movement, combat, magic,
  economy, factions, divine effects, quests, content rating, and onboarding.
- Added a modular 80-dimension persona fabric with dependencies, constraints, seeded generation,
  validation, provenance, immutable versions, compilation, and bounded prompts.
- Added subjective cognition with observations, beliefs, memories, relationships, reflexes,
  utility scoring, bounded GOAP planning, runtime assignment, and typed deliberation.
- Added statistical, materialized, and active population layers using Parquet, DuckDB, and
  PostgreSQL lifecycle projections.
- Added immutable scenarios, trial execution, resumable jobs, normalized verifier facts,
  metrics, cohort reports, comparison, calibration review/promotion, and opt-in telemetry.

### Durability and security

- Added PostgreSQL schemas for simulation, identity, tabletop portals, artifacts, personas,
  cognition, populations, and experiments.
- Added Redis/RQ experiment queues, Qdrant readiness and semantic-lore integration, and a shared
  content-addressed artifact volume.
- Added forced row-level security, least-privilege runtime credentials, append-only evidence
  triggers, composite world/branch/run keys, actor transaction context, and secret entity-state
  controls.
- Added durable replay bases, idempotent command receipts, transactional outbox records,
  restart hydration, population transition history, scenario/job/trial/report restoration, and
  consent-aware telemetry deletion and retention.
- Added generated local secrets, loopback-only published ports, browser session authentication,
  and a separate automation operator token.

### Delivery and verification

- Added a multi-stage, read-only, unprivileged production image and Docker Compose topology for
  PostgreSQL, Redis, Qdrant, migration, API, and worker services.
- Added deterministic unit and contract tests, real PostgreSQL/Redis integration tests, React
  component tests, production bundle checks, wheel-runtime verification, and Playwright journeys.
- Added CI quality, integration, frontend, image, browser, and tagged GHCR publication lanes.
- Added complete architecture, API, operations, testing, network, and agent-maintenance guides.

### Constitutional guarantees

- Models never own world truth.
- Persona identity is independent of the runtime executing it.
- Canonical truth, observation, belief, memory, and narration are distinct records.
- Every stochastic or model-assisted decision records reproducibility provenance.
- All canonical mutations pass through typed validation and authorization.
- Experiment branches cannot mutate canonical state.
- Verifiers emit normalized facts with evidence, not persuasive prose.
- Synthetic outputs are hypotheses, not human ground truth.
