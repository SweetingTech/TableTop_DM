# Simulation-kernel contract

## Continuous activity

The opt-in clock requires individual one-second ticks, FREEZE and legacy adaptive
mode disabled. Its command `tabletop.activity.perform` requires control of the
embodied entity and the usual scoped capabilities. The `tabletop.occupations`
projection tracks physical work by run and body. Elapsed work derives from the
clock, banked progress and the last resumption. A pause releases occupied resources.
Resume rechecks capacity. A completion does not mint goods or fulfill a promise.
The existing movement and speech commands check compatibility at dispatch.
The experiment host retains future words privately and submits each due phrase
once. Its perception grants use that simulated second and the event-time positions.
See [the design and test boundaries](CONTINUOUS_SIMULATION.md).

## Adaptive world ticks

Only validated `tabletop.dialogue.speak` commands can extend the running adaptive clock
for their run. Compute the line budget as `ceil(words × 60 / 160 + 0.2)` world seconds,
bounded to 2–12. Take the later of the previous endpoint and current time plus that budget.
Repeated receipts cannot buy time. Overlap preserves partial progress.

Each due tick still consumes one fenced step. In conversation, ticks one through three
persist the fraction and check arrival without advancing activities. Tick four advances
one second. Initiative cancels any fraction and advances one second on each due tick.
Normal polling jitter keeps the next scheduled deadline. If that deadline already passed,
protected ticks start a fresh second from the supplied UTC to avoid a burst after downtime.
Fast quiet time respects story openings, recent offers and timed stops.
Pause and resume preserve the fraction on the same adaptive run. Switching runs or modes
and explicitly advancing a paused clock clear it. The clock carries no speech content.

## Concurrent decisions

Physical recovery can leave voice actions available. It cannot grant a
move, cast, improvised check or mission action. Decisions remain proposals.
Separate player actions, follow choices, speech and DM rulings still use
the registered commands, scoped authority and idempotent receipts. A plan
names its observed waypoint. Member consent applies to one plan event.

The host records a volunteer's formation only after the selected action
succeeds. Continuous travel requires the same known traveller on the same
leg and a single valid approach. Loss of sight, a new exchange, a fork or
danger returns the decision to the traveller. An observed destination can
remain in personal memory without authorizing another step.

## Last Lantern travel and speech

The optional activity scheduler has no write authority. A proposed
utterance is separate from a step. A new purpose cannot grant audibility,
advance the clock or authorize speaking after a failed move. Each action
must still earn its own receipt against a current turn. A direct answer
is bound to a question occurrence and speaker identity in the recipient's
private observation. A different listener or another occurrence of the
same words cannot satisfy that link. A reply receipt records what the
speaker did. Hearing requires an event-time perception grant and neither
receipt proves comprehension or agreement. Controller changes and shutdown
retire unfinished work. No draft is replayed after restart.

The speaking token is local to the activity host. The selected
participants control scheduling only. A token grants no hearing,
world authority or permission to bypass an updated scene. The host
checks player speech, queued step remarks and escort NPC cues against
the current turn. A token loss is recorded separately from an invalid
command. Choosing a newer remark from the same person leaves their
earlier question pending. Only the selected occurrence is settled by a
confirmed answer. An explicit pass remains available.

The fair scheduler can admit multiple interruptions during the reading interval
of an accepted line. This orders submissions only. An interruption cannot
cancel an in-flight command, trim committed words, change earlier hearing
grants or skip validation. A hold has no world effect. A simultaneous
step still needs its own command and receipt. Any later speech requires
a fresh choice and its own receipt. The host can pause an unfinished
turn at a phrase boundary. Only a delivered final answer settles a
linked question. An interrupted opening phrase does not implicitly answer it.

In zones with `live_voices`, the kernel captures a trusted UTC instant
inside speech resolution. Each body has one latest acoustic record,
with source position, branch, run, volume and a 1.2–4 second interval.
Replay applies the committed delta. No clock is consulted for replay.
The public receipt omits this projection. The earlier line retains its
original grants. A later simultaneous line encounters any sound still
propagating to each listener, including attenuation by portals and
obstacles. Masking reduces sound range by at most 70 percent on top of
the zone's ambient noise. Confidence below 0.75 grants no words, speaker
identity or testimony. Masking never writes a new grant for an old line.

With fair turns enabled, a step toward the same visible traveller can
survive a known companion vacating a tile or closing in alongside.
Occupying the mover's origin or landing tile, losing guard coverage,
changed control, new hazards and changed route instructions still
interrupt the move. Only the refreshed menu can authorize a step.
An associated remark must independently pass hearing, freshness and
audience checks after the step receipt.

An activity speaker chooses `unchanged`, `company` or `public` when
the host offers audience flexibility. Only the public choice allows
nearby passersby around a stable intended listener. An open group call
requires at least one continuing companion in clear range. The
host does not infer continuity between anonymous sightings. A private
aside, a reply bound to a question or an additional named participant
cannot use this exception. The original danger, tactical coverage, route
and job checks still apply. Only the kernel decides event-time hearing.
An accepted line that used this check increments
`speech_public_address_committed`. A failed retry never increments it.

The escort compares the old and current masked hearing windows. A new,
unambiguous exchange between other companions can leave a directed reply
or a travel choice valid. This uses a conservative English address and
topic check. Ambiguous window overlap, a changed revision alone, a warning
or a change involving a participant still needs another decision.
Actual submission checks the latest turn and reserves the full audience.
Losing a step can retain a private topic and listener for later thought.
No draft can authorize another movement. A companion moving away from a flank can leave a
step valid if they remain in clear range, are outside the destination
corridor and are neither a recent questioner nor the intended respondent.

When another guard moves, a player outside the two-step protection
radius may still take a step they selected toward the same observed
traveller. The step must narrow the gap on both menus. A change of job,
traveller position, threat, or step corridor still invalidates it.
Speech concerning a handoff continues to require current coverage.

For a public step remark, the player can explicitly accept a visible
companion moving across the edge of hearing. Both masked observations
must identify that same healthy companion, and a common clear listener
must remain. This exception excludes named subjects crossing that edge,
personal asides, replies, new identities and unknown contacts. Checks
for danger, guard handoffs, current objective and the accepted step still
apply. Permission to speak never grants anyone access to an event.

The host can carry a question across a step. An answer needs the original
question and speaker on the current menu. A fresh check must still place
the asker within estimated clear range at the chosen volume. The host
checks range again on a changed submission turn, even if the reply omits
the asker's name. A failed step or rejected reply cannot mark it answered.
An explicit pass can decline it. Only the actual speech event grants hearing.
An explicit opening address to a different known person cannot consume the
question or enter memory as the answer. A recent question heard from a
nearby companion can reopen the menu after a speaker's quiet turn.
When a line opens with the observed traveller's full name, a later mention
of a companion does not put the question in that companion's reply queue.
They retain any speech they actually heard.

A worker that already owns the next event waits through a competing row
lock before checking that the lease is current. Other workers still skip
locked rows during discovery. Publication stays ordered and retries keep
the original grants and observation identities.

A player may label a personal line with a visible companion's name. This
is a public utterance. The host checks the opening address, range, listener
identity, safety, conversation, party and job facts. A matching personal
line can survive a formation change when the traveller is visible on both
views. The host excludes explicit follow-ups and checks for references to
the route, other people, duties and promises. These language checks are
heuristics. They grant no movement or authority and never record an action
or a claim in the dialogue as a world fact.

For a named personal aside, a bystander may move out of hearing range
while remaining visible. The same identified, active companion must be
present in both observations. The intended companion must still be clear,
all remaining listener records must match and no new listener may enter.
This exception grants no private channel.

A stationary local exchange can survive sight changes beyond the entire
sound range of the chosen voice when a known companion is still estimated
to hear clearly. The host retains possible listeners, named subjects,
unknown positions and changes in status. This check never changes
event-time perception. A new warning, changed role coverage or loss of
the addressee still requires a fresh decision.

The host can explain two differences in a paired remark by the confirmed
step itself. The speaker may cross the two-step boundary around a stationary
visible traveller. A stationary bystander who remains visibly identified may
fall outside the sound radius if the speaker moves away. The latter case
requires a remaining companion, no added listener, and matching observer
references, names, positions and active status. It cannot excuse losing
an explicitly addressed companion or a newly missed call. New warnings,
injury, changes of role or task and arrival still interrupt the remark.
The predicted view exists only for comparison. A current authorized turn
and an independent speech receipt are required. Only the actual event
determines who receives the words.

Only a chosen journey can set a personal destination. An unambiguous
remembered landmark on the same level can suggest an available step that
reduces distance. The seat still needs a current legal action. A suggestion
cannot establish arrival, move a body, disclose hidden terrain or change a
quest. Waiting, changing plans and ending the trip remain valid choices.

Movement and speech have independent proposal lifetimes. The speaker's
position may advance along the expected trip while drafting. Delivery
requires a fresh check of the speaker, route, safety, contact and listeners.
The host draws listener links from direct words granted when the speech
committed. A later change of position never changes that audience.

A travelling remark can preserve an already chosen trip. Its next step
still requires the same continuing route in a fresh observation. An
intervening warning interrupts it. The host can ignore changes to a visible
traveller's coordinates for this personal exchange if audibility, identity,
contact and the rest of the objective still match. Ordinary proposals,
including guard handoffs, retain the checks on who can reach the traveller.

Hosted company speech carries no travel operation. A matching speech
receipt can retain an explicit route proposal only when a clear personal
declaration names that same unique place. The next observation rebinds
the proposal by name and location, checks the declaration again even
for older checkpoints, and applies the existing safety checks. A failed
match leaves the speaker free to choose anew. The host never replaces
the route with a guess from dialogue. The exploration path also drops
an inferred trip when it conflicts with an explicit follow-up.

A withheld heading creates no dialogue or movement receipt. The seat
stores a private reminder for the same position and target. A repeat
after reconsideration can still be intentional. The check applies only
to hosted drafts, preserving independent human and external agent speech.

## Check resolution

An attempt with `ask_dm` opted in may be resolved by the enabled campaign
operator on a live canonical run. An accepted AI ruling binds its model,
prompt version, seed, source page citations and scene hash to that attempt.
Replay uses the recorded command and trusted dice without contacting a model.
The resolution handler validates the actor's current origin, the scene hash,
live participant capabilities, visible conditions and voluntary help.
`CLARIFY`, `SUGGEST` and `UNSUPPORTED` finish the attempt without rolling,
choosing a follow-up for the player or applying the suggested action.
Stored clarification and suggestion records must include the corresponding
question or supported action before the player projection can read them.
The `adjudicate-2` prompt prioritizes unresolved player decisions over a matching
rule. Language interpretation is model-dependent. The kernel enforces the typed
result, so a clarification cannot include a roll or apply a separate action.
Historical `adjudicate-1` source records remain valid for replay.

## Perception and decision boundaries

The grid resolver counts both cells touched at an exact corner. For an event
anchored before a change, a sleeping observer who wakes during the event
needs a surviving body and position. Evaluate that observer's sensory profile
at the same post-event instant. Retain pre-existing grants as recorded.

An observation may narrow its grant mask. Retained values come from the
masked event, including nested boolean and numeric types. If the ordering
index is incomplete, order the entire observation set by event time with
the stable observation tie-break. A character's own reply consumes only
the matching conversation. Equal action labels for different targets get
distinct local references.

A policy receipt records who proposed an action. Autonomous commands carry
policy authorship. A `POLICY_ADVICE` proposal can be submitted by a human
with the ordinary controller checks and no autonomous step or retry number.

`tabletop.checks` stores one latest record per run and body in the branch.
The stable attempt event ID binds help, withdrawal and the final ruling to
one intention. A late response cannot resolve a later attempt. An idempotent
retry returns the original receipt. Earlier attempts and rulings remain in the
command history. No new database tables are required.

Player commands follow ordinary body control, initiative and action timing.
The DM resolves an existing proposal without taking over its author. Resolution
rechecks the participant's capability and origin, and any target or helper's
contact, mutual visibility and encounter membership. Withdraw stale assistance
or cancel and submit a new intention when circumstances change.

The command bus allocates randomness from the trusted run seed and branch
sequence. Direct rulings use no dice. A check rolls one d20, or two keeping
the higher with help, then applies the ability modifier and any trained skill
bonus. An opponent rolls separately. The check projection cannot change
other projections such as payment, health or party membership.

`tabletop.shipment.open` reserves one gold for the run. The manager can use
the campaign's validated opening placements for that exact company.
`tabletop.shipment.act` rechecks control, capability, contact or location as
appropriate. The run projection tracks discovered clues per actor, distinct
participants for cart repair, custody of each load and one settlement.
The paid state records light, supper and any full-recovery provisions.
Movement and speech alone cannot advance the cargo count.
Only the speaker's own choice can commit a line. A listener may follow a
reported lead without acquiring the interview, inspection or reward flags.

For a durable peer turn, the disposable view loads the body's entire branch
perception history including prior runs, with source events in sequence order.
It retains that body's run commands across control epochs for exact retries and
travel continuity. The usual identity checks, grant validation, projection
checks and command authorization still run. This partial view cannot write
replay offsets. Full hydration and snapshot reconstruction remain unfiltered.

The [Last Lantern host](LAST_LANTERN.md) uses the manager's normal API for setup,
NPC commands and session control. Seat operations use distinct A2A grants, offered
actions and fresh turn references. Its local checkpoint is advisory. The final
sheet checks the floor from each accepted movement delta and each current position.

Independent Last Lantern seats can process separate observations and submit
concurrently. A host reservation orders overlapping interactions. It grants
no authority to change a world. Initiative, physical eligibility, visibility,
controller epoch and the authenticated actor's fresh action menu still apply.
The speaker may propose one later noncombat operation from its menu. The host
remembers it only after a matching speech receipt and checks it again against
a fresh private view. An interruption, missing choice, changed health, new
conversation or ambiguous route returns the decision to that actor.

For a changed turn, the host tolerates the disappearance of older speech
only if the remaining nonempty sequence is an unchanged suffix and the
peer still identifies the same latest occurrence. Changed attribution,
a new occurrence, danger, a changed audience or a possible handoff can
invalidate the decision. Menus without a revision use exact comparison.
The peer still authenticates the controller and rebuilds the current turn.
These checks never extend a hearing grant.

In hosted escort and shipment turns, the automatic attempt is single use.
A failed observation or deliberation can preserve a reminder. If the actor
selects the same action again, the host counts it only after an exact
receipt. A route must still match a unique landmark and coordinates.
A changed leg or missing action retires the old plan. Uncertain dispatch
ends the attempt without a replay. The host's outcome log is diagnostic
and confers no permission to change the simulation.

An individual step can survive a changed turn when its private scene and
menu match. On a noncombat escort leg, a distant companion can also move
without cancelling that step. The host compares the observed bodies and
their status, origin, intended tile and adjacent squares, audibility,
escort state, coverage, threats and dialogue. The same direction must
remain available. Rolling experiences, memories and beliefs are outside
that step comparison. They remain in the underlying observation. A route
must still lead to the same visible goal via the same reserved first step.
The kernel checks the fresh authorized turn before accepting the step.

The hosted escort's optional `speak_during_step` field only supplies a
draft. A step and a remark require separate authorized submissions and
receipts. A rejected step alone cannot release the line. A speaker who
could choose speech separately can also select `also_if_blocked` for
a named personal aside. After a known movement refusal due to the local
scene or coverage, the host checks the speaker, question, visible
listener, voice, audience and job against a fresh view. Only a valid,
independently authorized aside can proceed to ordinary speech submission.
The option never applies to an uncertain result, a tactical handoff or
an unheard order. A rejected remark
leaves the step intact. The optional `meeting_plan` belongs to personal
working memory. Neither a meeting choice nor an invitation moves a body,
adds a guard or proves arrival.

The discussion scheduler can defer standalone dialogue while still
offering speech on a voluntary step. Event-time hearing, fresh turn
checks and control requirements apply to both paths. A changed remark
returns the player to the live menu. Its text is discarded. Hosted
attendance checks use the speaker's visible surroundings. Private
gathering progress affects pacing only and cannot authorize movement.

For escort speech, a selected volume must map to the exact current
`tabletop.dialogue.speak` action. The normal, loud and shout estimates
are advisory. A successful receipt proves that the speaker spoke.
Only event-time perception determines an observer's access to the words.
Reconsidering a proposed departure during a rally commits no action.

The escort uses a run-scoped private projection. `tabletop.convoy.open`
binds a traveller, challenger, route and invited company. A controlled
participant uses `tabletop.convoy.act` for a personal choice. Guard and scout
bonuses require a capable escort in range when the check resolves. Assistance
requires another present helper. A majority of those who joined can choose
retreat or surrender. No vote moves a player. A `tabletop.convoy.guide` step
checks the traveller controller, current revision, hold time, proximity and
movement constraints together. Its receipt records the actual position.
Rally is available beside the traveller only while they are at the
checkpoint with passage secured. The host can delay departure for volunteers
and the closing scene for late arrivals. Neither timer satisfies a required
rally, moves a player or supplies evidence that anyone arrived.

Keep three facts separate when interpreting a convoy replay. A join records
a volunteer. A rally records a deed beside the traveller at the crossing.
Continued proximity comes from the current positions of capable volunteers
and the traveller. A past rally cannot prove current proximity. The host can
suggest a return step or let the traveller call out, but only a committed
movement changes distance. See the [host workflow](API_AND_WORKFLOWS.md#last-lantern).

An exploration clue is optional. The host submits a configured quest and NPC
speech through separate authorized commands. Only the observing player can
choose an offered acceptance or claim on their fresh menu. The quest handler
rechecks contact, ownership, evidence and payout. Follow-up leads depend on the
committed claim. The host's pacing notes and the model's dialogue cannot qualify.

Continuing play retains the existing canonical world, branch and run. The new
outing starts at the current receipt sequence. Its encounter commands use the
successor session ID in their retry keys, so an earlier verdict or arrival
cannot close the new outing. Each character still requires its original grant.

The harbor chart uses roster coordinates and committed movement results. Replaying
an earlier frame changes only the host's view. Saying a destination spends a speech
turn and may establish a trip using the current observation's offered route key.
Each subsequent step requires a fresh menu. An interruption or threat cancels
automatic continuation. Search matches, captions and summary notes cannot authorize
movement, change HP, resolve a quest or satisfy an arrival condition.

The travelling-party host policy only proposes registered party, movement, speech
and combat actions. A companion threat requires both identities from the same
observation. A sound without an identified assailant cannot reveal one. The
aggressor must still be visible and on the observer's floor for a response.
The outing review verifies a post-encounter movement receipt and current position
for each pinned body on the same run. It never changes the character projections.
Completing a hosted session is a portal operation separate from ending a run.

Changing a provider affects future requests. A saved proposal or receipt keeps its
original provenance. A new built-in character reservation pins its model and a digest
of its endpoint and runtime kind. A retry after a provider switch cannot send the
existing brief to a different endpoint. API credentials stay outside simulation state.

AI creation dice are private, immutable character-builder inputs. A server seed
feeds the same generator used by the portal. The submitted priority permutation
allocates the fixed array. Neither the model nor the client supplies totals or a
canonical delta. Retries reuse the stored rolls, character ID and spawn key.
The ordinary typed spawn and controller commands establish play. A revision cannot
reuse the prior AI enrollment grant. A human stand-in and an independently owned
agent have distinct actor kinds and decision provenance.

An A2A decision carries one controller epoch, step and observed turn. The turn covers
the pinned binding, player-visible situation, live sheet and server-owned choices.
The client selects a choice by name and may supply a bounded line for a speech action.
The server resolves its parameters and persists the decision under the character executor.
Retry identity includes the turn and choice, independent of transport message IDs. At the
step limit the server can acknowledge an exact committed choice without restarting play.
Rewind removes the grant and leaves the restored controller paused.

Host continuation of an exhausted enrolled A2A seat reuses the typed controller
handoff and its idempotency record. The expected epoch identifies the spent window.
Only the new epoch can commit new actions. An exact retry from an earlier window
can still retrieve the committed receipt for the same enrolled character, run,
actor and branch. Neither renewal nor replay spends an action.

The peer's speech menu depends on its authorized actions and perceived company.
The same choices are bound into the turn and validated again at submission. Speaker
attribution pairs masked speech observations with names visible to that observer.
An offer to speak does not guarantee delivery. The kernel freezes each listener's
grant when the speech event occurs.

A peer journey is a destination attached to one decision. Each subsequent step
requires a fresh turn, an identified landmark at the same coordinates and an offered
movement choice that reduces Manhattan distance. The kernel checks the exact origin
at execution and applies ordinary obstacle rules. A missing destination, a changed
controller epoch or an unrelated accepted choice ends automatic continuation.
Speech, rejected movement and uncommitted receipts cannot advance a journey.

`tabletop.campaign.setup` commits the versioned definition, new entities, their initial body
resources, zones and existing-character placements together. The command requires canonical
operator authority and validates references against that branch plus the new cast. Its ledger,
event and outbox share the same atomic write. The event is operator-only and grants no sensory
observations. Replay applies the recorded deltas, including the private definition.

`tabletop.campaign.arrive` requires a canonical operator with `action.propose`,
`world.read.all`, `entity.control` and commit authority. It checks the installed campaign,
current default-zone origins and distinct free destinations before committing a batch.
The same placement logic updates the position and body projections together. The player's
previous movement remains in the ledger and the operator event grants no sensory access.

Faction plans record the controlled leader and scheduled time. The clock rechecks leadership,
territory, location and physical availability before debiting the faction's treasury. A successful
gather transfers stock into faction holdings. Clock receipts record processed plans and record
skipped work without applying costs. Setup, faction and stock projections stay
inside the same branch transaction and unaffiliated receipts hide the private deltas.

Petition submission requires a controlled follower. The command queues only a scoped reported
fact, the deity rule revision, and a simulated due time. Clock resolution applies the same
blessing mechanics as the typed divine command. It commits power and cooldown together with the
body effect and removes the effect at its absolute expiry boundary. Private divine projections
and scheduled outcomes are filtered from ordinary receipts.

The clock evaluates set pieces at their simulated openings and deadlines and when another
clock boundary changes their prerequisites. The resulting director evidence links each transition
to its committing event. A raid transfers regional stock to an available attacking faction and
raises the threat count in the same transaction. An embodied route choice requires a visible
informant and any authored attendance or party scope. The director records missed or conflicting
scenes and continues required world work. Clock outcomes and the private authoring projection
remain in the operator view.
Autonomous proposals use the same offer check and controller epoch as a human route choice.
Walking away is an ordinary move. Accepted human route evidence commits with the matching event
and can inform later choices in comparable circumstances.

The damage guard evaluates the locked branch state using simulated seconds and the current story
milestone. `NONLETHAL` caps an otherwise defeating hit at the damage that leaves 1 HP. The
ordinary attack or spell event describes that damage. `PAUSE` declines the physical action and
writes a clock pause and intervention record atomically. It advances the clock epoch, so even an
already leased tick cannot advance the paused world. The existing authorized clock configuration
replaces the stale queue entry on resume. The guard leaves health, mana, initiative and action
time intact on a pause. Policy configuration and paused attempts emit no sensory observations.

The campaign tool adapter checks the world manager's authority and branch lineage before dispatch.
It constructs command proposals with the bound actor and routes them through the kernel. It uses
the normal checkpoint and revision methods for lifecycle calls. Tool receipts carry the committed
command event and resulting state hash or the typed service result. A draining checkpoint or
revision is pending until its existing service reports that the boundary is ready.

The internal operator tool caller uses the campaign DM actor assigned to the request's world.
The kernel rechecks that world's capabilities on command execution. An administrator can enable
ordinary management and explicitly grant timeline operations. Tool discovery and execution use
the same conditional grant. Service decisions retain their own actor ID in committed receipts.

Operator tasks advance through the same typed tools as interactive calls. The worker checks its
lease and current world grant before a step. Command verification reads the persisted event and
command ledger for the same world, branch, run, actor and resulting state hash. A retried step
uses its original command identity. Task receipts and progress stay in a separate private store.

A delegated child is created only during the owning parent's active lease. The parent and step
number identify the one child assignment. PostgreSQL fences insertion to the active scope of
the parent and the same world operator. The child carries a fixed branch and run. Its steps
use their own kernel command identities and the parent verifies the child's persisted progress.

Operator planning pins the provider and prompt versions, seed, and inspected state hash to a
validated plan. A generated task also pins an outcome supplied by the authenticated manager or
derived from a supported instruction and authoritative starting state. The final active-branch
read must match the pinned outcome before completion. The kernel applies the normal world, branch,
actor and tool checks to every step. Recovered tasks resume the stored plan and verified receipts.

The campaign operator may reserve model planning work only while holding its current task lease.
The append-only reservation includes the world, active branch, live run, task, and lease revision.
It grants no authority to write campaign state. A retry cannot reuse a previously reserved lease
revision to call a provider twice. The final read returns `BLOCKED` when its poll budget is spent
and keeps the existing receipts. It records completion only after the requested conditions match.
Recoverable model failures requeue the unplanned task with a bounded attempt count and a
stable reason. The next lease performs a fresh scoped read and reserves its own call. A
typed body cooldown delays the same command under the same ordinal and idempotency key.
The next attempt checks the current grant, lineage, body control, and action readiness.
An explicit read-only instruction restricts the advertised and validated tool set to reads
on every planning attempt.

A typed unavailable target aborts the old command before it applies effects. A failed
`world.verify` check reads the authoritative state without committing a command. These are
replacement boundaries for the unfinished portion of a generated plan. Its completed
prefix, verified receipts, and required outcome stay bound to the task. Replacement commands
require the current task lease inside the kernel transaction in addition to ordinary world,
branch, run, and body authority.

Quest-route planning can simulate a bounded same-zone path in a working copy. Each compiled
movement carries the expected origin and quest. The kernel checks the body location,
destination, and active quest ownership again when executing the command. Quest readiness
comes from movement evidence recorded by the existing quest handler on the canonical branch.

The clock can store an arrival target for an existing body and zone, with optional coordinates.
A conditioned tick advances at most 60 simulated seconds and tests the position at each second.
It records the first matching second and pauses in the same commit as that movement. A body
already at the target pauses on configuration. Ordinary clock records retain their prior shape.
The authorized goal reader binds a single active snapshot to the receipt's hash and reports the
conditions actually observed.

Party creation and membership changes are typed controlled-body actions. Invitations freeze
the stated goal at issue and use the issue event ID as their identity. Accept, decline, and
reunion events retain their invitation ID, and reunion links to the previous departure.
Party projections commit atomically with the same event and receipt. The departure event
retains the personal reason for replay and inspection under the existing world authority.
Travel agreement is scoped to the exact plan event. Coordination commands change the charter and
the cache. Individual steps use ordinary movement, and cache exchanges commit the body inventory
or gold together with the party delta under one idempotency key.

An accepted role is scoped to current membership. Leaving clears the role and the body's
follow agreement. Each resident acceptance pins the goal it read and requires both the
invitation and the charter to still match. Changing sides requires separate exit and
acceptance events. NPC turns use the versioned resident policy and the normal proposal ledger.

Creature registration attaches a private `tabletop.creatures` record to an existing body.
An order requires the issuer's controlled body, an explicit handler link, adjacent mutual
visibility and a sound grant to the creature. The issuing event ID identifies the order.
One unanswered request can be outstanding per creature. The answer checks run, ID, expiry
and permission again. A follow step also checks its origin, the current order or travel link,
the companion's identified position and ordinary movement rules. Loss of sight stops pursuit.

Care spends one unit of food atomically with hunger relief and an individual trust memory.
Replaying a receipt spends nothing further. Actual death removes live links and pending
ownership or orders involving the dead participant. Memory and inventory persist through
death. Zero HP during death saves keeps the relationship intact.
Each simulated minute the clock advances hunger and fatigue for capable, otherwise idle
creatures, skipping existing resident routines and active work. It can consume a ration
from that body at four hours of hunger or reduce fatigue when ready. All changes use
the normal projection deltas and replay ledger.

Addressed speech requires mutual contact. A speaker can attach a single matching social
roll to the exact attempted words. The kernel writes the speech and the private record's
`voiced` flag in one command. The hearing grant includes the delivery cue only for the
addressed listener. Other hearers can know the line was directed elsewhere. Ordinary
unaddressed speech retains its previous shape. Only the listener's later authorized
command can change their party membership.

Migration 020 extends the append-only human-choice rows with a bounded support option set derived
from the body's validated observations and current scene. Source checks still require a matching
accepted human action in a canonical live run. The normal typed MEND command rechecks control,
visibility, range, health and mana before applying the result. Exact world, branch, run, player,
character and body scope determines which samples can train the profile.

Migration 019 stamps the resulting branch projection revision into new commands during their
existing atomic transaction. Handoff records capture the active revision under the same branch
fence. Character recap bounds are private. Recap is a perception-scoped read and leaves command,
action timing, authority, and replay state intact through resume and takeover.

Controller presence is operational state. An active human owner may update only the private
deadline at the existing epoch. The normal handoff fence remains responsible for replacing
authority after timeout. A paused campaign still fences autonomous actions, and a roster seat
change clears its old presence policy and deadline. Presence and handoff publish no sensory event.
The durable store reads its deadline clock from PostgreSQL under the existing transaction.

Migration 017 stores a cadence bucket within the current append-only human choice evidence.
The existing source guard requires accepted manual same-branch speech for the new evidence version.
No speech text is duplicated into the training row. Cadence affects expression of an already
selected speech intent; the ordinary command still authorizes speech and freezes hearing.

Private `sim.command_log.input_origin` identifies the decision source independently of the actor
executing it. Stand-in and NPC origins require a character-policy command with a body, epoch,
and step. Existing actor, run, grant, and control fences still apply. Migration 016 preserves
legacy rows. Human preference readers retain their original positive-evidence rules.

Autonomous proposal validation compares the controller epoch, step, and retry attempt under the
same lock as command resolution. A handler's rejection records the evaluated revision for the
runner. Only a newer revision permits replanning at the same step. Committed idempotent receipts
remain available after the controller has advanced.

Personal plan progress derives from the accepted command ledger and its linked private decision
receipt. A step still executes through the ordinary typed command and its current physical
preconditions. The plan receipt records intent, needs, and provenance for the next decision.

Deliberation returns one eligible action name. TableTop DM supplies the typed parameters from its
trusted action catalog. The command layer rechecks current control, authority and physical rules
before publishing state or evidence. Private decision traces retain model usage and fallback codes.

Scheduled replies reuse `tabletop.dialogue.speak` and event-time physical hearing. The runner
attaches the exact same-run speech cause and correlation built from the body's authorized
observation. Scheduling metadata stays in the private proposal receipt.

Narration is derived after commit. Each line identifies the world, branch, run, source event,
and, for embodied views, the matching masked observation. Creating or reading a line leaves
canonical state, character knowledge, and replay unchanged.

Recovery reads the existing committed action ledger. It recognizes only contiguous successful
controller steps in the same actor, run, body, and epoch. Speech recovery follows causal links
only through speech in the current body's validated observation window. Recovery changes eligible
proposals and private controller status through the existing fenced workflow.

Run locks for proposal storage, binding and handoff admit foreign-key references from canonical
commands. Clock commits can finish while a proposal waits to acquire the branch lock.

Clock leases and retry delays are operational metadata outside replay state. The repository
locks pending work under the branch lock and checks its run, executor, epoch, step and lease.
The ledger redacts lease tokens. An idempotent retry returns the original receipt before
checking the current queue.

The outbox ID orders committed events within a branch. Its first unpublished ID is the
projection boundary for that branch. If processing stops after writing some observations,
their exact event/body identities let the retry finish without applying them a second time.
Bounded startup recovery and post-commit projection share this queue with the dedicated worker.
The character proposal path checks the frozen grants against the body's projected observations.
Human input still runs during projection lag. Its physical movement evidence uses the locked
pre-command scene, and evidence that depends on pending observations is omitted.
Delayed writes can use a current world-scoped projector grant when the event-time controller
loses control. The stored observation still uses the event's frozen witness and perception mask.

HTTP private-receipt inspection reads current durable capability through
`sim.has_world_capability(world_id, 'world.read.all')` with transaction-local `app.actor_id`.
This existing RLS primitive checks the exact world and active actor. The API's cached actor model
cannot grant private presentation after another process revokes access. The read changes no
canonical result, seed, cost, receipt or replay state, including for an idempotent cached retry.

Canonical command results retain all quest/offer deltas for persistence, retries and replay.
The HTTP receipt is a separate projection: actors without `world.read.all` in the exact world
receive no private quest/offer delta records. Public result models already exclude source/target
metadata. Presentation filtering is pure and applies equally to original and cached receipts;
it cannot alter committed state, evidence, resource costs or replay hashes.

`tabletop-quests-2.1.0` derives quest progress from committed outcomes. Manager-only `quest.configure` validates
same-branch giver/target references and reserves defined gold/items from the giver. Controlled
`quest.accept` pins the owner; MOVE, unique-target DEFEAT, exact-counterparty/item TRADE and
new clock-owned WEED outcomes update evidence only through the authorized handler wrapper.
All objectives of at least one authored approach must be satisfied. Historical work, raw client claims, unrelated bodies, failed actions
and retries cannot increment progress. Source command IDs stay private, while recorded physical
and quest deltas replay together. No later narration or current perception reinterprets evidence.
`quest.claim` requires READY status and a capable authorized contact, using current encounter and
readiness. Both participants reserve six seconds and receive normal rest interruption. The reward transfers
only once from reserved funds/items, without minting. Manager `quest.cancel` returns the reserve
once, even after partial work. `quest.advance` now accepts only a quest reference and acknowledges
recorded progress without changing it. Legacy self-reported `tabletop.quests` rows are not evidence
for the new contracts; old committed receipt keys remain readable. Active limits are 256 per
branch, 16 per giver and 16 accepted per body, without a lifetime completion quota.
Quest transfer uses an owner-issued offer and the named recipient's acceptance. The event retains
the offer ID. The accepted transfer changes the body responsible for the quest while preserving
the evidence rows and the original reward reserve.

`tabletop-trade-2.0.0` replaces caller-authored exchange terms with maker-authorized escrowed
offers. Controlled `tabletop.economy.offer` and manager-only `configure_offer` reserve available
items or gold; `trade` accepts `{offer_id, quantity}` with no price, direction or counterparty
override. Both bodies must be capable and adjacent in the same zone/elevation, with a physically
perceived maker and compatible encounter. Acceptance reserves six seconds on both bodies;
passive acceptance does not consume a separate initiative turn. Maker rest is interrupted.
Cancellation and clock handler version 1.5.0 expiry refund remaining escrow once. Active state is
bounded to 256 offers per branch and 16 per maker; consumed/withdrawn offers impose no lifetime quota.
Clockless quotes anchor their bounded lifetime on the first actual clock advance.

`tabletop-action-rules-1.2.0` resolves STR/finesse DEX modifiers and canonical training into melee
bonuses. The typed attack intent still supplies only a target; physical seeds are allocated by
the commit adapter. Manager-only `tabletop.body.configure` accepts bounded definitions without
healing, refilling or replacing inventory. `tabletop.equipment.equip` verifies registered owned
gear and uses the shared controlled-action wrappers, including incapacity, initiative, readiness,
rest interruption and atomic retry. Its sensory summary is in-world and sight-scoped. Canonical
live-sheet abilities/profile are distinct from the immutable authored starting card.

`tabletop-initiative-1.0.0` records start command/run provenance and a stable d20+DEX order in
`tabletop.encounters`. The same branch/run clock selects repeating six-second participant windows.
Clock progression is independent of connection or controller presence. Out-of-turn physical
attempts leave no writes, while per-body action costs still limit movement and resource spending.
Intermediate turn boundaries also constrain offscreen work. Existing active encounters cannot
overlap a body; outsiders cannot bypass the target's encounter through ordinary physical commands.
Historical order and physical seeds stay in the ledger; own-body readiness is the only new
player/cognition scheduling signal. Trials retain the same typed authority and isolated state.

`tabletop.rest.start` is an entity-controlled, intent-only action. It creates an existing Activity
without changing global time or replenishing resources immediately. The clock's isolated working
state applies `tabletop-rest-1.0.0` to both manual REST and NPC REST/SLEEP. Activity recovery metadata
records uninterrupted elapsed time and once-only hourly/eight-hour awards; the body's
`last_long_rest_seconds` enforces 86400 seconds between long-rest benefits. Missing capacities
produce no inferred refill. Independent conditions and death remain authoritative. Exact-boundary,
partition, restart, retry and injected-rollback tests cover the shared transition.

`tabletop.vitals` stores versioned death-save state beside canonical body/clock projections.
Damage-induced defeat records the kernel-allocated physical action seed. Indexed rolls use that
seed and the body identity, so command retries and different clock partitions cannot reroll saves.
New zero-HP damage adds failures; a melee natural 20 adds two. First aid is a typed controlled
contact action; MEND rescues living zero-HP bodies. No ordinary action clears a dead flag.
Clock expiry/recovery and physical bodies publish atomically; snapshots and recorded replay
already retain these ordinary projections. Clockless pending saves start on the first clock advance.
Pre-existing zero-HP bodies without a source record are not assigned invented old saves.

Saves occur every six seconds: 10+ succeeds, natural 1 counts two failures, natural 20 restores
1 HP. Three successes stabilize; three failures kill. Stable bodies with known positive maximum
HP recover 1 HP after one simulated hour. Permanent conditions are independent of this recovery.
Resolver 1.4.0 denies new sight/sound grants to dead or unconscious/zero-HP observers, frozen
at event time. Existing memories/grants remain historical; private save records never enter the
character scene/context. Terminal recovered records retain their final rolls for operator audit
and do not run again on later ticks. Own-body human introspection remains available. Rest and initiative
still require the remaining original C3 work.

`tabletop.entity.set_controllers` requires world-scoped `entity.control`, `mind.write.all` and
canonical commit authority. Its typed metadata changes, sensory-controller projection, fenced
runtime state, ledger and outbox share one commit. The command emits no sensory evidence.
It can finalize a roster seat inside an explicit same-actor database unit; in-process publication
waits for the outer commit. Nested failures make the unit rollback-only and cannot switch actors
or databases. Reference seat publication participates before state/receipt publication.

An invitation may suggest a character. The invitee's response changes table membership only.
The manager's subsequent assignment validates the current world grants and seat before publishing
control. A second pending invitation cannot retain control after the last active assignment ends.

`tabletop.map.configure` changes presentation only, with world-scoped entity-control and broad
world-read authority plus branch commit/proposal checks. It emits no sensory evidence and does
not move bodies, create physics zones or alter visibility. Maps remain branch-scoped and trial
changes remain isolated. Interface metadata is filtered after ordinary scene authorization;
models continue receiving the original cognition contract.

Durable experience readiness preserves immutable observation IDs created at six-decimal precision
when persisted grants/observations have four-decimal confidence. Compatibility requires the same
source event, body, complete frozen payload mask, event time and equivalent stored confidence.
Reference mode retains strict ID checks. No audience is recomputed and no evidence is rewritten;
existing observation validation still clamps confidence to the frozen grant.

The controlled-command action-time wrapper reads the branch clock and body's last readiness,
then appends a SET delta in `tabletop.action_time` only after an accepted handler result. Effects,
resource spending, wakeup, readiness, event and outbox persist atomically through both adapters.
Actions never advance the clock. A retry returns its original receipt before current readiness
checks; new distinct commands racing for one body serialize under the branch lock. Waiting raises
`BodyActionPending`, an expected runner suspension that consumes no step or failure budget.
Integer-second duration is six for physical actions and ceil(30/speed) with a
minimum of one for a five-foot move; zero-speed movement is rejected. Guard expiry is applied in
the clock's isolated working copy and emitted as ordinary body deltas. No-clock branches preserve
untimed behavior; clock-run mismatch rejects new actions. Speech, console interpretation and quest
bookkeeping reserve no physical time. Physical command versions record
`+voluntary-body.2.action-time.1`; camera modes use `+presentation.1`, clock tick/advance use1.2.0,
divine blessings use1.1.0, action rules use1.1.0, and the action catalog uses1.4.0.

`tabletop.condition.apply` requires world-scoped `entity.control` and `action.propose`, an existing
body in the branch and a clock belonging to the same run. Its strict request selects one of six
registered conditions and duration1..86400 seconds, never an expiry or canonical delta. At most
32 independent timed sources can be active on a body; duplicate receipts remain readable at
capacity and after expiry. Timed records are distinct from permanent conditions, so removing one
source cannot erase another. These operator configuration events do not create sensory evidence.
The body's own allowlisted live state can still report its current physical conditions.

Clock advancement anchors legacy blessings at the prior clock time, then advances through all
due weather/effect/readiness boundaries. It accrues blocked intervals without voluntary work,
expires due sources and reconciles zero elapsed time at the boundary. Existing positive-health
requirements remain for activities and attendance; a missing HP field cannot fabricate work.
All intermediate changes remain private until the complete typed clock result commits atomically.
Historic deltas and receipts are not rewritten.

The portal rejects bound-card resource/world edits before any metadata/history save, including
mixed requests containing permitted identity changes. This is not a second physical mutation
handler: live changes still require typed authorized kernel commands. Initial unbound-card stats
remain authored setup; editing a bound card's identity does not heal, equip or relocate its body.

The character live-state endpoint is read-only. Its pure projection accepts only a matching
canonical world/body, exposes an allowlist of physical resource fields and never copies arbitrary
public-state keys, entity secrets or card backstory. No command, ledger event, outbox record or
portal resource synchronization is produced. An unbound card is explicit AUTHORED; a missing bound
body is unavailable rather than a stale-card fallback. Kernel commands continue owning live effects.
The sheet derives initiative from live dexterity and uses the action rules for training,
applied proficiency and learned spell values. Death-save counters exclude roll history,
seed and command identifiers.

The registered voluntary-action wrapper rejects zero-HP, defeated, dead, stunned, unconscious
and paralyzed bodies. Ordinary sleep is distinct: captured CHARACTER_POLICY actions suspend
without a control step; a human action may wake only if its handler succeeds. The handler sees
an isolated awake evaluation view, and an appended delta commits wakeup atomically with effects.
Legacy bodies lacking an HP field remain eligible for non-combat voluntary actions; combat/spells
still require explicit positive actor HP. Dead markers remain authoritative even with stale positive HP;
ordinary healing does not clear them. New damage-induced defeats follow the death-save rules above;
ordinary healing can rescue a living target at zero HP but cannot resurrect a dead one.
`BodyIncapacitated` is expected runner suspension, including a condition acquired during model
generation before commit. Waiting does not spend controller steps/failures or disable autonomy.

`cognition/decide` CHARACTER mode is proposal-only and shares the entity-scoped trusted builder,
authorization, projection barrier and receipt identity. It cannot accept caller situations, actions,
personas, seeds or planner/provider overrides. Its authenticated actor remains subject to exact
world/branch/run/body authority. Legacy EVALUATION mode retains privileged caller-authored input
for SIMULATED_PLAYTESTER personas; it does not provide live character knowledge.

Random mechanics declare `uses_randomness` in their command definition. Both commit adapters
derive a 63-bit action seed from the RNG policy version, recorded run seed, next committed branch
sequence and command type. Failed commands publish no sequence advancement; concurrent commands
serialize; receipt retries allocate nothing. Non-random commands also advance the branch sequence.
Legacy null run seeds resolve to zero, which is recorded in each proof; new omitted run seeds are
stored as zero. Actor/run UUIDs and caller text/seeds do not influence mechanics RNG. Independent
runs with equal seeds and command order intentionally share random numbers for comparisons.
The handler receives the action seed; the original proposal/event seed retains policy provenance.
The private canonical result stores the typed proof; frozen physical observations do not include it.
Standalone canonical buses require a trusted run-seed reader. Only isolated low-level trial harnesses
may explicitly inject handler seeds; application-backed trials use the same allocator as live play.

TableTop DM is one domain-neutral simulation system with three execution modes:

```text
                         Simulation kernel
                                |
              +-----------------+-----------------+
              |                 |                 |
          Live world        Population        Evaluation
          persistence       distributions     snapshot branches
          active minds      cohorts           simulated players
          tabletop play     background state  normalized facts
```

Tabletop is the first domain pack, not the definition of the kernel. Persona, cognition,
population, and experiment packages do not own canonical tabletop state. Every domain action
enters the same validated command boundary.

## Conceptual provenance and independence boundary

[MatrAIx](https://github.com/MatrAIx-ai/MatrAIx-Persona-8B) is credited as a source of conceptual
inspiration for several evaluation methods: constrained persona definitions, seeded and stratified
sampling, reproducible trials, task-specific verifiers, normalized trial output, and cohort-level
aggregation. TableTop DM reimplements the useful general ideas in its own architecture; it does not
integrate the MatrAIx application.

The boundary is explicit:

- no MatrAIx source code or runtime imports;
- no MatrAIx package, Git submodule, service, model, dataset, or schema dependency;
- no Harbor stack, MatrAIx frontend, or MatrAIx deployment component;
- no requirement to install or run MatrAIx;
- no claim that synthetic cohorts replace evidence from real people.

MatrAIx is primarily simulated-user evaluation infrastructure. TableTop DM is a persistent,
deterministic world kernel with tabletop, cognition, population, spatial-perception, and isolated
scenario domains. The attribution explains where some evaluation concepts came from without
implying shared code, shared runtime, or repository coupling.

## Required object separation

- A **user account** is a human login with profile data and global/world role grants.
- An **actor** is the world-scoped authority that proposes or observes simulation activity.
- A **PersonaBlueprint** is a versioned identity with dimensions, derived traits, provenance,
  and validation.
- An **EmbodiedEntity** is branch-scoped physical state such as location, health, inventory, and
  controller.
- A **MindState** holds an entity's mutable observations, beliefs, memories, relationships, and
  decision history.
- An **AgentRuntime** is the deterministic policy, planner, model provider, replay fixture, or
  human operator currently producing proposals.

Changing a runtime does not change the persona. An event becoming canonical does not make every
observer know it. Narration does not become state. A platform role does not implicitly grant
authority in every world.

Persona purpose separates an in-world `CHARACTER` from a `SIMULATED_PLAYTESTER`. A character's
compiled identity and trait prompts exclude tabletop/interface preferences and player onboarding
or GM relationships. Purpose is persistent and versioned; switching execution runtime never
changes it. This filter does not authorize arbitrary situation text or establish which lore a
character knows; trusted live context and knowledge-scoped retrieval remain separate boundaries.

Read-only character-context assembly now validates stored experience against the same branch's
source events and frozen physical grants. It cannot promote operator summaries into sensory
facts. The model-facing situation excludes ledger/controller/timeline metadata. Caller-authored
decision requests are restricted to privileged playtester evaluation; character requests fail
closed to caller-authored live situations; trusted proposals resolve pinned authored identity and
the server-owned movement catalog before deciding.

## Constitutional order

Checkpoint holds are private world-operator control over a single canonical branch. The hold
records an exact projection and event boundary under the branch fence. A held branch can replay
an authorized committed receipt. New canonical actions, control transitions and worker action
dispatch wait for release, while already committed perception work can finish projecting.

The durable capture path checks the held projection hash and ordered ledger prefix together with
the full subject and runtime inventory under one database snapshot. Publication records a private
append-only manifest for the chosen boundary. The manifest's component digests and source pins
validate the exact archive across retry and restart.

An automatic checkpoint uses a preconfigured world-operator rule and a committed event. The
same transaction records the rule, source event and held cut. The runner's retry reuses the held
request and its archive receipt, then releases the branch only after verified publication.

Retention can retire older released scheduled archives under the active operator policy.
The newest verified copies, manual captures, and pinned archives remain available.
Retirement commits before any file cleanup and preserves the original manifest and ledger.

The durable canonical write policy requires the branch selected by the world's continuation
pointer. Clock work also selects that branch. Authorized retries may read the existing
receipt from an archived branch. Trial commands retain their proposal-only scope.

Preparing a revision verifies the source and hashes a paused candidate. The prepared
request remains private and leaves canonical state, worker leases, and the current epoch intact.

Preparation also verifies that subjective references belong to the retained causal cut.
It rekeys the historical witnesses and mind rows together. It leaves the archived mask
and the perceived content intact and assigns no fresh request keys to the retained events.

The authoritative revision transaction fences the prior continuation and writes the paused
successor, replay baseline and receipt together. Transaction-scoped restore authority allows
only that operation to retain historical authorship. It ends before new actions can commit.
The versioned restore hash covers run references in initiative, trade, recovery, action
timing and timed conditions. Committed history keeps the source identifiers and randomness.

Corrections record selected physical deltas with an operator-only reason. They require
the paused restored run and an exact projection hash. Both direct and preplanned
corrections apply the entire batch to an isolated candidate and validate body health
limits and spatial records across that candidate before saving deltas or a plan.
A resurrection is a separate physical event. It clears death state and pending death saves
within normal body limits, keeps earlier committed consequences, and uses frozen spatial perception.

Preplanned corrections are applied inside activation through the same typed repository.
A deferred database check binds the committed deltas and event to the prepared projection
hash before the canonical pointer becomes visible.

The resume transaction advances controller epochs, rearms due work through a typed clock
command, and commits the live run status with its retry receipt. A write to an archived
canonical branch fails even when submitted by an older asynchronous worker.
Derived narration inserts take the same branch lock, including when a request obtained its
observations before activation. Existing archived narration remains available for operator audit.

Character proposal generation is an operational read/decision path, never canonical mutation.
It accepts no client-authored fiction or candidate actions, resolves an exact CHARACTER binding,
requires actual body control and scoped command capabilities, and waits for dependent perception
projection. Immutable receipts/decision traces preserve server seeds and policy/context/catalog/
compiler/persona provenance. Retry keys are scoped by world/branch/run/body/actor.
Only normal command submission can apply the proposed action, after current kernel validation.
Proposal receipts are not execution leases and must never substitute for future controller epochs.
Policy advice is labeled CHARACTER_POLICY and cannot become human behavior ground truth.

Managed execution requires the current controller epoch and authority. HUMAN ownership and the
autonomous AGENT executor remain distinct. Autonomous proposals carry CHARACTER_POLICY authorship,
epoch, and expected step. The kernel validates inside the mutation lock, before the handler; one
transaction commits action/event/outbox and advances step/budget. Private handoff takes the same
lock and increments the epoch, fencing in-flight work. The API never upgrades old managed commands
by stamping a new epoch. No handoff is sensory. These controls apply to canonical LIVE runs;
complete campaign checkpoint/timeline restoration must eventually restore and fence them too.

1. A human, policy, planner, or model creates a typed `CommandProposal`.
2. The registry resolves a stable command contract and validates parameters.
3. The kernel checks actor identity, world/run/branch lineage, capabilities, entity control, and
   branch eligibility.
4. A deterministic handler returns a result and explicit state deltas.
5. Deltas commit atomically to one branch projection.
6. The command, result, resulting state hash, event, and outbox record are appended.
7. Observation, belief, memory, relationship, metrics, or narration may be derived afterward.

A rejected proposal leaves no partial state. Retrying the same actor/run/idempotency tuple
returns the original committed receipt.

## Acceptance properties

Typed world-clock configuration, advance and ticks mutate the existing branch projection. A tick
rechecks executor/epoch/step and LIVE run status in the command transaction. Scheduled weather,
activity progress, body outputs, next clock step, command/event/outbox either all commit or all
roll back. Exact retries return the original receipt after pause; new stale work is rejected.
Configured clock pause also fences unattended character proposals inside the mutation lock.
No arbitrary queued model command executes, and no viewer is required for offscreen progression.

Optional dialogue generation proposes text only after policy action selection. Bounded network
and schema failures use deterministic fallback. Accepted text/model/prompt/source metadata freeze
in the existing private receipt before submission. Retries reuse that receipt. Speech carries
empty claims and cannot apply another action or world delta. No provider is active by default.

Guard consumes its defensive benefit once. Melee resolves registered owned equipment, body
bonuses, poison/fear disadvantage, reach, current sight/zone and incapacity inside the mutation
transaction. Both spell aliases resolve learned registered definitions and recheck mana,
range, sight, zone and eligible living targets; rejection consumes no mana or health. Rule version
is recorded privately with the canonical result, outside physical perception masks. A retry reads
its original scoped receipt before current schema normalization, preserving committed old-contract
requests. Migration 010 retains human choice source/origin/RLS rules; these stricter rules require
no additional migration. Logical action seed allocation and full combat time/lifecycle remain open.

Speech/combat training records only accepted untraced human actions whose selected action existed
in the locked pre-command perceived catalog. Operator, stand-in and submitted-policy actions are
excluded. Attack evidence has physical event-time perception grants. Hidden or unprovoked bodies
are not autonomous melee targets; no candidate reads hidden armor, hit probability or health.
Basic attack parameters come from the server contract, never copied damage modifiers from history.
Context `character-context-1.2.0` orders known observations by canonical event sequence; provenance
remains private even when timestamps tie. Existing movement-profile versions remain readable.

Private human movement evidence commits atomically with its accepted source command, event and
outbox. Retries add neither another action nor another sample. Its input-origin field is independent
of controller authority; traced advice, autonomous executors, automation, rejected commands and
legacy unknown-origin records are excluded from human preference learning. Behavior provenance,
confidence and contradictions remain outside sensory payloads and model-facing situation text.
Profile reconstruction uses only the exact current world/branch/run/body/player/character. Complete
rewind of this evidence alongside all campaign state remains part of timeline revision work.

- Schema version + seed + fixed dimensions always produces the same valid persona.
- The same persona, policy, state, seed, and runtime assignment produces the same deterministic
  decision trace.
- Two observers may derive different beliefs from the same canonical event.
- Relationship changes retain immutable before/after vectors and a visible same-branch source
  event.
- Population cohorts are checked for feasibility and declared distribution tolerance.
- Population lifecycle transitions remain bound to their original world and branch after
  restart.
- Trial branches originate from immutable snapshots and cannot write canonical projections.
- Snapshot 2.1 freezes entity metadata alongside one projection boundary. Nested restoration uses
  that frozen source, and metadata changes alter snapshot identity without altering replay hashes.
- Controlled relationship changes derive their classification from the source entity's frozen
  physical mask. Raw event access alone does not establish a perceived promise, rescue or insult.
- Learned-lore retrieval and conversation use the same validated body/branch evidence and pinned
  starting claims. Global public lore, operator knowledge and broad scene authority confer no
  character memory. Recollections stay subjective; they do not alter canonical truth.
- Event finalization suppresses physical emission and audience resolution for non-sensory
  operator/director/evaluation/checkpoint records, regardless of a supplied emission builder.
- Generic scenario jobs retain checkpoints, trial event envelopes, verifier facts, normalized
  metrics, and reports after restart. A queued generic launch fixes the snapshot before
  dispatch. The worker reserves a distinct trial attempt for each cohort execution so jobs
  sharing a scenario, persona and seed cannot overwrite each other's trial ledger.
  An explicit retry reruns the cohort from the pinned snapshot with the original seeds.
- Calibration review and deployment promotion are separate actions.
- Public entity projections never expose secret state.
- Tactical, third-person, and first-person controls operate on the same commander, squad, weapon,
  health, enemy, and branch state; renderer frames remain perception-scoped.
- Synthetic outputs remain labeled hypotheses rather than evidence about real people.

## Supporting documentation

Character identity bindings are versioned controller configuration, like runtime assignments;
they do not mutate world truth, grant body control, or enter the sensory ledger. A binding pins
immutable authored content and a `CHARACTER` compiled profile to exact world/run/branch/entity
lineage and an existing mind. Rebinding preserves subjective history and runtime selection.
Authored starting claims stay outside canonical facts and learned evidence. Future autonomous
execution must resolve this binding and still submit authorized typed kernel proposals.

An accepted command's scene-refresh cursor is operational metadata, outside the character's
situation and evidence hash. Checking readiness reads the original event-time perception grant
and subjective projection; it does not resubmit the command, mutate a mind, recompute an audience
from current location, or expose canonical payloads. An unperceived action needs no fabricated
experience. Durable scene/context hydration is request-local and leaves projector caches intact.

- [Architecture and invariants](ARCHITECTURE.md)
- [Network and deployment diagram](NETWORK_AND_DEPLOYMENT.md)
- [Battlefield control modes and renderer hooks](BATTLEFIELD_CONTROL_AND_RENDERER_HOOKS.md)
- [API and user workflows](API_AND_WORKFLOWS.md)
- [Operations](OPERATIONS.md)
- [Testing](TESTING.md)

The visual product direction is captured in
[the simulation-kernel concept](design/simulation-kernel-concept.png). The running React client
and typed API contracts are authoritative for interaction behavior.

## Population binding and continuous routines

Activity timing and resource accounting are canonical clock outputs. A runnable activity's
`due_seconds` is its expected completion given uninterrupted progress. A waiting or cancelled
activity has a null due time, and a completed activity retains its actual completion second.
The kernel records food consumed, work produced, and recovery as cumulative per-activity
amounts. Body projections remain authoritative for balances. When a clock command replaces a
phase, its accounting goes into the same committed clock event. Replay consumes the recorded
deltas and never grants an output a second time.

When an NPC routine suspends a phase, the kernel records the trigger and exact simulated
second before switching. The replacement records its own cause. A resumed phase carries that
history forward while its current wait reason clears.

Daily planning uses the existing typed routine configuration and fenced clock command. Its
bounded intention menu and private `planner` metadata are not additional authority. Actual goal
time, route steps, needs, daily resets, choices and canonical effects commit atomically with the
receipt; exact retries cannot fulfill an intention twice. No network/model callback runs under
the clock lock. Goal selection reads own physical needs and approved local destinations, never
arbitrary private mental state. Optional motivation reads only the bound body's authorized,
event-grounded subjective context and pinned CHARACTER traits. Its typed, scope-checked input
records the policy/compiler/persona versions, deterministic seed, semantic input hash and source
evidence IDs privately with the routine projection. The wrapper refreshes these inputs under the
same command lock before execution, and the normal transaction commits them with effects, receipt,
event and outbox. Failure rolls everything back; exact retry and replay retain the original inputs.
Current private DM notes, secret state, unsourced beliefs and unheard claims are not policy inputs.
Priority/distance/ID ordering, fixed retry boundaries and preserved
partial phases make outcome independent of tick partitioning and human viewers. Midnight resets
daily fulfillment only; it cannot refill inventory or erase body fatigue/health/work.

`tabletop.population.bind` is a canonical-only command. Its internal binding instruction is excluded
from public result JSON. Durable execution locks and verifies the source version/content hash in
the same transaction as its projection, command, event and outbox. Migration 011 freezes that
source after binding and rejects stale legacy transition inserts. Generic consequence promotion
cannot create, remove or rebind population identities; live lifecycle changes may still be promoted
from trials. The source member parameter is redacted from the command log. Reference validation
runs before publishing under the command lock.

`tabletop.population.level` and `tabletop.routine.configure` support canonical and isolated trial
branches with normal world capabilities and version checks. Bound member/history projections omit
stored world/branch IDs and resolve them from the current branch when restored. The canonical
body is the single physical resource owner; lifecycle changes preserve work and never copy balances.

Clock advancement updates routine phase, activities, needs, food consumption, work output and
relevance transitions atomically. The initial policy is `npc-routines-1.0.0`; stable phase IDs and
ordered completion/need/weather boundaries produce identical results for coarse and split advances.
Food is spent once when a meal completes. Zero food, rain, displacement and incapacity wait without
awarding unavailable work. Routine ownership excludes simultaneous manual activity ownership.
Reconfiguration is an explicit replacement; disabling cancels managed work. There is no new worker
or wall-clock progression path outside the existing fenced world clock.

The opt-in life plan extends this policy to `npc-routines-1.1.0`. Shared physical event boundaries
cover travel steps/arrival, daily sleep/wake, hunger/fatigue and social deadlines/completion.
Each clock command atomically commits positions, needs, suspended work, routine phase, obligation
progress and relevance. Retrying a clock receipt cannot move a body, spend food or award attendance
again. Travel uses the manual movement helper, a stable bounded A* route and current collision checks.
Relevance is reconciled at actual movement boundaries even within coarse clock advances.
The character runner and shared command resolver use that same physical rule for enabled,
population-bound NPC routines. Detailed autonomous actions require current `ACTIVE` relevance.
The resolver checks the current branch before executing a new action. An offscreen body follows
its persisted routine while the controller defers its next poll without spending a step or adding
a failure. An authorized idempotency retry resolves its original committed receipt.

`tabletop.obligation.schedule` and `.cancel` use normal world management capabilities and lineage
validation on both canonical and trial branches. Cancellation checks occurrence. Plans and obligation
records remain private; they do not grant character knowledge or fabricate dialogue/relationships.
Sleeping is canonical bodily state. Action handlers recheck it at execution: a stale character policy
is suspended with `BodySleeping`, while an accepted human action wakes its own controlled body in the
same receipt. Sleep does not change actor/persona/card identity or controller epoch/step.
