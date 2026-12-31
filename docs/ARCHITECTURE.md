# Architecture and invariants

## Concurrent behavior in opt-in reference games

The [continuous simulation](CONTINUOUS_SIMULATION.md) separates a private schedule
per identity from a projection of physical activity per controlled entity and run.
An owner thread applies due actions through typed A2A calls while workers deliberate
independently. Only released fragments reach spatial perception. Event grants are
frozen at emission. An observer can discover a visible job in progress without
receiving its owner's goals or a history of earlier words. The offline host replay
contains multiple perspectives and must remain private.

The [private intention journal](CONTINUOUS_SIMULATION.md#continuity-of-thought)
stores what an actor remembers separately from current willingness to pursue it.
Only this actor's A2A observations can advance their hearing revision. World
updates outside hearing range cannot invalidate a draft. Demand-driven workers
return proposals independently to a single owner of the reference simulation.

## Independent activities

### Optional activity scheduler

New escorts can use a host-selected scheduler alongside Step 76. Each
seat has an independent deadline and at most one controller worker.
Only direct speech grants wake listeners. Grants coalesce while the worker
is busy. A resting result consumes that signal on the next dispatch.
Submission backoff, controller readiness and pending perceptions remain
binding. A completed background draft or DM decision can wake the scheduler
before the next poll. A blocked completed draft cannot spin the scheduler.

The controller may supply a communicative purpose, a visible listener
or group, a short subject and optional wording in one response. While
another speaker is using the conversation, an actor can step and retain a
subject for later. Each private conversation belongs to one controller.
The host keeps at most six interrupted purposes. A fresh decision can
resume, defer, withdraw or introduce a new subject. A resumed purpose
keeps its original subject and listener. The wording must be chosen anew.
The host assigns no topic, destination or line of dialogue to the player.

An activity player can address a group, a visible companion or the traveller
and allow passersby to overhear. The host carries the intended name
alongside the audience choice through a step, preflight and any definite
turn refusal. It checks the listener's observer-scoped identity, level
and likely hearing at the selected volume in both observations. The
player's choice changes which bystanders may interrupt a line. It never
selects who receives the broadcast. See the
[escort comparison](verification/last-lantern/continuity-81.md).

### Speaking turns for new activity escorts

The host pins a speaking-turn flag at the start of an activity escort.
Each speaker starts with a monotonic timestamp taken before observation.
Before a player chooses a listener, a fair turn checks the player's own
availability. A pending reply to the only available partner can wait.
After a response is ready, the host checks the speaker and their chosen
listener under a short lock. An open party call includes companions in
estimated clear range. An NPC answering a question shares the floor with
the asker. A directed remark may reach other people without reserving them.
Each winner can submit one line.
No waiting speaker is selected in advance. The lock is released before
I/O. A failed attempt releases the turn, while a confirmed line reserves
those participants for a reading interval. Old timestamps remain ineligible
even if a draft returns late or was carried by a step. The controller
chooses again with a fresh observation. Independent groups do not share
the speaking turn. Movement keeps its normal command checks.

For new activity tables, only controllers currently considering speech
can cause a short wait. Overlapping bids share a deadline up to 700 ms
from the first bid. Credit for missed opportunities is capped at two
and expires after 35 seconds. The last successful speaker gets a temporary
disadvantage. A stable hash of the session ID, audience activity count
and actor breaks ties. Only an actual eligible proposal can win.
Passing or choosing movement releases interest. Urgent standoff and
combat speech bypass this wait. No movement reservation is held.
The host discards credits and counts on restart. Private observations
and canonical hearing remain independent of this scheduling hint.

Only the host knows the private occurrence and speaker handles behind
`original` and `latest`. The language model receives the available
speaker names, masked words and an indication of whether each question
is directed at the character. It can choose which one to address or
leave both aside. The choice is independent of the turn admission check.
No model request is kept in a FIFO speech queue. No turn survives restart.

### Interruptions and waiting

In fair activity escorts the host can offer a cut-in for a line already
present in the player's masked reply options. It checks the latest identified
occurrence for that speaker in the hearing window and matches the speaker
and text digest against a local reading interval. The model sees only
the eligible reply labels. The worker retains the interval object and
checks it again under the bid lock. Only a committed line opens an interval.
A pending write involving the interrupter, their own active voice or
replacement of the selected turn blocks the cut-in.
Where receipt IDs are available they must match. With observer-local
handles alone a repeated signature is ambiguous, so the controller
withholds that cut-in. Ordinary conversation remains available.

An interruption claims the interjector's voice. Several people can
react to the same speaker and can themselves be interrupted. An open
social remark, story or performance does not reserve its listeners.
The first speaker gains temporary bid credit after a cut-in. An unused
opportunity that ends during inference goes through normal competition
if the same turn is still current. Another speaker's turn cannot inherit
the old permission. Hearing and the original line remain unchanged.

A new hold retains a private purpose in the same six-item conversation
store. It schedules no speech. While a participant is busy, walking
decisions do not consume that purpose's offers. An explicit deferral moves
it behind other pending topics and resets the three-offer limit. A walking
worker may reconsider an eligible thought on the same leg even without
new dialogue. Reconsideration still requires an identifiable listener,
applicable stage and any selected source. Handoff or shutdown clears it.

An unfinished speech turn has a separate cue linked to the speaker's
committed phrase. When the speaker hears a new line during that phrase,
the host offers a silent decision to continue, defer or withdraw. The
cue only includes words after an unambiguous own occurrence in the same
masked window. A missing anchor or misaligned window supplies no new
words. The next phrase is a fresh proposal. A speaker can return to a
paused public story while reacting to someone else, but only an explicit
link and successful delivery retire that story. A private reply cannot
be transferred to another listener. Unfinished phrases share the six
topic limit but survive the ordinary three-offer expiry. A paused
statement can continue from the speaker's own phrase even after the
source leaves recent hearing. Its original listener binding still
applies. It never creates a new opportunity to interrupt an old line.

Walking controllers can use the existing background worker. Private
decisions never reserve an audience or generate a speech receipt.
The performance option models phrases in the existing text channel.
There is no synthesized audio or word-by-word revocation of a receipt.

### Concurrent steps and speech

The host checks the original choice against the latest private view.
If an escort move fails the local scene or escort comparison, a second
check can account for a recognized companion walking off the two step
tiles or a visible traveller advancing one tile. The latter requires the
same leg, the same guards near the traveller and an approach that closes
the gap to both positions from outside guard range. The check preserves
changes in control, danger, the actual destination and other job facts.
It compares temporary copies. Only the latest actual turn can be submitted.

An accepted step can carry a separate proposal to speak or listen.
The speaker's original view stays attached to the proposal even when
movement was rechecked. A request to listen can wake that seat during
physical recovery when the controller is eligible for speech. The player
can then speak or pass. Delivery still requires a fresh speech receipt.
The scheduler neither invents a line nor orders another player to move.

### Optional public remarks

Last Lantern offers the same `company_ok` choice for ordinary escort
speech and paired steps. An explicit true value permits a social remark
to survive unrelated movement among known companions. The host carries
the choice through the private observation check and final dispatch.
Stationary speech requires the speaker to stay in place. A named aside
requires a unique, recognized listener within likely clear range on both
observations. Swapping a name onto a different body invalidates the line.

A second, explicit `open_air` choice allows changes in distant onlookers,
including unidentified people. It requires `company_ok` and a recognizable
companion in clear range. The host checks each observation independently
and ignores only incidental bystanders beyond half the selected voice's
unobstructed range. It never links an unidentified presence to a later
name. Nearby strangers, named subjects, the traveller, injury and new
warnings still matter. Replies to a pending question and personal lines
cannot use this exception. A question to the company remains a question
to those who hear it.

The choice cannot grant hearing, alter the audience reservation, opt a
handoff out of coverage checks or excuse an intervening warning. The
engine still freezes actual hearing when speech commits. The private
host counters compare accepted public remarks with the stricter validation
on the same observations. This comparison submits no commands.

The controller and Last Lantern use the same availability rules in
`cognition/activities.py`. A physical wait leaves a separate opportunity
for speech. Delegated players can initiate conversation in company.
The ordinary stand-in needs a grounded reply. Suspending control closes
both paths. Only a current authorized kernel action can produce a receipt.

The host keeps unresolved questions per observer and occurrence in
`kernel/lantern/conversation_memory.py`. A separated speaker must be
recognized on return. Older clients without occurrence handles retain a
conservative text comparison. An explicit aside can preserve an independent
decision. A warning or an unexplained gap still interrupts it.

During exploration, a spare worker proposes a cue from a private brief.
The host alone checks the current speaker, audience, heard lines, available
leads, pacing and scope, journals the exact parameters and submits the cue.
Arbitrary skill checks use the ordinary operator. Two independent rulings
can be in flight. An overlapping actor, target, helper or initiative order
keeps related work sequential. The submitting thread rechecks the scene
and private reference evidence after inference.

## Personal memory in Last Lantern

The hosted seat checkpoint binds memory to the table, world, branch, run
and body. Working memory holds the current trip and last observed assignment.
Long-term memory holds landmarks learned from that seat's scene and observed
escort outcomes. The character's authored persona remains unchanged. A new
chapter retires active work. Changing the bound identity also clears learned
places and outcomes. Older conversation remains searchable in the ledger
under the existing visibility rules.

A separate, bounded pool can draft speech while an accepted journey
advances. The seat worker checks the fresh observation before submitting
speech. Drafts stay in process and expire when their circumstances change.
The host chat map reads event-time listeners independently of this memory.

The escort checks the speaker's identity before submitting a line. A
direct call to the speaker can prompt that player to reconsider, without
editing their words or cancelling a separately chosen move. The check
recognizes common English forms of direct address. Names in introductions,
reported dialogue and ambiguous phrases can be difficult to distinguish.

An accepted player line starts a short interval for that speaker. A
reply considers the remaining time only for a corresponding line in
the responder's own hearing window. The interval includes time already
spent deliberating. A waiting speaker releases the discussion floor and
holds no movement or audience reservation. After waiting, the host reads
the private view again. A change in danger, authority or relevant facts
can still prevent the line.

A hosted player can also opt into a short remark in the movement decision
itself. The seat holds at most one such remark in memory after an accepted
step. It expires after eight seconds and is consumed on the next view.
The original and current observations must agree on the relevant listeners
and circumstances. New direct questions take priority. Restarting the
director discards unsent remarks. Only committed speech can inform listeners.

On an uneventful escort leg, the conversation menu can offer the player's
legal steps alongside speaking in place and passing. The movement proposal
and the spoken reply have separate receipts. A pending reply binds the
topic, question and asker from that seat's observed conversation. The
speaker checks them again after moving. When a step fails or a line goes
stale, the seat's private attention can retain the speaker's intended
listener, purpose, subject words and associated question. The next
decision receives cues from its own unfinished exchange alongside the
current observation. Only a fresh player choice can revive a stale line.
Closing remarks, combat and waypoint departures retain their own checks.

Each seat worker owns its own in-memory `Attention`, bound to the same
table, character, body and lineage as working memory. It holds at most
two topics for up to 90 seconds and three eligible decisions per topic.
It yields to danger and competing questions. A failed inference consumes
no decision. Silence may defer a topic, while a pass or explicit drop
can retire it. The background travel worker may offer a social subject
without changing the chosen trip. No new inference worker is required.
These cues disappear with the director and never populate the transcript,
another seat's prompt, or a committed memory. Only a matching speech
receipt can count as spoken. A receipt alone cannot prove comprehension.

When a trip remains authorized, an ordinary aside can preserve it. The
next step still checks observation, route, safety and contact. Only
an identifiable separate exchange can leave the hearing revision check
satisfied after new speech. A warning or an unexplained change interrupts.

The event projector skips busy rows when choosing work. After it claims
the next event for a branch, it waits for that row, checks its ownership
and remaining lease under lock, and processes the event in order. This
avoids leaving a whole branch waiting for lease expiry after a brief
lock conflict. A missing observation still blocks its intended recipient.

When no companion is estimated to hear normal speech clearly, an
unaddressed travel discussion can wait. The player still has their
ordinary menu and can call out. Direct questions keep their reply
window. A continuing journey can narrow a gap of two or more tiles
only when its next step is already among the observed moves toward
the traveller. A single step never becomes a standing travel plan.

For hosted road turns the director can schedule a direct reply around
just the two participants when both are in clear normal speaking range.
Group calls, danger, gatherings, interrupted discussions and uncertain
listeners keep the broader set. While a player reconsiders an interrupted
remark, other players can keep moving or start a separate conversation
out of earshot.
This applies only to drafting. Submission reserves the broadcast audience
and event-time perception determines who actually heard it.

An escort NPC can consider a question after a scheduled appearance.
The host consumes incremental, directly witnessed text into a private
queue in the existing table checkpoint. The same asynchronous DM worker
handles both kinds of speech. A milestone has priority. The model sees
the question and its own recent hearing. It may speak or pass. The host
rechecks the source, current conversation, stage and nearby participants
before accepting that choice. A failed provider call leaves the question
open. The source event determines the reply's idempotency key.

If a due escort seat is newly blocked on its own sensory projection,
the scheduler checks again within 75 ms of entering its wait. A persistent
backlog returns to the usual 250 ms idle poll bound. Other seats can still
run, and recovery deadlines are unchanged.

An actor's conversation context uses their own card, including one-sided
bonds with nearby companions. It can recall their last answer to a nearby
speaker and a completed action they witnessed. The context never loads the
other player's card or revives an old instruction.

On a busy step or with a clear social opportunity, a hosted seat can
request another look before composing a line. Only a successful step
creates this opportunity. The live
director keeps the seat name in memory until the next eligible choice.
It never saves wording or issues a speech command from this signal.
Danger, a standoff, closing, a pending action or lack of nearby listeners
can interrupt it. The new decision still uses the current menu.

Ordinary hosted road steps and in-place remarks allow a fresh observation
after 100 ms outside combat, standoffs and closing. A queued
remark or a delivered moving remark makes the next observation due immediately.
This changes host scheduling only. Projection readiness, the actor's
eligibility, control, and permission to keep travelling still apply.

When evaluating a combined movement and speech choice, the player sees
estimated changes in voice requirements and proximity for the first
step in each available direction. The planner assumes visible people hold
their positions for that estimate. It makes no additional model call.
After the movement receipt the next observation is due immediately.
The worker still waits for the relevant perception data to be ready.
It compares the fresh view to the starting view and checks the actual
speaker position against the selected step. If a comparison fails on
the audience or the escort, it can check the predicted effect of the
speaker's step. See [movement and speech](SIMULATION_KERNEL.md#last-lantern-travel-and-speech).

The audience check excludes perceived landmarks. For a walking remark,
it also excludes distant bodies beyond the selected voice's range on the same
level. An identified companion can cross the inspection threshold without
changing from a listener to a stranger. Visible incapacitation, changed
identity and entering or leaving earshot still invalidate the draft.
Only the kernel's event-time grants establish who actually heard it.
The speaker's estimate uses named, visible bodies on the same level and the
dialogue domain's sound range adjusted for the room's steady noise.
It assumes ordinary acuity and a clear path. A transient voice hint
can inform the speaker without interrupting movement. A normal voice may carry sound much further than
intelligible words. A new distance risk for an explicit address invalidates
the draft. Explicit opening addresses and group calls use the same estimate.
Only known companions count toward likely group reach. The host never sends
witness grants back into the player's prompt.
Changing scene ordinals alone cannot substitute a different listener.
The peer adapter provides scoped comparison keys for visible named
people outside the model-facing scene. The keys do not confer control.
Once a remark is ready, another player's deliberation cannot consume
it. Overlapping speech submissions still reserve the audience and
check for intervening speech before committing.

The hosted model sees route names through a reversible menu built for
one observation. The adapter translates only structured choices and
retains the peer's original keys for validation. Names shared by multiple
places receive coordinates and a disambiguator if needed. Text from
other speakers is never translated into an action. When an itinerary
names an unseen stop, the traveller's last personal sighting can suggest
contact steps on the same level. It supplies no coordinates for the stop.

The host computes compass components from the character's coordinates.
These describe relative location. Reachability still comes from the
current legal action menu. A conflicting personal heading for a unique
visible place prompts a second look. The reminder expires on departure,
loss of visibility, a changed target or a new decision.

The escort seat keeps a bounded list of observed stops in working memory.
The place name, area, level and coordinates identify a stop across menu
changes. A return to a previous stop can survive changes of objective or
line of sight. The player can confirm a repeated crossing. No path is
selected from this history.

The final step into a personally selected stop comes from an accepted
movement and the next observation of that stop. Repeating it can prompt
one check before a player moves past the landmark. Leaving the stop or
choosing a new trip clears this arrival reminder. A shortened landmark
name can inform a compass check only when the visible match is unique.

Walking dialogue uses personal context and audible companion names.
Position, coverage and proposed next actions stay in the ordinary action
menu. A completed draft can request an earlier observation after a step.
The worker never waits for inference to let a step proceed.

The host tracks gathering progress separately at the crossing and the
destination. Capable volunteers count, as do independent players with a
matching accepted trip or explicit plan to meet. The private save records
the best grid distance and last progress time per body. A new best distance
or the first matching plan allows 90 more active seconds. Only players
still outside the radius can extend the wait. A player can leave a plan,
and the session deadline still applies.

The model gets a separate attendance summary from its own current sight.
It identifies the centre of the group and distinguishes visible companions
outside the radius from an unknown count. Neither claims of arrival nor
hearing a voice confirm attendance. No seat receives the host's distances,
another player's intentions or a new escort role.

## General checks

The live campaign operator visits pending opt-in attempts on the canonical
branch under its world grant. It uses the configured operator model with a
separate adjudication prompt. Only a bounded decision is accepted. This
request cannot run the general instruction planner or arbitrary tools. The
worker supplies identities, decision provenance, private book and lore hits
and a fingerprint of the relevant scene. It rechecks access, the run, current
request and references after inference. The handler checks the fingerprint
again during commit. Ordinary speech, an invitation and an intention are
separate commands.

Player scenes expose a fixed question, a supported action suggestion or
the character's own roll and outcome. The character's next deliberation
receives its prior attempt in world terms. Book text, opposing rolls,
provider responses and controller metadata stay outside that context.

The player command records an intention. A nearby helper may volunteer through
their own controller. The authorized human or service DM reads pending checks
through world inspection and selects the terms of the ruling. Only the kernel
reads the current scores, allocates the roll and records the result. A successful
argument cannot change another character's allegiance or spend their gold.
Further actions still use the existing domain commands and authority checks.

Private requests stay out of ambient perception and public deltas. A
controller's run-scoped scene reports the outcome and their own roll. The
operator's private view includes the method and assistance. These are player
statements and carry no authority. The console submits a goal and method
through the player's authenticated session, including text from device dictation.
Only opt-in attempts on an eligible run reach the enabled operator. Other checks
and requests awaiting an available provider remain open for a human DM.
The current sheet supplies scores and training even when private references
describe a different character build.

## Six-player host

The optional [Last Lantern director](LAST_LANTERN.md) runs one background thread per
hosting administrator. A private atomic checkpoint tracks preparation, stage and
seat grants. PostgreSQL remains authoritative. The DM projection reads the pinned
world, branch, run, game and command receipts in a repeatable read. Each player
proposal uses its own A2A observation, personal memories and the outing goal. NPC speech
context uses direct perceptions. The world worker progresses independently.

Each hosted seat resolves its own primary, optional secondary and local model
in order. The director persists bounded failure windows in the private table
checkpoint. A model restriction on one reference can defer that same reference
for other seats. A bad choice only affects its author. Each submitted inference
that fails ends that attempt. A later attempt starts with a fresh observation.
Workers merge health only for their own role. Neither credentials nor provider
response text enter the health counters.

During six-player Explore, [the escort](LAST_LANTERN.md#the-princess-escort)
and [The Missing Shipment](LAST_LANTERN.md#the-missing-shipment),
each scheduled actor gets a private copy of its own seat. Observation, reasoning
and submission for distant actors can overlap. Each actor has at most one outstanding
request cycle. Only the coordinator merges results, indexes the ledger and saves.
The host orders competing requests by shared actors, movement tiles, conversation
participants, cargo, convoy work and combat. The kernel checks the actual turn and applies
canonical commands in order. The director defers a conflicting exploration choice.
After contention in the shipment, it first asks for a fresh observation. It can rebind
an unambiguous route or job step, or speech if the speaker, perceived company,
conversation, health, parties, routes and speech menu still agree.
Confirmed trips can advance a legal step while another seat deliberates.
Directly heard speech wakes waiting seats. Host timings separate scene reads,
queue delay, inference, observation, dispatch and submission. The host also counts
optional exchanges, speech choices, discarded drafts, committed lines and
avoided observation requests.

In the two hosted missions, the scene reader checks controller due times
for all seats in the same run-scoped snapshot as body readiness. A short
world recovery no longer erases the worker's scheduling delay. Witness
projection, authorization and action eligibility still gate the actual turn.
Between passes the scheduler waits for a completed worker, the next
eligible seat deadline or the 250 ms idle poll, whichever comes first.
On an escort without speaking tokens at most two overlapping ordinary menus can offer speech
alongside other actions. A dedicated reply or a fresh choice after an
interruption has priority over new mixed menus. Other players can move or work.
An existing walking remark can be submitted subject to a fresh check.
Outside this table, mixed menus can still include concurrent speech choices.
Fair turns reserve participants during submission. A clearly
addressed social exchange only wakes the addressee among its witnesses.
A local counter invalidates a potential speaker's view if another
hosted line landed during observation. It carries no content. Only a new
observation can establish what that player heard. Once the escort ends,
a change of volunteer coverage alone cannot invalidate a closing remark.
The private seat checkpoint holds one outstanding plan and the latest 64
resolved plans. Only aggregate counters enter the director's timing review.
No player's plan is supplied to another player's model.

The peer includes a digest of the observer and latest eligible speech
observation in the turn calculation. The host can distinguish a new
occurrence from older lines falling out of a bounded window. The digest
stays outside the fiction passed to the model. A stale speech draft may
leave a private reminder to reconsider the exchange. Its text is never
replayed or remembered as delivered.

The hosted escort separates travel from arriving. A player who observed
a safe arrival or retreat keeps that outcome across loss of sight. Only
current perception supplies companion positions. When a route would take
a gathered player away, the host presents the destination for a fresh
choice. A confirmed trip can continue through the boundary with the same
target. Other seats keep acting while the player chooses.

The escort DM uses the extra worker while the seats continue. The director
discards a late announcement when its speaker or milestone is no longer
eligible. Attendance affects how long the traveller waits. Each player's
prompt still uses their own sight, speech and remembered itinerary.

For example, a volunteer arriving at the quay sees their own arrival.
If Elara is visible, `kernel/lantern/coordination.py` also supplies the grid
distance and legal steps toward her. The host asks for a new decision at
the edge of escort range. It checks a small set of obsolete speech patterns
against the speaker's current view. This check applies to hosted drafts
only. Original speech stays in the ledger. A traveller's call for help
uses normal speech delivery, so a distant volunteer may miss it.

The [escort review](verification/last-lantern/2026-12-22-escort.md)
distinguishes player decisions, committed movement and director timing.

A confirmed volunteer's personal plan lives in their private director
checkpoint. The model can maintain or revise it with a successful action,
an intentional wait or a passed speaking opportunity. Failed drafts never
change it. The plan grants no authority, selects no route and sends no
message. The host compares attributed reports, the player's own exchanges,
earlier witnessed participation and current visible distance separately.
The arrival of a companion or a change in possible relief can invalidate
a pending choice. The next decision still belongs to that character.

One synchronous A2A request or projector batch may reuse up to eight idle
PostgreSQL connections, partitioned by DSN and actor. A nested transaction
cannot borrow an active connection. Each ordinary transaction still commits
independently and reapplies its actor context. Successful connections reset
before reuse. Failed transactions discard their connection. By default
the scope closes its remaining handles on exit. When Last Lantern is
enabled, A2A requests can return clean connections to a bounded application
pool. The host also keeps a smaller pool for scene and witness reads.
See [connection lifetime and limits](OPERATIONS.md#last-lantern-host).
If the peer explicitly reports incomplete observations, the host allows one
fresh check of the proposed action. Changed conversations invalidate the line.
A transport failure or unavailable turn never authorizes an automatic resend.

Peer authorization reads identities without loading branch maps. A scoped
turn reads the active branch in a repeatable-read transaction, including
every body on it and the observer's frozen grants across runs. Full hydration
remains available for replay. The host checks outstanding observations per
witness. The peer still enforces complete, matching evidence before acting.

The outbox projector loads the observer's mind state and beliefs plus any
observation already recorded for that source event. It appends the new
memory without reloading earlier memories. Player decisions still use full
subjective history. Inspection additionally loads evidence and audit records.
Each grant reads and writes under one actor in one transaction. Publication
still waits for the entire event. The claim and row lock use independent
transactions on a reusable worker connection.

In exploration, pacing uses the recent accepted path of each traveller, a turn
counter and changes in the host's quest projection. A DM turn does not advance
the seat rotation. The host journals any pending offer and speech before sending
their commands, with separate retry keys. The NPC only receives posted rumors
and its own heard lines. The model can also keep quiet. A server timer signals
the current worker to stop, and the worker closes that timer before another run.

The Last Lantern ledger is a per-host, per-table SQLite projection. It consumes new
accepted receipts in sequence, stores the board at each action and indexes words
with FTS5. A replay read never acquires control of a seat. The director saves its
high-water mark only after indexing, so a crash between the index commit and the
checkpoint can safely read the same rows again. The closing sheet independently
reviews the original PostgreSQL receipts. Host summaries are separate from a model's
personal recap. The latter contains only that actor's own travel and directly heard
or self-authored public speech from the same table.

Finishing returns a hosted game to the lobby. Continuing takes the same game write
lock, creates one live successor keyed by the closed session and returns the game
to live play in one transaction. A retry can recover that successor. A late finish
still addresses the earlier row. The director keeps its private table ID and cursor
while resetting only the outing progress. Loading a saved table starts no worker.

The director pins controller references when the table is prepared. The server
resolves OpenRouter IDs against its fixed provider endpoint and keeps the host's
key out of table state. A local retry reads a fresh observation. The per-seat audit
counts valid model choices, which can still be rejected by the kernel. On recovery
the director checks committed welcome, challenge and verdict receipts before
requesting another decision for the same scene.

## Model routing

Last Lantern resolves a fresh request against a primary, an optional hosted
secondary and one configured local fallback. The LM Studio and Ollama
environment references remain distinct. Local-only seats cannot escalate
to a hosted route. The LM Studio Glimmer adapter uses the local completions
endpoint with an answer prefix. It escapes reserved prompt boundaries,
retains the response schema and rejects incomplete output. Existing
proposal, hearing and command validation still govern the result.

The provider store holds installation settings outside the campaign. The app replaces
one private file atomically. The AI DM resolves its provider before planning and the
character runner reads its dialogue and decision profiles together for each new decision.
An in-flight request keeps its original client. Explicitly injected planners take precedence.
Profile assignment never grants authority in a world. Visiting A2A peers submit their
own proposals without invoking a game-configured character author.

## Independent AI players

Session closure uses the portal game lock for both the session write and the lobby
transition. A replay of the same completion cannot stop a later session. A2A
authentication checks the hosted status for delegated seats as well as enrolled
agents. The external host owns the decision to finish after a return. The hosted
session persists the notes and time, and the world remains available.

An outing host can select nearby social challenges using the DM's allowed state.
An NPC needs its own sight line. The character menu uses the individual's masked
attack evidence and actual party membership. A peer can decline an invitation,
walk away or decide to aid a companion. No invitation grants control of a body.

An AI seat owns one non-login identity and a distinct AGENT actor with a PLAYER grant
in the hosted world. A reservation pins the sponsoring manager, run, branch, continuation,
public brief, choice policy and dice. The game lock serializes capacity and first card
creation. Model inference runs between those short transactions. The card archive writes
as the owner. The authorized host binds the deterministic body and persona through the
ordinary roster workflow. Activation uses the existing controller handoff. The external
peer and native runner cannot both select turns for the same seat.

## External player control

For [delegation of an existing player seat](HERMES_A2A.md), a browser
session must match the active player account, world role, character and assigned body.
The private controller stores a SHA-256 digest of the scoped random bearer. The ordinary
runner skips these assignments even while the peer is offline. A2A uses the same
projected experience, pinned identity and action generation as that runner. The agent
receives an allowlisted live sheet and player knowledge. DM services and model credentials
remain separate. Human handoffs and restored timelines require a new grant.
For an enrolled AI-owned A2A seat, the original host may authorize another
action window after exhaustion. The handoff retains the enrollment key digest
and advances the controller epoch under the game and branch locks. Only the
host process requests continuation. A peer observation never renews its authority.

An individual journey lives on a private proposal receipt. The agent play service
recovers the last accepted decision for that exact body, binding and controller.
The host can schedule each traveller independently with the shared expedition policy.
It never needs a shared audience for split scenes. Host movement captions derive
from accepted step results and fixed map markers. Player decisions use the separate
observation for that body, without any host feed.

An external player may initiate speech in visible company. The built-in runner keeps its
own reply timing. Both paths submit the same typed speech command. Durable A2A authorization
reads fresh control metadata without loading replay logs. A disposable turn view uses the
current projection, all perception grants, perceived clock events and non-tick history in
ledger order. It cannot persist replay offsets. Startup and replay retain the full ledger.

## System shape

A campaign starts with a versioned definition in the canonical branch projection. The setup
command validates the complete roster and cross-references before emitting any changes. It
installs authored zones and uses the ordinary entity handler for resident bodies. Existing
characters keep their resources and controllers when placed. Faction goals, divine motives,
conflict setup and authored relationships are operator data, separate from witnessed memories.

Late arrivals keep their existing bodies. A DM may place previously unplaced player
characters from the default area into a declared campaign location. The placement leaves
the original definition, controllers and prior observations intact. Each player receives
the new surroundings through ordinary scene projection.

Factions track live membership, leadership, goals, treasury, and intelligence separately from
their starting definition. Controlled leaders submit scoped plans and the authorized world clock
resolves them at their due boundaries. Scouting observes local stock and gathering spends from
the faction treasury against both that intelligence and current regional resources.

Divine interventions use the authored domains, motives, and follower membership. A follower's
petition freezes the relevant fact the deity learned and the rule revision. Clock execution
uses that recorded knowledge and rechecks the physical target, rule revision, power and cooldown.
Successful responses use the existing divine blessing effect.

The story definition records timed set pieces, dependencies, participants, and world effects.
The director owns progression, threat, consequences, and the chosen ending in a private branch
projection. Required raids require a physically present faction and change regional stock.
Character choices are available through a visible local informant. Fixed scenes can require
presence, and an unsatisfied required scene is visible to the operator.
Campaign references live in a private PostgreSQL catalog. An RQ worker publishes page
chunks atomically, and operator planning reads scoped excerpts alongside canonical
world facts. The context for character decisions continues to use in-world knowledge.
The shared character context builds typed route attempts from those same perceived offers.
Its decision policy compares the pinned card and scoped human evidence and can select movement
away from the informant. Only the typed choice handler can resolve the shared offer.

Temporary character protection belongs to the canonical branch projection. A versioned operator
rule scopes the subject, the harm it covers, the deadline, and an optional earlier story
milestone. The melee and spell handlers apply the rule to their proposed physical outcome before
recovery or action timing observes it. The outcome and the privileged intervention record
commit together. A checkpoint captures the rule at its recorded boundary, and a restored
continuation can keep that rule or install a new one before resume.

The campaign operator tool service binds every call to the authenticated actor, world and branch.
An explicit inventory maps command tools to registered request contracts and passes branch tools
to the existing checkpoint and revision services. Body tools still require control of the body.
The operator's HTTP adapter and internal consumers can use the same typed adapters and receipts.
The management console uses those adapters for campaign writes. A separate no-store audit read
joins a recorded event to its exact decision trace and reads protection interventions from
committed command records. Its scope is the authenticated manager's exact world and branch.
Spectator narration and player recap use observer-scoped reads and separate presentation routes.

Each enabled campaign DM has a separate service actor and capabilities in its world. Operators
with administrator authority can provision or revoke that grant. Timeline tools check a separate
flag. The service actor's granted capabilities remain independent of product roles and character
body control. The durable control-plane sync leaves this actor's grants to the provisioning
transaction, so stale processes cannot restore revoked privileges.

An operator task records the authenticated instruction and ordered typed steps in PostgreSQL.
Its scoped lease gives one worker the next step. Step identities derive from task ID and ordinal,
so a worker that restarts after a world commit can recover the same command receipt. The task
stores receipts, pending output and failure codes privately. Revision activation updates the
task's active scope while preserving the original branch for the matching resume request.

An operator may delegate a bounded group of steps to a child task. The child uses the parent
lease's active world, branch, run, and service actor, and receives its own fenced queue lease.
The parent waits for the child receipt before advancing. The child identity derives from the
parent and step ordinal, so replaying dispatch finds the original work.

The model planner receives the authenticated instruction, its clarification answers, and scoped
operator facts and tool contracts. It produces typed steps or one material question. The worker
validates and persists a plan and its required outcome before invoking the first tool. An outcome
comes from the authenticated manager or a supported instruction the worker can ground in the current
world. After the planned steps, the worker evaluates that outcome on the active timeline. Character
speech and subjective context follow separate paths and never enter the instruction queue.

Planning calls reserve a slot before external I/O under the active task lease and canonical
world, branch, and live-run lineage. PostgreSQL serializes the final slot across workers and
stores append-only reservations without prompt text. Once the slot is reserved, a failed request
or lost response still consumes it. Final verification waits have a separate persisted poll limit.
An operator can retry a blocked verification without redispatching its completed steps.
Temporary provider errors and malformed plans can schedule up to two additional leases for the
same task. Each lease refreshes the scoped facts and citations and reserves its own call. The
OpenAI-compatible adapter abbreviates large tool schemas on retry. Plan validation still uses
the full registered schemas. A body cooldown delays the original authorized step and keeps its
identity and earlier receipts.

When a generated plan loses a target or a prerequisite fails, the task retains a private copy
of the superseded plan and queues a new model call. The replacement prepends the already
verified steps and retains the pinned outcome. New command identities apply only from the
superseded step onward. Each command checks and locks its task lease within the PostgreSQL
commit transaction before changing world state.

An explicit quest-route instruction can use a compact selection from authored movement approaches.
The operator takes the current quest, evidence and body position from the same scoped snapshot.
The model receives option labels and bounded reference excerpts. Validation expands a listed
choice into existing typed steps, and records the selection protocol version with the plan.

Explicit outcome checks read a single authoritative active-branch snapshot and record the state
hash and observed values in the task receipt. A checkpoint condition also reads the activation event
on that branch under timeline authority. An arrival condition lives on the world clock and
is evaluated inside its normal typed tick. It stops the world at the first matching position
while existing character and offscreen travel policies choose their own movement.

The console reads its permitted viewpoints and current timeline from one fresh durable source.
The continuation epoch, branch and run scope scene versions, accepted-action cursors and
controller state. A successor may begin with a lower projection version after a rewind.

Campaign diagnostics join authorized queue and timeline facts with short-lived worker heartbeats.
The endpoint exposes counts, timestamps and status to the exact world manager. The heartbeats
and model observations affect diagnostics only. Replay and normal HTTP readiness do not depend on
the diagnostic store.

Party membership belongs to embodied entities. The party, invitations, and linked departure
events are branch projections. Each member consents through the existing body authority.
The scene presents the charter and membership to members and presents pending invitations
to their intended recipient. Roster and controller access still require explicit authorization.
The character runner and offscreen planner share the pinned character profile reader. It obtains
character-purpose traits from the immutable blueprint, preserving motive choices after restart.
During a resident's internal autonomous turn, [resident options](../cognition/npc_agency.py)
combine those traits with the resident's validated experiences, branch-local relationships,
due obligations and current perceived scene. The controller can reject unsafe invitations
before deliberation. The provider can choose among the remaining actions. The fallback
uses the same menu. Refusals and truces keep their selected meaning even if a dialogue
generator is configured. Human, stand-in and inbound agent turns keep their own decision paths.
The worker submits a single action through the ordinary body, epoch and step fences.

An existing NPC or creature body can opt into [creature behavior](../domains/tabletop/creatures.py).
The private branch projection holds dispositions, independent links, a short-lived order and
per-person care and response memories. Health, physical inventory, sensory profiles, observations
and position remain on the original records. Neither ownership nor a relationship supplies
simulation authority. Identifying a creature reveals only the observer's own connection.

For autonomous turns the [creature policy](../cognition/creature_agency.py) replaces the
resident menu. It uses the body's perceived scene, pinned risk tolerance, witnessed threats,
relationship memory and learned trust. A reasoning creature with a genuine choice can use
the bounded deliberation gateway. Only the creature's controller submits the answer.
Subsequent movement uses ordinary movement commands. The clock handles unattended needs
independently of worker and model availability.
The party leader records the shared waypoint. Each member chooses whether to follow it and moves
through the existing controlled-body rules. Shared cache contents come from explicit deposits at
the cache site. Character knowledge still comes from each body's frozen observations.
Quests store their authored contacts, complete approaches, and funded reward in the branch projection.
Responsibility can pass between consenting bodies. The new holder inherits verified progress and
the same escrow from the original giver.

The character action catalog offers MEND for a currently visible, wounded body in reach that the
character observed healing them. A witnessed attack against the character removes that target
from the support choices. The private choice profile compares human actions with comparable
healing options and retains the source event IDs and confidence.

Character recap uses private branch revision boundaries captured under the normal handoff lock.
New command ledger rows carry the exact committed revision. A recap matches same-run commands
within the most recent autonomous interval and renders only their validated frozen observations.
The typed console receives the resulting narration entries.

An opted-in player's authenticated console renews its private controller deadline under the branch
lock. The runner checks expired deadlines and uses the normal handoff transaction after rechecking
the current owner, grants, run status, and epoch. A reconnect keeps human control if renewal
arrives first. After an automatic handoff, the player explicitly takes control at the new epoch.
Durable presence deadlines use the PostgreSQL clock for creation, renewal, and expiration.

Comparable human speech evidence records a bounded cadence category with the accepted source event.
The private choice profile uses a majority of comparable replies and pins the supporting events in
the decision receipt. The dialogue provider receives the style category along with the scoped
fiction and policy-selected intent. The typed speech command carries the resulting utterance.

Decision origin is private command provenance. The HTTP boundary derives human input, accepted
advice, or operator origin. The runner uses the player body type and its world-scoped human
controller to identify stand-ins, and the private trace to distinguish NPC policy from model
assistance. The controller epoch and agent grant still authorize execution. Origin labels stay
outside sensory events.

The durable clock scheduler keeps one outstanding step per canonical branch in
`sim.world_due_work`. Workers sort due candidates by deadline and branch ID, then compete for a
lease scoped to the assigned executor. The existing branch transaction validates the lease and
publishes the clock, receipt, event, outbox and successor together. Completed steps remain in
the command ledger.

Subjective projection claims only the first unpublished world event on each branch topic. An
earlier claimed event or retry blocks later events on that topic while other branches can
continue. Claim tokens and the outbox row lock fence competing projectors. The character
proposal service still requires each of the body's frozen observations before deciding.

The character runner can replan after a typed action fails against a branch revision newer than
its proposal. It starts a new private attempt at the same controller epoch and step. Reference
and durable submission validate that attempt under the branch lock, so delayed workers cannot
commit a superseded proposal. A rejected attempt publishes no world event or evidence.

Character plans live in private decision receipts. The runner continues a plan only after it
finds an accepted predecessor command in the same world, branch, run, body, controller epoch,
and pinned binding. Fresh perception and the body's own needs determine the next available
action. The controller's existing due time schedules the next check.

Optional model deliberation receives a frozen fiction view and names from the engine's eligible
action list. Anonymous references preserve relative locations and known characters. A scoped
PostgreSQL advisory lock serializes the same proposal key while the model
responds. World writes keep their separate run and branch locks. Before persisting a new proposal,
the service rechecks the live actor scope and latest pinned binding. The receipt and its typed
provenance commit together.

Conversation scheduling recovers its next cue from ordered, masked same-run speech observations
and the controller's persisted due time. Reply receipts link that cue to the typed speech proposal.
Its committed speech event becomes the next source of conversation history. The model sees an
anonymous reference to the cue and the chosen language and volume.

Durable private-receipt presentation uses the existing `sim.has_world_capability` function in an
actor-scoped transaction. This bounded read observes current exact-world grants without hydrating
all world state or trusting the API's cached authority. A separate-process DM revocation applies
to new and cached HTTP receipts; the committed command result remains unchanged.

HTTP receipt presentation omits private quest/offer projection deltas for actors without
world-scoped `world.read.all`. This pure projection never changes canonical receipts or replay
inputs; public action results and scenes remain available without revealing hidden objective
targets or source provenance. Cached retries pass through the same authority-based presentation.

Quest contract definitions and their funded reward reserves live in `tabletop.quest_contracts`.
Definitions are immutable; each accepted contract records one body owner and progress from
authorized same-transaction MOVE, DEFEAT, TRADE or clock-owned WEED outcomes. A handler wrapper
derives bounded progress and private source command IDs after ordinary physical rules resolve,
then commits the physical result, quest evidence, receipt, event and outbox together. Defeat
targets count once. Claimed/cancelled contracts retain terminal audit state but consume no active
quota. Other characters see only nearby public offers; only an owner's scene exposes its journal.
Neither public views nor fiction context reveal target IDs or private source/provenance records.

Trade consent is canonical, versioned `tabletop.trade_offers` state. SELL offers reserve items;
BUY offers reserve gold from the maker's free body inventory. The reserve remains in that body's
physical custody, so acceptance requires contact with its capable, perceived maker. Takers submit
only an offer reference and quantity. Exchange, remaining reserve, both bodies' readiness and
rest interruption commit with the same command/event/outbox transaction. Cancellation or clock
expiry returns the remaining reserve and removes active state, preserving append-only history.
Scenes expose quotes only at contact range; cognition replaces offer IDs with fiction references.

Canonical scores/training and versioned weapon definitions drive attack profiles in
`domains/tabletop/rules.py`. Typed manager body configuration sets definitions without changing
resources; controlled equip is an ordinary physical action over owned inventory. A score-bearing
body ignores obsolete flat attack/damage fields. New bindings pin starting scores/proficiency;
legacy scoreless bodies keep their explicit profile until authorized conversion. Live sheet
projections expose current own-body scores and bonuses without rereading authored physical stats.

Initiative is one branch projection, `tabletop.encounters`, over the existing world clock.
Manager-only typed commands roll server-seeded canonical DEX scores and start/stop the fixed
order. No client supplies rolls, bonuses or turn duration. The ordinary controlled-action wrapper,
scene readiness, offscreen activity engine and character runner share the same turn wait. Physical
conflicts serialize in the existing atomic branch transaction; models remain proposal-only.
Stopping removes active encounter state without deleting ledger evidence or refunding resources.

Rest is an activity over the canonical clock and body resources. `domains/tabletop/rest.py`
owns versioned thresholds, uninterrupted progress and the long-rest interval for both controlled
bodies and offscreen NPC routines/sleep. The typed rest intent cannot supply duration, healing
or resource limits. Manager-only capacity configuration is distinct from current resource mutation;
authored cards never overwrite either. Clock transitions commit activity, HP, mana and cooldown
with the ledger/outbox. Successful effort/damage appends rest interruptions in the same command.

Defeat saves live in the branch's typed `tabletop.vitals` projection. Damage commands create
them from the same trusted physical-action seed used by both kernel repositories. Clock
boundaries resolve indexed rolls and recovery on a private working state; bodies, vitals,
clock, event and outbox commit together. Healing removes pending saves only for a living body.
Sensory resolution freezes awareness at event time; dead and unconscious bodies receive no new
grants. Human scene introspection still shows one's own body status without exposing save seeds.

Roster preparation creates an uncontrolled canonical body and pins its card/persona without
publishing a seat. Finalization composes the portal seat with a typed controller mutation in
one actor-scoped PostgreSQL transaction. Reference mode enlists seat publication before atomic
command publication. Neither path grants a model or client direct canonical write access.
Controller identity/history stay immutable; removing a seat pauses the runtime, advances its
epoch and revokes body/runtime-owner access. Shared seats retain their existing grant.

Console synchronization polls only authorized scenes, fences obsolete requests and rejects older
projection versions. Observations may advance at the same version. Map configuration is a
separate typed presentation command/projection; only perceived-zone maps and experience readiness
are added to HTTP interface responses. Character scene contracts and cognition never receive
these interface fields. Durable readiness accepts complete same-event/body/mask/time evidence at
the database's stored confidence precision, retaining original IDs and frozen visibility.

Timed conditions are typed records stored separately from a body's permanent condition list.
Each source retains its creating command/run and absolute simulated expiry. Existing rule
evaluation unions active timed sources with permanent conditions; expiry removes only the due
source. The authorized clock works on a private copy and splits elapsed progression at effect,
readiness and weather boundaries before emitting ordinary canonical deltas. This preserves
split-versus-whole physical outcomes and prevents work or joint attendance during incapacity or
reserved action time. Private source metadata is not added to player scenes or live sheets.

Configured branch clocks govern controlled-action readiness through the domain wrapper
`action-time.1`. Successful effects and the `tabletop.action_time` reservation share one kernel
transaction. The wrapper reads body speed and versioned rules, never client duration values.
No action advances global time; the existing clock runner/authorized advance does so, preserving
offscreen work. Branch locking serializes competing commands for one body; unrelated bodies can
act at the same simulated instant. Failed attempts leave neither effects nor reservations.
Readiness is physical branch state across run reconfiguration, snapshots, trials and restart;
new actions require the clock to belong to their current run. Only the observer's own readiness
is included in its scene. This is a sequential action-time model, not a full initiative system.

An embodied character's physical resources are owned by its canonical body. Portal card updates
cannot change HP/status/max HP/armor/speed or retarget that bound card's world. This applies to
owners and administrators alike; card ownership does not grant an alternate canonical write path.
Identity edits remain authored/versioned separately, and unbound cards still author initial values.

Character live-state reads project the canonical branch's physical body into a typed allowlist;
they do not synchronize wounds/resources back into authored cards. HTTP composition checks card
ownership, current world access and body inspection authority, then freezes the reference read
or uses a fresh durable snapshot. Card identity/version and body projection/version remain distinct.
The Player Dashboard and the delegated A2A view share a single homebrew sheet projection.
Only the owning body's current resources and learned spell rules contribute to that sheet.

Registered controlled commands share the `voluntary-body.1` capability/wakeup policy. Human
wakeup is evaluated in an isolated awake copy and committed only with a successful result.
Incapacity rejects before handler execution; private conditions are not inferred for other bodies
through scene status. The own-body scene can suppress impossible stand-in action candidates.

The generic cognition API dispatches explicit CHARACTER requests to the same trusted response
builder and append-only proposal receipts as the entity-scoped character endpoint. It accepts
scope/idempotency only, so identity, scene, learned knowledge and action candidates remain
server-derived. Caller-authored evaluation is an explicit privileged playtester path.

Physical-action RNG is allocated by the commit boundary from recorded run seed and next branch
projection version, after original-receipt lookup and under the same transaction/lock as mutation.
The private result records `logical-action-rng-1.0.0` provenance. Policy-selection seeds and traces
remain separate; event-time physical masks exclude RNG provenance from character observations.

The system separates human identity, simulation authority, canonical state, subjective minds,
large populations, and experimental evidence.

Versioned tabletop action rules resolve melee statistics from the current body and its owned
weapon, and spell effects from registered definitions plus body-owned learned spells/resources.
Human and autonomous proposals use the same typed handlers. Scope-checked committed receipts
are loaded before current request normalization so a contract upgrade preserves old retries;
new keys must satisfy the current strict schema. Replay consumes recorded outcomes.

```mermaid
flowchart TD
    UI[React workspaces] --> AUTH[Identity and session boundary]
    CLI[CLI / automation] --> API[Flask API]
    AUTH --> API
    API --> KERNEL[Simulation application and command bus]
    KERNEL --> DOMAIN[Tabletop command registry]
    KERNEL --> STATE[Branch projection]
    KERNEL --> LEDGER[Command / event / outbox ledger]
    LEDGER --> MIND[Cognition pipeline]
    STATE --> SNAP[Snapshots and trial branches]
    SNAP --> LAB[Scenario and evaluation lab]
    PERSONA[Persona fabric] --> MIND
    PERSONA --> POP[Population engine]
    POP --> LAB
    LAB --> METRICS[Verifier facts, metrics, reports, calibration]
```

`world_id`, `run_id`, and `interaction_id` are kernel terms. Campaigns, sessions, and encounters
are tabletop interpretations rather than core primitives.

## Identity, roles, actors, and capabilities

Human access has two role scopes:

- `ADMIN` is a global platform role.
- `DM` and `PLAYER` are grants tied to a specific world.

Every account has an actor ID. The identity repository translates role changes into explicit
world/actor authority rows used by the simulation kernel and PostgreSQL RLS. A grant in one
world never authorizes another world.

Actors are `HUMAN`, `AGENT`, or `SYSTEM`. Their world-scoped roles, capabilities, and controlled
entities authorize operations such as:

- `world.read` and `world.read.all`;
- `entity.control` and `entity.read.secret`;
- `entity.act` for acting through explicitly assigned embodied entities;
- `action.propose` and `action.commit`;
- `run.branch`;
- `mind.read.all` and `mind.write.all`;
- `metric.evaluate`;
- `canonical.promote`.

The API checks product roles; the command bus checks simulation capabilities and controlled
entities; PostgreSQL repeats protected-state checks with forced RLS.

The hosted table additionally checks the current account, exact world and accepted seat.
The game row serializes roster decisions and capacity changes. The reference store uses a
reentrant lock. During control publication, the branch lock precedes the game lock. A co-DM
must still have the world DM role, and the player's session projection omits private note content.

## State, commands, and events

Adaptive pacing uses one timeline for the branch. A committed in-world utterance extends
the current run's clock window in the same transaction. There is no text, listener list
or provider state on the clock. Speakers do not take a global lock while thinking. The
clock changes the rate of simulated deadlines, movement recovery and background work
together. Acoustic overlap, operational leases and model timeouts still use elapsed real time.
A scene that only invites each character once must separately provide another opportunity
to respond. Changing clock speed cannot produce another invitation.

World time and initial offscreen activities use existing canonical branch projections and the
same atomic command/event/outbox transaction. Typed clock configuration pins an explicitly granted
AGENT and an epoch; ticks compare epoch/step while the branch is locked. All workers use one logical
retry key per step and fresh durable snapshots. Clock pause fences unattended character actions at
commit. Operational UTC/downtime policy stays separate from integer simulated seconds.

Scheduled weather splits elapsed activity work at deterministic boundaries. Initial WEED/REST
rows own progress; canonical bodies alone own resulting work/fatigue. Viewer presence has no effect.
Scenes expose inspected current activity only. Configuration/ticks/pending work are operational
records with no sensory emission. Bound population routines participate in that same clock
transaction through the [offscreen workflow](API_AND_WORKFLOWS.md#world-time-and-offscreen-activities).

Scoped narration is a read-side renderer for committed physical events. Operator narration
uses selected facts from the event ledger. Spectator and character narration use the body's
masked observation and frozen perception grant. The append-only presentation store retains
actor, audience, run, and source lineage. Its text never enters replay or character cognition.
PostgreSQL serializes narration retention and rewind activation on the same branch row.
Only retention that wins the lock while the canonical branch is active can commit.
The read policy checks the current continuation before returning a retained entry.

Autonomous recovery derives from committed commands in the current controller epoch and the
character's witnessed speech lineage. It narrows the current plan's candidates before local
or model-assisted selection. The controller reports a pause when every candidate repeats the
stall, and accepted recovery decisions retain private evidence of which choices were skipped.

Character proposal persistence, binding changes, and controller handoffs serialize run writes
with `FOR NO KEY UPDATE`. Canonical branch commits can concurrently check their command and
event foreign keys against that run. The branch lock still fences changes to physical state.

Generated dialogue is an optional expression layer after deterministic intent selection. An
injected provider receives sanitized identity and sourced subjective experience, never simulation
authority or profile/controller metadata. Its typed text/source response replaces only speech
text; claims stay empty. Private immutable receipts freeze output hashes, supporting events and
model/prompt versions. References bound evidence but cannot certify semantic truth. The kernel
remains the sole canonical mutation path, including fallback speech.

Guard and spell invocation are registered deterministic commands. The server owns guard benefit
and spell effect/cost/range. Candidates use perceived own resources and known visible threats.
Migration 010 extends new human choice evidence without rewriting old profiles or learning from
autonomous output.

Speech/combat choice profiles are separate from the immutable movement-profile schema. They
freeze their own content-addressed version and private human source IDs inside proposal receipts.
New choice evidence and legacy movement evidence commit in one kernel transaction through an
injected bundle sink. Raw historical utterances are not preference payloads or generated replies.
The trusted context orders eligible observations by canonical source-event sequence, so equal
wall-clock timestamps cannot reverse a conversation across restart.

Only a validated perceived attack against this body marks a currently visible body as a threat.
The catalog offers melee, guard, fixed spell attempts, movement and speech intents. A
fresh conversational/attack turn permits one reply; the character's own reply cannot keep itself
talking. Combat emits frozen physical observations; controller and profile metadata never do.

Human movement preferences are operational evidence, separate from character memory and canonical
truth. An injected builder captures only perception-scoped pre-command features while the kernel
holds its mutation lock. The durable adapter commits private append-only evidence with its source
command/event/outbox; failure rolls back the entire action. Reference receipts retain the same
internal evidence and publish it after commit. Evidence never enters sensory event payloads.

Input origin is independent of execution authority: the HTTP boundary derives HUMAN_INPUT,
POLICY_ADVICE, or OPERATOR; old/direct commands default to UNSPECIFIED. Only untraced HUMAN_INPUT
movement through the bound human owner's body trains this first policy. Profiles are deterministic,
content-addressed, keyed by player actor/character/exact world-branch-run-body, and frozen inside
private proposal receipts. They do not change the pinned persona or introduce account/control facts
into character fiction. Later [speech and combat profiles](API_AND_WORKFLOWS.md#speech-and-combat-choice-profiles)
add bounded evidence from accepted player actions.

Authored character identity is private portal data, distinct from account identity, persona,
embodied entity, and mind. Its typed backstory/values/knowledge claims persist in the existing
character sheet and receive a deterministic current-content identifier. They do not create
canonical facts, observations, memories, or runtime assignments. Private immutable revisions and
explicit live bindings pin the authored identity independently from experience and runtime.

`BranchState` contains named projections, a monotonically increasing version, and a stable
SHA-256 state hash. Supported delta operations are `SET`, `MERGE`, `DELETE`, and `INCREMENT`.

Command definitions declare a stable name/version, typed input, typed output, required
capabilities, eligible branch kinds, and a deterministic handler. The in-memory adapter applies
deltas to a copy and publishes only after success. The PostgreSQL adapter locks the branch
projection and commits the projection, command, event, and outbox in one transaction.

`EventEnvelopeV2` carries world/branch/run/interaction lineage, actor and embodied entity,
visibility and observation scope, correlation/causation, idempotency, seed, decision trace,
persona/policy/prompt/model versions, tags, payload, and creation time.

Command handlers may declare a deterministic sensory emission. A shared event factory resolves
that emission against pre/post-command spatial state and returns the canonical envelope plus
entity-scoped, event-time-frozen perception grants. Raw event authorization (`visible_to`) is not
physical witness membership. See [Spatial epistemics](SPATIAL_EPISTEMICS.md).

## Canonical state, snapshots, trials, and replay

An operator checkpoint hold serializes with the normal canonical branch commit lock. It pins the
projection hash, command ordinal and event prefix, then prevents new actions and controller
transitions. The projector can drain existing outbox work. Readiness requires no unpublished
row in the held branch's prefix, including work leased by another projector. The hold is durable
operational control and stays outside story events and character observations. A matching release
resumes the normal command and scheduling paths.

Private campaign capture reads that ready boundary in a repeatable-read transaction with the
branch locked. It gathers canonical projections and entity metadata, branch-local minds and
population sources, runtime assignments, logical schedules, and pinned versioned dependencies.
The archive names reconstruction inputs for derived narration and knowledge. Its database receipt
binds the same hold and digest. The metadata route verifies the archive bytes, the exact
event, command, and physical perception prefixes, and the referenced file artifacts.

Automatic checkpoint rules are versioned world-operator records. A deferred outbox trigger
records the originating event and acquires a hold at the command transaction's final cut before
another command can commit. The existing world runner reads ready dispatches, checks the stored
operator's current authority, publishes the named archive, and releases that exact hold.

Checkpoint retention applies a versioned branch policy to released scheduled archives.
The repository serializes pin changes, retirement, and archive reads. It verifies the
files that satisfy the keep count before the database commits retirement. File cleanup
starts after that commit and can be retried from the persisted retirement records.

Every durable world has an explicit canonical continuation pointer. Its epoch identifies
an immutable lineage entry. World hydration and automatic clock work use that pointer,
and a separate trial continues to use its own snapshot and proposal authority.

Revision preparation verifies the checkpoint against that pointer and writes a private
plan. The plan records an idempotent identity, provenance, and a digest of the paused
candidate derived from the archived projection. Prepared plans protect source archives
from retention using the same branch fence as file cleanup.

The rewind input builder rekeys historical events, their frozen perception grants, and
the archived observations, beliefs, memories, and relationships for the successor branch.
It preserves body identity and witness-specific payloads and binds the result to the plan.

Activation holds the current branch and waits for its outbox. A single transaction
builds the successor from the verified archive, initializes its replay baseline, and
switches the canonical pointer. The registered activation command writes its ledger, private
event and outbox row on the successor in that transaction. A deferred check rejects an
incomplete transaction.
Private event lineage links retained records to the previously experienced events.
Encounters, offers, recovery, action reservations, and timed conditions rebind to the
restored run identities. The restore contract version commits their result to the plan hash.
Command submission resolves a newly restored run from durable storage when the receiving
API process has an older in-memory view.

The typed correction command binds an exact restored run, continuation epoch, and
projection hash. Its ledger receipt and projection changes commit together. A durable
guard checks paused successor scope under the current actor's world grants. The private
reason stays in the operator command ledger. Resurrection uses the ordinary spatial
perception pipeline so each witness receives the factual view it can actually see.

A prepared correction runs through the durable command repository inside the activation
transaction. The database defers validation until commit and requires the expected
command, event, and corrected projection before publishing the continuation.

Resume is a separate typed transaction. It rechecks the active epoch, reauthorizes the
archived controller modes, and configures the restored clock through the normal command
repository. The run status, fresh leases and resume receipt become visible together.

Each world has one canonical branch. A snapshot is a deterministic gzip artifact containing the
projection, command boundary, contract version, and content hashes. Contract 2.1 also freezes each
entity's identity, controller and secret metadata at that boundary. Public body resources remain
only in the projection. Snapshot identity includes metadata; replay state hashes still identify
projections. Migration 012 permits distinct artifacts with the same projection and command boundary.
Trial branches load an
immutable snapshot and preserve logical entity IDs beneath a different branch-scoped key.

Durable capture locks branch then projection, reads entity metadata and command boundary, and
persists artifact metadata plus manifest in one transaction. Trial creation persists only that
trial's branch, projection, entities and run; it never resynchronizes world grants. Memory publishes
after commit. Nested trials restore the selected snapshot's metadata, never today's canonical
entities. The exact base snapshot ID survives hydration even when projection hashes match.
Legacy 2.0 artifacts remain readable for replay; new trial restoration from them fails closed
because their historical entity metadata is unavailable. Minds, evidence, population source stores,
controller assignments and retrieval indexes still need complete checkpoint support.

Trials write only their own projection and ledger. Canonical promotion is a separate reviewed
command requiring:

- a real source trial in the same world;
- `canonical.promote` and `action.commit`;
- explicit consequence deltas and a human review note;
- the expected current canonical state hash.

Replay starts at the latest valid branch snapshot and reapplies subsequent durable command
records. Each resulting hash must equal the committed hash.

## Battlefield control and presentation

Tactical, third-person, and first-person play are camera/input modes over the same branch state.
The commander, followers, enemies, weapons, health, upgrades, objectives, and encounter ledger
are never duplicated for a perspective change.

`domains.tabletop.battlefield` provides typed mode and squad-order commands, shared weapon
contracts, an authorized `BattlefieldFrame`, and renderer/input protocols for a future external
engine. Tactical mode maps to formation authority; third- and first-person map to direct commander
authority. Squad AI remains active in every mode.

Presentation is downstream of knowledge. The frame builder requires entity IDs already approved
by perception/visibility policy, so a tactical camera cannot reveal hidden canonical state. A
future browser or 3D engine consumes frames and submits input envelopes; it never receives a
mutable world projection.

See [Battlefield control modes and renderer hooks](BATTLEFIELD_CONTROL_AND_RENDERER_HOOKS.md).

## Persona fabric

The schema registry loads 80 dimensions from four YAML packs:

- `core`: cognition, personality, values, communication, social style, risk, and habits;
- `world`: species, culture, religion, class, education, occupation, and faction context;
- `tabletop`: experience, rules familiarity, play preferences, optimization, and metagaming;
- `accessibility`: reading, visual, motor, cognitive-load, and interface preferences.

Dependencies and constraints form a graph. Generation uses a declared schema version, generator
version, ruleset version, seed, fixed dimensions, and optional weighted distributions.
Provenance records the source of each field. The compiler turns deep traits into policy weights,
starting beliefs/goals/relationships, routines, capability modifiers, retrieval filters, and a
bounded prompt summary.

Blueprints and compiled profiles carry a `CHARACTER` or `SIMULATED_PLAYTESTER` purpose. Purpose
is part of character generation/version identity and cannot be overridden during compilation.
The character compiler allows only core/world dimensions into deep traits and prompt selection;
it does not seed player goals, GM trust, interface capabilities, or evaluation retrieval filters.
Initial character goals and knowledge require authored identity and experience in later campaign
wiring. Playtester behavior remains the default for existing callers. Legacy playtester UUIDs
and hashes omit the default purpose field to preserve immutable historical identities.

## Subjective cognition

The tabletop perceived-scene reader lives in `domains/tabletop/spatial/service.py` and is shared
by scene and character-context reads. `cognition/context.py` assembles an immutable context using
injected source-event and frozen-grant readers. Observation payloads must remain within both the
recorded mask and the original physical grant; beliefs need matching visible claims, and memory
summaries are grounded again in the same observation. Operator-tagged and other-branch evidence
is excluded. The model-facing situation omits account/control and timeline/ledger metadata.
Context reads do not mutate minds or the world. Legal action providers are a server injection
point; the HTTP route injects the [tabletop basic action provider](../domains/tabletop/character_actions.py).
It uses only the authorized perceived scene and world-scoped actor authority, offering movement,
speech and fixed tactical attempts without probing hidden truth. Kernel validation decides outcomes.
Caller-authored evaluation is restricted to privileged playtesters; live characters use their
pinned trusted context through the proposal service and bounded runner.

Character knowledge is a derived, read-only view in `cognition/knowledge.py`. It indexes validated
same-branch observation text before recent-window trimming, plus pinned starting claims. It never
queries the global lore catalog to fill gaps. Durable requests rebuild it from actor-scoped stores;
there is no second mutable knowledge database. Retrieval and generated dialogue share that view,
preserving source-event/card provenance privately and exposing only fiction in model inputs.
Broad scene authority is separate from private mind authority in both repository modes.

One projection readiness guard now fences context, retrieval and proposal generation. Central
non-sensory tags live in kernel perception contracts; event finalization never invokes a physical
builder or resolver for operator/director records. Character context remains scoped even when its
operator can inspect raw events or controls a deity body. Existing branch lineage excludes trial
testimony from the same logical body's canonical mind. A [campaign revision](CAMPAIGN_CHECKPOINTS.md)
rebuilds the continuation's knowledge from surviving timeline evidence.

Scene and context reads hydrate durable observations into a request-local mind snapshot under
the caller's RLS scope. They never replace the shared projector cache. Accepted embodied command
receipts carry a scoped refresh cursor; the scene API checks the frozen grant's expected
observation before acknowledging readiness. Refresh metadata stays outside character context
and its evidence hash. The console renders only observations and cancels reads on scope changes.

Canonical truth, raw authorization, physical perception, observation, belief evidence, memory,
relationship, and narration are separate records.

`tabletop.character_card_revisions` archives authored content on a saved-card insert or authored
edit. `tabletop.character_bindings` is an append-only controller-configuration ledger that pins a
card revision and exact `CHARACTER` compiled profile to one world/branch/run/body and the existing
mind key. It grants no control and writes no canonical projection. Existing unused legacy persona
entity assignments are not a second binding source. Initial roster assignment creates a missing
binding; adopting another revision requires an explicit successor. Only the pinned self fiction
enters character context, and starting knowledge claims remain distinct from learned evidence.
Live CHARACTER proposal advice uses `domains/tabletop/character_context.py` to resolve that pinned
identity and the shared knowledge boundary. `cognition/character_decisions.py` derives scoped
decision IDs/seeds and runs local utility policy over server-owned movement candidates. Migration
006 stores proposal receipts and existing traces in one transaction, with private forced RLS and
append-only provenance. The durable repository locks the authorized run before the branch and
hydrates a request-local canonical snapshot; reference reads share a command publication lock.
Generation waits for all frozen sensory grants to have corresponding subjective observations.
Advice is PROPOSAL_ONLY, leaves runtime control untouched, and is not an autonomous scheduler.

Explicit handoff is a separate operational path. Migration 007 adds a world/branch/run/body
controller projection and append-only receipts, extending runtime selection with owner/executor
identities, epoch, mode, budget, step, and due time. Body ownership remains unchanged. A dedicated
AGENT receives minimal world capabilities and entity-scoped context grants; it never borrows a
player's session. Ordinary runtime configuration cannot change a managed controller.

The worker reads due rows, resolves pinned context, generates an epoch/step proposal, and submits
through the kernel. Under the mutation lock, controller validation, canonical changes, and step/
budget advancement are atomic. Handoff takes the same branch lock; reference handoff also shares
the direct CommandBus state lock. Missing/stale managed epochs fail closed, including old human
requests. Concurrent workers can commit a logical action only once. Failure pauses and perception
lag defers bounded work. This worker uses local movement utility, not a narrative/world-clock
scheduler. Physical perception grants retain the actual body owner when an executor acts.
Unowned witnesses use authorized world projection infrastructure, leaving the character executor
limited to its own mind. Control records and scheduling metadata never enter sensory fiction.

Durable scene/context requests also hydrate current canonical state into a request-local
snapshot, so actions committed by a separate runner update the existing API's view without
restarting it. This read does not replace the API/projector's shared state caches.

The pure subjective pipeline is:

```text
frozen entity grant -> perceived observation -> belief evidence/revision -> selective memory
             -> goal/need activation -> candidate actions
             -> reflex / utility / bounded plan / typed deliberation
             -> CommandProposal
```

Reflex, utility, and bounded GOAP tiers are deterministic. Model deliberation is optional,
receives an allowed action set, and must return a typed proposal; provider failure falls back to
policy. Runtime assignments cap which tier may act. Relationship changes require a visible
same-branch source event and preserve immutable causal history.

## Population engine

Population operates at three levels:

| Level | Representation | Use |
| --- | --- | --- |
| Statistical | Parquet distributions queried with DuckDB | millions of potential people and cohort analysis |
| Materialized | persistent person and compressed state | households, occupation, finances, beliefs, and scheduled background updates |
| Active | full in-scene cognition state | perception, planning, relationships, and optional model calls |

Pools are immutably bound to a world and branch. Generation streams bounded batches. Filtering,
weighted sampling, stratified sampling, and aggregates execute in DuckDB. Lifecycle transitions
preserve persistent state and monotonic world steps.

## Scenario and evaluation lab

A scenario version specifies a base snapshot, world setup, cohort, intervention, allowed actions,
horizon, stop conditions, runtime/model assignment, seeds, verifiers, and metric contracts.

The lab creates an isolated branch per trial, executes typed proposals, records the trial ledger,
normalizes verifier facts, reduces metrics, and builds a cohort report. Jobs checkpoint per trial,
support cancel/retry, and restore completed inspection history after restart. Inline jobs
interrupted while `RUNNING` restore as retryable failures. For queued jobs, PostgreSQL
stores the pinned request, attempt, progress and result. RQ delivers just the job ID and
attempt to a worker. A PostgreSQL session lock identifies that worker for the attempt.
An API restart leaves its work running. On inspection, a lost worker leaves a retryable
failure or a cancellation. Only its recorded unfinished trial is marked interrupted.

Calibration compares a synthetic report with versioned evidence. Review approves or rejects the
proposal. Promotion registers an approved immutable version; selecting a runtime version remains
a separate operator decision.

## Storage map

| Store | Data |
| --- | --- |
| PostgreSQL | identity, roles, worlds, branches, projections, actors, entities, sessions, characters, games, minds, lifecycle state, experiment catalogs, telemetry, and ledgers |
| Redis/RQ | experiment queues, job delivery, retry coordination |
| Qdrant | semantic lore and retrieval collections |
| Parquet + DuckDB | large persona pools, cohort queries, population analysis |
| Artifact volume | snapshots, trial outputs, reports, calibration records, replay bundles |
| Static bundle | compiled React application under `static/v2` |

## Package map

```text
TableTop_DM/
├── identity/                 accounts, sessions, roles, audit
├── kernel/                   contracts, command bus, state, branches, API
├── domains/tabletop/         tabletop commands and user portal
├── persona/                  schema, generation, validation, compilation
├── cognition/                subjective state and layered decisions
├── population/               cohorts, Parquet/DuckDB, lifecycle
├── experiments/              scenarios, trials, metrics, reports, calibration
├── frontend/                 React source
├── static/v2/                production frontend bundle
├── infra/                    migrations and Compose
├── scripts/                  lifecycle, tests, readiness, wheel verification
└── tests/                    unit, contract, integration, browser suites
```

The broader workspace concept used to guide the role-specific surfaces is available as the
[multi-surface interface concept](../frontend/design/simulation-kernel-multi-surface-concept.png).

## Non-negotiable invariants

1. Models never own world truth.
2. Human identity, simulation actor, persona, body, mind, and runtime remain distinct.
3. Canonical truth, observation, belief, memory, relationship, and narration remain distinct.
4. Persona profiles and scenario definitions are versioned and reproducible.
5. Every stochastic decision records its seed.
6. Every model decision records model, prompt contract, policy, runtime, and trace provenance.
7. Canonical mutations pass through typed validation and authorization.
8. Experiment branches cannot mutate canonical state.
9. Verifiers emit normalized facts with evidence.
10. Synthetic results are hypotheses, not human ground truth.
11. World-scoped roles and capabilities never leak across worlds.
12. Secrets, credentials, private notes, and secret entity state never enter public projections or
    client-visible logs.

### Embodied population and routines

Optional `life.planning` introduces a finite daily intention menu. `population/planning.py`
selects feasible goals from own bodily needs, configured destinations/priorities and current local
physical conditions; it never reads another body's hidden cognition. Goals commit through the
same world-clock handler, using the existing local movement helper and Activity execution.
Private bounded day/goal counters measure fulfillment, not resources. Actual inventory, health,
fatigue, work and position remain solely on the body. Fixed retry/day/need boundaries preserve
coarse-versus-split behavior. The same routine runs across physical relevance changes, and goal
IDs and choices stay outside sensory projections.

With `life.planning.motivated`, the trusted API composition injects an authorized input reader
(`kernel/api/npc_goals.py`). It builds the NPC's own perception-scoped character context from
event-time grants, requires projected experience to be current, and resolves the exact pinned
CHARACTER profile. Approved deep traits are reconstructed from its immutable blueprint because
durable compiled profile rows omit those fields. No private authored card read is needed by the
clock executor. `cognition/goal_motivation.py` validates each belief against a matching perceived
source claim, caps confidence, and derives bounded motive weights and believed-danger avoidance.
`population/motivation.py` freezes these private inputs under the normal clock lock; the handler
alone commits choices and effects. Missing authority, binding or evidence projection fails closed.
Replay uses committed deltas rather than rereading current minds. This links subjective cognition
to the finite physical goal menu.

The DM character-card association API links an existing canonical body to a saved card without
creating a player account or party seat. Reference locking and durable body-scoped advisory locks
serialize competing associations; durable updates touch association columns only. Persona pins,
mind state, controller assignments, population identity and body resources remain separate.

`population/runtime.py` connects the existing `PopulationLifecycle` to typed canonical commands.
Each embodied member refers to exactly one existing body. Private branch-local member/history
projections hold identity, lifecycle and selected mental metadata; the body's canonical projection
alone owns health, inventory, hunger, fatigue and work output. Binding preserves the independently
pinned character card/persona/mind. Archived source finances are never imported.

Each physical activity stores its own identity, body, start, progress, completion time, and
actual resource inputs and outputs. The due time forecasts completion while work can proceed.
An interruption clears it until work resumes, and a completed activity records its finish time.
Accounting describes changes already applied to the body's resources. When the clock replaces
an activity in the same command, that activity's last accounting record goes into the clock
event with its existing restricted audience. This keeps the physical projections independent
of clock-step partitioning.

An automatic phase switch records its trigger on the new activity and that trigger's cause and
time on the displaced phase. Resuming the previous activity preserves its identity, outputs
and recorded interruption.

Migration 011 adds source binding evidence, scoped foreign keys and freeze guards. The command
transaction locks and hashes the materialized source, commits the binding with projection/event/
outbox, then prevents legacy state or transition writers from changing that source. Reference
execution validates the same source under its command lock. Live API reads overlay the canonical
member rather than treating the frozen source's activation state as current.

`population/routines.py` advances persisted WEED/REST/EAT phases at completion, need and weather
boundaries inside the existing clock transaction. Deterministic phase IDs and a recorded policy
version support replay. Physical proximity determines automatic lifecycle relevance; connection
or camera presence is never an input. Trial copies resolve identity scope from their own branch
and cannot bind another source. Whole-population planning and richer occupations remain separate.

For an enabled routine on a bound NPC, physical relevance also selects when its explicitly
assigned autonomous controller can submit detailed actions. The runner checks its current scene
before policy generation. The command resolver checks it again under the same branch lock used
for the action. Offscreen deferral only changes the controller's next poll time. The clock retains
authority over elapsed routine work, and the NPC retains its identity, controller budget, and
canonical body state.

`population/life.py` adds an opt-in physical schedule to those same routines, under policy
`npc-routines-1.1.0`. A bounded event loop advances all participants to shared movement, need,
sleep, weather and appointment boundaries before choosing their next phases. Travel applies the
same pure cardinal movement/collision helper as manual moves and changes the one canonical position.
It never relocates a body merely to satisfy a meeting. Daily sleep uses simulated time; injury or
accepted human input can wake a sleeper. Captured autonomous actions recheck sleep under the command
transaction, and the character runner preserves its controller budget while the body sleeps.

Social obligations are private branch-local records, not cognition. Attendance requires capable,
awake, physically present participants, and only joint elapsed attendance earns progress. Missing
participants, interrupted attendance and deadlines can cause a missed occurrence. Recurrence stores
counters and the latest outcome rather than creating unlimited jobs. Actual dialogue, beliefs and
relationships still require their existing perception-scoped source events. Scenes expose physical
travel/sleep/social activity but omit plans, destination, route and schedule progress.
