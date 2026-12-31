# Continuous character simulation

## Audit and plan

The initial code is main bf0bf40 plus the independent Trial 02 runner from
58b586d. The older runner and hosted world defaults are comparison controls.
Orderly 83 established actor-scoped listening, held fragments and interruption.
Orderly 85 fitted nine receipt gaps, including model latency, to the time a
listener would have had with immediate access to the **entire** line. That
fit does not validate human conversation. The old clock bounded a slowdown
at 12 game seconds per line. The independent acoustic floor was 1.2–4 wall
seconds. Trial 02 had 310 yielded bids out of 421. A speaker's 82-word
statement was answered in 7.864 seconds. Slowing the world alone cannot hide
the last words of a message that has already been delivered.

Reuse the game clock, branch projections, offscreen routines, action time,
typed controller grants, A2A decisions, listener-specific observations,
spatial masking, command replay and per-role model routes. The old routine
projection tracks one occupation per body. Changing it would change prior
work saves. Use an opt-in companion projection for compatible physical
behavior, separate from claims of inventory, crafting or quest success.

| Candidate | Decision |
| --- | --- |
| Scheduled activities and small state machines | Track resource use, progress, pause, resumption, termination and recurring work deterministically. |
| Event-driven scheduling | Wake each mind for new perceptions, chosen deadlines, completion and invitations. Keep model work outside the owner thread. |
| Utility scoring | Select compatible routine work from authored opportunities, priorities and needs when no principal is deciding. |
| Full planning or a behavior tree | Existing population routines already plan. Do not add a second general planner or require paths through a conversation. |

## Acceptance plan

1. Keep time in simulated seconds. Integrate native scoped activity commands,
   checkpointable progress, private speech schedules and observational views.
   Keep operational clocks and replay speeds separate.
2. Exercise a controlled model and clock before live calls. A must hide a
   random late rental term before delivery and forever after a cut. B and C
   must admit eight dinner members and eight household members plus one
   private bond, with no prescribed outcome. D must permit travel, change
   of formation, speech and threat interruption. E must allow comfortable
   silence with progress and a new opportunity. F must restore activities,
   position, ties and intentions across a process boundary. G must measure
   unrelated work at several sizes and allow a newcomer to observe progress.
3. Require per-event evidence, no duplicate application, no private suffix in
   audience records, and no model traffic on an unchanged tick. Validate
   clock scaling and late results, halt for failures, then run isolated live
   samples with the assigned routes. Report what was actually demonstrated.
4. Publish separate host records with speech onset and delivery, questions,
   belief boundaries, failed proposals, nonverbal receipts, costs and replay.
   Preserve all prior records. Retain legacy behavior outside opt-in games.

## Timing model

Use 160 words per simulated minute as an adjustable starting rate based on
the [telephone turn analysis](https://languagelog.ldc.upenn.edu/~myl/languagelog/archives/003423.html).
A [cross-language response study](https://pmc.ncbi.nlm.nih.gov/articles/PMC2705608/)
measured transitions after questions, including visible responses. Its average
is not a timeout. There is no prescribed response deadline. Pauses and activity
durations are choices or authored workload inputs. Phrase boundaries are a
delivery granularity, not an upper bound on speaking time. Receipt timestamps
round up to the kernel's next whole second. A prepared answer has no effect
until the speaker releases the corresponding fragment.

The shared clock advances independently of inference. An observer can
rescale recorded times without changing the game. Explicitly quiet sleep
or travel can be evaluated at higher speed if no decision, combat, interrupt
or observation is pending. Reevaluate every simulated second. Avoid treating
silence as an implicit vote to accelerate.

## Implementation and limits

Follow the [test and run instructions](TESTING.md#continuous-character-checks).
The reference runner samples each world for a chosen number of simulated seconds.
At the observation boundary it stops dispatch, waits for outstanding responses,
checks receipts, replays the branch and reads back a private checkpoint. An open
sentence or job remains unfinished. The boundary does not end a conversation or
advance the plot. The dinner opens with an interruptible 900-second meal as a
scene condition. Imported beat offsets are scaled by 3,600 in the isolated copy
so a morning opportunity six beats later cannot fire six seconds into dinner.
These are experiment inputs. No human attention limit is inferred from them.

The host samples physical progress and releases due phrases at the next available
controller opportunity. Adjust `--wpm`, `--span` (default six words), `--speed` and
`--quiet-speed`. A pause or punctuation can end a fragment earlier. The model can
select its own rate and pauses. An authorized controller has a configurable action
grant (`--max-steps`, default 1,000 per seat) and provider output and retry limits.
Grant loss suspends that seat. These operational constraints are separate from
the length of an exchange. An eligible role can have one outstanding request.
The world advances each simulated second even when a response
is pending. Local processing and grant cooldowns can delay delivery. The clock
does not jump over ticks to compensate. Sleep or quiet travel may run faster only
when the scheduling checks admit it. The live measurements use equal rates.

The additional command describes observable behavior and resource use. Existing
economy, inventory, travel, story and combat commands still own their effects.
Private memories, signals, route plans and prepared speech are host checkpoint
data. Restoring them does not issue new credentials or resume provider requests.
An ordinary speech submission by a different client still speaks one whole line.
No renderer, shared campaign database, or production autonomous service is needed.

The report counts completed utterance duration from schedule to final receipt,
including pauses. Overlap estimates use the active schedule through the last
released phrase and exclude recorded pauses and wholly undelivered drafts.
Actor-seconds count simultaneous work and those speaking intervals once per
body per second. A reply gap is relative to the linked fragment or, separately,
the completed source statement. Negative offsets mean the reply began before
that source finished. Preparation begins when the host dispatches a decision.
A question mark and an explicit reply link are measurable proxies. Silence,
unlinked answers and privately settled subjects require interpretation.
The host replay exposes no pending text. It is unsafe to distribute to players
because the file includes the combined record for all observers.

## Continuity of thought

An intention contains the original words or idea, simulation time, intended
listener and a position in the actor's private observations. The character
can revise its wording, judge relevance, reconsider a commitment or abandon it.
An abandoned idea remains in the actor's recall index. No elapsed time
automatically promotes, executes or deletes an idea. The owner can inspect a
past topic, explicitly speak again or remain silent. A speaker who resumes a
paused voice uses its remaining words. Replacing it starts a new phrase.
If a second idea for speech arrives behind a paused statement, the owner
gets one invitation to weigh both. Taking another step does not repeat that
invitation. Listening can include a time chosen by the listener for another
look around. The listener can also leave that time open and react to a cue.

Each listener can request a decision at the same time. A worker exists only
while it has a request. A speech-only cue first asks the assigned model for
a compact personal appraisal. The character supplies both interest and its
own threshold. It can choose to keep listening or explore a response. Calls
and costs from both phases count. A reply uses the listener's hearing revision.
Newly heard words can send the draft back for a second look before speech
starts. No global revision or roster order determines the answer. A reviewed
response can proceed in a busy room. Further sounds can prompt interruptions.

The character may choose planning seconds. An ordinary linked reply without
a selected delay budgets its first phrase at the chosen speaking rate.
The world owner orders ready voices by intended start. A late model cannot
backdate a command or displace an earlier accepted action. Overlap can
obscure words. A phrase and a step still require separate authorized receipts
on the same controller. Provider completion times can change a live run.
Deterministic replay covers the accepted commands.

The A2A transport retains its 16 observations. The private journal retains
heard labels across reads. An invitation includes recent changes, selected
important labels, current work and the character's own summary. A summary is
a belief. It cannot give another character access to the source. A missing
authorized receipt is reported separately from deliberate masking. The
runner samples attention once per simulated second and records pending calls
at the measurement boundary. An unscheduled character has no inferred motive.

## Conversation recovery

An open-ended drink can occupy the mouth indefinitely. A blocked voice pauses
and gives its owner the chance to change the physical job or abandon the thought.
If a speaker proposes additional words while talking, the words become a private
thought to reconsider. They cannot be spoken without another decision. During
long deliberation or silence the runner reads a fresh authorized observation
after eight pending fragments, half the size of the current A2A hearing window.
This requires no new model call and cannot recover masked content. Two ordinary
voices two steps from a listener can produce an intelligible first and last
phrase with an indistinct middle. Receipt links must never fill that gap by
joining the listener view to the host transcript.

The ordinary background controller also accounts for speech during withdrawal.
Speaking does not consume physical time, but each command spends a controller
step. With a spare step an answered question can coexist with the pending plan.
The runner traces back through consecutive accepted speech receipts in the same
epoch, body and binding. When only one step remains and withdrawal is still in
progress, the runner waits to reassess the plan against the next ready scene.
This preserves the opportunity to recover without forcing a particular action.

## Trial 03 evidence

Three independent 1,200-second reference worlds ran concurrently with equal
base and quiet rates. The private lab record retains the searchable text,
call indexes and hashes. These aggregate results omit all private dialogue.

| Scene | Wall seconds | Accepted | Statements with words | Phrases | Linked answers | Calls | Reported USD |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Dinner | 1271.359 | 534 | 74 | 234 | 41 | 713 | 6.2490 |
| Home | 1255.844 | 472 | 110 | 384 | 34 | 461 | 2.8809 |
| Road | 1248.250 | 375 | 43 | 250 | 12 | 284 | 2.4949 |

Each final receipt set matched the authoritative event set. Branch replay,
checkpoint readback and observer evidence checks passed. The host replay was
checked in Chromium against all 1,381 receipts, including a listener missing
the middle of a warning. Four of 64 road steps fell within the mover's own
speech. There were overlaps but no explicit live interrupt selections.

Two speakers independently resumed after an 894-second pause when the
opening meal finished. One statement spanned 909 seconds including that
pause. At home no words were delivered in the last 796 seconds. Some wake
conditions were indefinite. Silence alone cannot establish satisfaction.
Among 291 rejection records, 146 concerned an existing voice, 127 a physical
resource or transition, 16 a statement that had finished and two unavailable
speech. A record can concern just one component of a larger proposal.

The live samples preceded the corrections for blocked mouths, deferred second
thoughts, silence collection, elapsed pause context, timed wake validation and
the background controller's last-step race. Offline regressions cover these
changes. No paid comparison after those fixes was made. These observations
do not establish that the models will naturally rephrase after a long break.
They also do not compare 1× against an accelerated run on the same workload.
