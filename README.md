# TableTop DM

![A coastal village comes to life from a tabletop map as a party crosses a bridge and a gardener keeps working.](docs/images/tabletop-dm-banner.png)

TableTop DM is a local-first tabletop platform with a persistent world that can keep moving
between sessions. Host a game with friends or play with characters whose autonomous choices draw
on their card, backstory, and observed play history.

The [Guild Master experiment runner](docs/TESTING.md#guild-master-conversation-trials)
uses isolated reference games for live, concurrent conversations and movement.
It needs private scene files and separately billed model access. It leaves hosted saves alone.
The optional [continuous simulation](docs/CONTINUOUS_SIMULATION.md) lets a character
think during a meal, pause a sentence, keep walking or stay silent. A private host
replay separates spoken phrases, listener receipts and proposed actions.
In [Trial 04](docs/CONTINUOUS_SIMULATION.md#continuity-of-thought), each listener
can reconsider a private draft while others speak or move. The live host view
shows the active thinkers and accepted actions at all three tables.

The [general check API](docs/API_AND_WORKFLOWS.md#general-ability-and-skill-checks)
lets a player describe a goal and method, another character offer help, and a
DM resolve uncertainty with the current character sheets. The API records a
ruling. Any resulting change in the world needs its own authorized action.

To try a ruling, choose an AI DM model in **Admin Dashboard → AI providers**.
In Campaign Console, open **AI DM permissions**, check **Enable the AI DM in
this world** and save.
Keep the Compose operator runner online. As a player on a live run, open
**Game Console → Try a different approach**. Enter a goal and a method,
optionally select someone nearby and press **Ask for a ruling**. The answer
updates in place. Ordinary dialogue remains speech. See
[live AI rulings](docs/API_AND_WORKFLOWS.md#live-ai-rulings) for privacy,
provider use and manual recovery.

[Quick start](#quick-start) · [Role setup](docs/ROLE_SETUP_GUIDE.md) ·
[Campaign roadmap](docs/AUTONOMOUS_CAMPAIGN_CHECKLIST.md) · [Documentation](#documentation)
[Local real-time campaign checklist](docs/REALTIME_CAMPAIGN_CHECKLIST.md)

The Campaign console's **Library** accepts private PDFs for the active world. Search the
DM Books or Lore section and open the cited page. The local index works with the language
model offline. See [Library uploads and lookup](docs/API_AND_WORKFLOWS.md#private-campaign-library).

## Watch six characters play

Choose **Use six different models** in Last Lantern for a mixed OpenRouter
party. Cinder uses Gemini 2.5 Flash-Lite, which also backs up Serev.
For local recovery, [configure LM Studio or Ollama](docs/OPERATIONS.md#openrouter-defaults-and-artwork).
The [model comparison](docs/verification/last-lantern/models-80.md) records
the tested routes and their limits.

To try the [activity scheduler and conversations](docs/verification/last-lantern/activities-77.md),
set `TTDM_LANTERN_RUNTIME=activities` in the server process before
starting a **new Princess Escort**. The default remains Step 76.
Each character can keep a conversation in mind while moving, reconsider
the wording with a fresh observation, or let the subject go. The setting
stays with that escort. See [host setup](docs/OPERATIONS.md#last-lantern-host).

In a new activity escort, two pairs can speak at once even when they
share a table. Speakers addressing the same companion still
[take turns](docs/verification/last-lantern/fair-79.md). Recent missed opportunities
can help a slower responder. When the line ends, everyone has a fresh chance to
respond. A companion can return to an earlier question, react to a new
remark or stay quiet. Other groups can talk and move at the same time.

Players in these activity escorts can also interrupt someone they heard
or hold a thought until a turn opens. A character can keep walking while
waiting. When the opportunity returns, they decide again whether to speak,
wait longer or drop the subject. A player who still has more to say can
hear other voices mid-phrase, decide privately whether to continue, pause
or abandon the thought, and choose fresh words at the next opening.
The chat map shows only delivered speech. The [Scenario Lab checks](docs/TESTING.md)
exercise this with the six Last Lantern characters.

On a fresh Last Lantern board, a nearby conversation can make a quieter
voice harder to understand. Open **Expand map → Chat map** to see who
actually heard each line clearly. A passerby can hear a remark without
taking either person's turn. See the [parallel conversation test](docs/verification/last-lantern/parallel-82.md).

On a new Last Lantern table, model players can use the interval between
steps to speak or listen. Their chosen step can survive a companion
walking alongside them. The [escort comparison](docs/verification/last-lantern/steps-76.md)
separates failed moves from speech that never reached anyone.

When people move around a speaker, a character can decide whether to keep
talking to the same companion. A speaker can separately allow distant
passersby to overhear. A handoff still needs current information
about who is nearby. See the [speech comparison](docs/verification/last-lantern/speech-75.md)
for the six-player controls and the live escort.

The [six-player activity comparison](docs/verification/last-lantern/activity-74.md)
uses Nera, Torren, Lark, Serev, Cinder and Vesper. Try watching the same
speaker on the board and the chat map. A traveller can speak during
physical recovery, let a question wait when a friend falls behind and
resume the conversation when they recognize that friend. A volunteer
can keep pace with the escort or choose a separate route. At a fork,
in danger or on losing contact, they decide again.

For a fresh [Last Lantern game](docs/LAST_LANTERN.md), start Docker and run
`python scripts/manage.py start --lantern`. Open **Admin Dashboard → Last Lantern**,
choose controllers, then select **Prepare six players**. Wait for **Ready**.
Choose the outing before pressing **Start game**.

| Outing | How to start | What to watch |
| --- | --- | --- |
| Guided outing | Choose **Rules for everyone** before preparation, leave exploration off, then press **Start game**. | Try the map and return to the hearth without API charges. |
| [Princess escort](docs/LAST_LANTERN.md#the-princess-escort) | Give the DM a model and each player a model or independent agent. From **Ready**, press **Play the princess escort** directly. | Can the volunteers rally, negotiate or fight, and stay with Elara? The director pauses at the ending or after 30 active minutes. |
| [The Missing Shipment](docs/LAST_LANTERN.md#the-missing-shipment) | Enable exploration before preparation. Press **Start game**, wait for **Explore**, pause, then select **Play The Missing Shipment**. | The six start another session together. They can split up, share clues and recover cargo over up to three active hours. |

See the [GUI walkthrough](docs/GUI_PLAYTEST_GUIDE.md#play-the-last-lantern-demo)
and [what happened in two escort runs](docs/verification/last-lantern/2026-12-22-escort.md).
Hosted decisions can spend API credits.

During the escort, a player can speak while moving or wait for a fresh
look at the group. A quick reply can take a breath without freezing
other conversations. The chat map shows who actually heard each line.

On the escort, each hosted volunteer can keep a private intention across
turns and change it as the trip unfolds. Companions learn through speech
and visible work. Watch for someone staying with Elara, checking for
relief or choosing to leave. A volunteer reaching the quay alone cannot
finish her journey.

On the escort and The Missing Shipment, a hosted player can pair a remark
with one available next action. If another player speaks first, the original
speaker can reconsider on a fresh view. Watch the separate action in the
feed to see what happened. The [follow-up review](docs/verification/last-lantern/2026-12-23-commitments.md)
explains what the host can verify.

Nearby players can weigh speech and movement at the same time. Actual
lines still take turns when listeners overlap. A distant companion walking
can leave an escort's own single step valid. See the
[six-player comparison](docs/verification/last-lantern/2026-12-23-freshness.md).

Once an escort reaches the final gathering, waiting is a valid choice.
The player can also choose to leave. A new warning interrupts automatic
travel, even if it repeats earlier words. See the [escort replay analysis](docs/verification/last-lantern/2026-12-23-gathering.md)
for the difference between a spoken plan and a recorded trip.

On the Last Lantern board, leave **Chat map** on to see the latest speech
and who heard it. Select **Show on map** beside a remark to replay the
moment. Each hosted traveller keeps their own observed landmarks and
outcomes. Talking can overlap a chosen journey. See the
[memory and chat map rehearsal](docs/verification/last-lantern/2026-12-23-memory.md)
for an example where five reached the gathering and one remained apart.

Hosted players see named travel choices. During a hosted outing, an
automatic trip after speaking needs both a selected route and a clear
personal statement naming the same place. Ambiguous remarks leave the
next decision with the player. See the [navigation rehearsal](docs/verification/last-lantern/2026-12-23-directions.md).

On an escort, players can keep a chosen trip while chatting. If they start
repeating the same trip between landmarks, they get a reminder of the
stops they actually reached and can still turn back. See the
[six-player retest](docs/verification/last-lantern/2026-12-23-speech.md).

With companions in earshot, a player can choose a remark with a step.
On an open stretch of road a hosted escort can also answer a question
while walking. The player chooses the words, direction and whether to
combine them. A silent step leaves the question open.
Players can also listen after a step and decide what to say from the
new scene. Their own bonds, experiences and conversations can matter
alongside the escort. Nobody is required to fill a silence.
See the [six-character comparison](docs/verification/last-lantern/2026-12-26-character-conversations.md).
The chat map shows the words only when the game accepts the speech.
Anyone who sees the traveller can consider meeting up, including people
who never volunteered to guard. Check where each person actually stood
in the [walk and talk replay audit](docs/verification/last-lantern/2026-12-24-walk-and-talk.md).

Hosted escorts estimate which visible companions can make out ordinary words.
They can raise their voice, move closer, seek an answer or let the matter drop.
Nearby pairs can talk independently. An unanswered personal question can
survive a change of plans. Players can ask Elara or the captain a direct
question between story beats. Either NPC may answer or let it pass.
During a hosted escort, a player who gets interrupted can remember the
subject and listener, keep walking, and decide later whether to pick it
up again. A private thought never appears in the feed. See the
[conversation tests and live replay checks](docs/verification/last-lantern/attention-72.md).
The [hearing and route check](docs/verification/last-lantern/2026-12-24-hearing.md)
compares those choices with who actually received clear words on the chat map.

Players can talk on a step while someone else considers a reply. At a
meeting they can see who is nearby and who is still approaching within
sight. The escort allows extra time for someone making progress, even
after the initial 90 seconds. The [gathering report](docs/verification/last-lantern/2026-12-25-gathering.md)
checks the six players' actual positions and speech.

The director uses your [OpenRouter settings](docs/OPERATIONS.md#openrouter-defaults-and-artwork)
automatically. Choose **Use six different models** for a mixed party or
**Rules for everyone** to play without API charges.
The mixed preset selects `tencent/hy4.1-flash` for Serev. Existing tables
keep their selected models. See the [moving speech and provider comparison](docs/verification/last-lantern/2026-12-25-moving-speech.md).
Expand **Secondary models** to choose a backup for each hosted seat. A configured
local Ollama model comes last. **Company** shows the actual model, failure counts
and retry times. Use **Change models** while the table is ready or paused.

For unscripted travel, check **Explore until I call the meeting**. The DM watches
for repeated routes and can introduce optional work. While paused in exploration,
**Play for one hour** runs on the server and pauses the same table at the end.
See [unattended play](docs/LAST_LANTERN.md#unattended-exploration).

Use **Expand map** to follow the party live. **Context** keeps current play beside
summaries, **Ledger** searches the recorded transcript, and **Replay** moves through
past positions without affecting the game. See [watching an outing](docs/LAST_LANTERN.md#watch-and-review).

After the guided outing shows **Completed**, select **Continue adventure** to
play another session with the same characters and history. The escort and
shipment instead return to paused **Explore** at their ending or time limit.
**Prepare six players** starts a different world.
See [continuing a campaign](docs/LAST_LANTERN.md#continue-a-finished-adventure).

## What works today

- **Admin Dashboard → AI providers** lets you [choose the game's models](docs/GUI_PLAYTEST_GUIDE.md#choose-models-in-the-dashboard).
  Start with Ollama or LM Studio, or opt into OpenRouter or an OpenAI-compatible HTTPS service.
  Assign separate models for the AI DM, character creation, dialogue and character decisions.
  Visiting players such as Hermes and Iris keep their own models and API keys.
  See [OpenRouter defaults, local recovery and artwork](docs/OPERATIONS.md#openrouter-defaults-and-artwork)
  for host configuration and the optional image command.
- In **Dungeon Master → AI players**, [add a player from a blank sheet](docs/HERMES_A2A.md#start-with-a-blank-seat).
  A connected agent creates and plays its own character. Alternatively, a configured model can
  author the character for the built-in runner. The game rolls HP and armor once and the
  agent ranks its six abilities. Open the roster to inspect the result.
  A host can [continue an enrolled A2A player](docs/HERMES_A2A.md#continuous-hosted-play)
  after each 1,000 accepted actions while the campaign is live.
  [Independent trips](docs/HERMES_A2A.md#independent-trips) let each peer walk toward
  a visible landmark, change plans or travel alone. Announcing a trip spends a
  speech turn. Only accepted movement changes a character's location.
  Nearby peers can offer a travelling pact. An identified attack on a member can
  interrupt another member's trip if they witnessed it.
- In **Dungeon Master → Sessions**, use **End session** on the live session to
  bring the table back to the lobby. **Download DM sheet** saves the public recap
  and private critique together. Keep that file private.
  [Review an outing](docs/GUI_PLAYTEST_GUIDE.md#review-a-finished-session) or
  [configure a host return objective](docs/HERMES_A2A.md#ending-an-outing).
- [Join from another computer](docs/GUI_PLAYTEST_GUIDE.md#join-from-another-computer)
  with a separate player account and your own character.

- Scenario Lab runs the version you select and identifies it in the resulting report.
  On the managed stack, the worker runs trials in the background. Reload the tab to
  follow the job, stop it, or retry a failed attempt. See the
  [Scenario Lab workflow](docs/API_AND_WORKFLOWS.md#scenario-run-and-calibration-workflow).
  A live submission failure leaves the report empty.

- Hosted games reserve seats until invitees accept or decline. After acceptance, the DM assigns
  a playable character. [Seat two players](docs/GUI_PLAYTEST_GUIDE.md#2-seat-two-characters)
  and share public session notes while keeping DM notes private.
- Explicit character handoff lets a configured runner act while a player is away. The operator
  can choose OpenAI-compatible endpoints for model-assisted decisions and generated dialogue.
- [Connect Hermes Agent directly over A2A](docs/HERMES_A2A.md) to play an assigned
  character from its own perspective. The player sets an action limit and can take control back.
  A visiting agent can start a conversation with someone in sight, hear nearby replies
  and continue talking. Its client must stay connected and request each turn.
- When committed events invalidate a queued action, the runner can rebuild the character's
  context and choose again within a bounded retry budget.
- A critically injured character can withdraw from a perceived attacker and reassess whether
  to heal. The worker resumes the plan from committed actions after restart.
- Unattended characters can respond to speech they heard. The resulting line links to the
  original utterance in the event log.
- Character runners can change course after repeated ineffective strikes, back-and-forth
  movement, or a long chain of replies. An unavailable recovery pauses the controller.
- The narration API offers an operator's account, a spectator's visual account, and a
  character's own experience. Each line links to the committed event it describes.
- The world clock advances work, meals, rest, commutes, and appointments while the party is
  elsewhere. Changes in weather, danger, or bodily needs can interrupt and resume that activity.
- The [party API](docs/API_AND_WORKFLOWS.md#in-world-parties) lets a controlled character form a
  party, invite a nearby resident, and accept, decline, leave, or rejoin through that body.
  Residents with an active autonomous controller can negotiate, refuse, join, stop following
  a plan or leave. In a [local model test](docs/verification/npc-agency.md), a gardener joined
  a watch party and left when its leader proposed burning the community garden.
  Members can agree on a waypoint, transfer leadership, contribute supplies, and share testimony
  within hearing distance. A resident can distinguish a warning about a bandit
  from a direct threat. Answering one conversation leaves other requests open.
- The [creature API](docs/API_AND_WORKFLOWS.md#creatures-and-handlers) lets a handler ask
  a nearby creature to follow, stay or roam. A creature can refuse, remember who fed it,
  travel with a companion and eat from its own supplies while the party is away.
  [Two local trials](docs/verification/creature-agency.md) show both acceptance and refusal.
- The [unattended cast test](docs/verification/section-f/acceptance.md) verifies character recovery,
  conversation, weather interruptions, and a finite stopping condition with the production workers.
- Commands, snapshots, replay, and isolated trials retain a history the DM can inspect. The
  campaign roadmap tracks complete rewind, authored story direction, and an executable AI DM.
- World managers can [install a campaign definition](docs/API_AND_WORKFLOWS.md#campaign-world-setup)
  with locations, residents, starting character positions, factions, gods, and conflicts.
- Faction leaders can [schedule paid scouting and supply work](docs/API_AND_WORKFLOWS.md#faction-plans).
  The world clock processes those plans while players are away.
- Followers can [petition their god](docs/API_AND_WORKFLOWS.md#divine-interventions). Configured
  divine responses run on the same clock and account for a power cost, cooldown and expiry.
- World managers can [author set pieces](docs/API_AND_WORKFLOWS.md#story-set-pieces) with timed
  openings, prerequisites, optional choices and required world events. The same setup can lead to
  different endings as characters choose which opportunities to pursue.
- World managers can [protect a living character temporarily](docs/API_AND_WORKFLOWS.md#temporary-character-protection).
  A lethal hit can leave the character at 1 HP or pause the world before the hit resolves.
  Protection ends at a simulated deadline or a specified story milestone.
- World managers can [discover and call typed campaign tools](docs/API_AND_WORKFLOWS.md#campaign-operator-tools)
  to configure the world, manage its clock, find checkpoints, restore a timeline, and inspect receipts.
- An administrator can [grant a campaign DM service actor](docs/API_AND_WORKFLOWS.md#campaign-operator-principal)
  authority in one world. Checkpoint and timeline operations require an additional grant.
- World managers can [queue a durable operator task](docs/API_AND_WORKFLOWS.md#durable-campaign-operator-tasks)
  with an instruction and typed steps. The runner records verified receipts and resumes
  unfinished work after restart. A task can delegate a bounded set of steps to the same world's queue.
- A configured [campaign DM model](docs/API_AND_WORKFLOWS.md#natural-language-operator-instructions)
  can turn a world manager's instruction into a durable, typed plan and execute it under the world's
  grant. A generated task completes after the worker verifies the requested outcome in saved world state.
  A recoverable model failure prompts a fresh, bounded planning attempt while play continues.
  A temporarily busy controlled body resumes the original action after its cooldown.
  If a contact becomes unavailable or a quest check fails, the DM can replace the unfinished
  steps and continue toward the original goal with the earlier actions preserved.
  A `Quest route:` instruction lets it choose from the currently reachable authored approaches.
- The campaign clock can stop when a named body reaches its destination. Operator tasks can verify
  the arrival, rival faction setup, character survival and story progress against saved world state.
- World managers can [hold a branch at its committed boundary](docs/API_AND_WORKFLOWS.md#checkpoint-holds).
  The hold survives a restart and reports when the projector has finished the outstanding events.
- World managers can [capture a named campaign checkpoint](docs/API_AND_WORKFLOWS.md#campaign-checkpoint-capture)
  from a ready hold in PostgreSQL. The private archive includes the bodies and subjective state
  at that boundary and validates its dependencies before publishing a receipt.
- A world manager can [schedule checkpoints](docs/API_AND_WORKFLOWS.md#automatic-checkpoints)
  on the simulated clock or by event type. The existing world runner finishes the archive
  when the projector has caught up and resumes the branch.
- World managers can [set checkpoint retention](docs/API_AND_WORKFLOWS.md#checkpoint-retention)
  and pin checkpoints they need to keep. Campaigns preserve every checkpoint by default.

## Implementation details

The durable world runner claims the next clock step in PostgreSQL. Another worker can recover
the step if the lease expires before commit. Pausing cancels pending work, and a successful tick
records its result and schedules the next step together. Apply migration 014 before upgrading.
Apply migration 015 for [retained narration](docs/API_AND_WORKFLOWS.md#scoped-narration).
Apply migration 016 for [private decision origins](docs/API_AND_WORKFLOWS.md#controller-handoff-and-runner).
The ledger distinguishes human choices, operator actions, accepted advice, stand-in actions,
and NPC decisions. Characters still act on their own perception.
Apply migration 017 to retain how brief or elaborate a player's comparable replies tend to be.
The stand-in uses that cadence in grounded replies, including when the configured provider is
unavailable.
Apply migration 018 to let a player opt into automatic handoff when their console disconnects.
Choose a timeout in Character control. On return, **Take control** restores manual play.
Apply migration 019 for **Show character recap**, which lists what the character perceived
during the last recorded handoff.
Apply migration 020 so a stand-in can learn when the player mends their own wounds and when
they help someone who previously helped them. It considers help the character perceived and
people within visible spell reach.
Apply migration 021 for durable checkpoint holds. Existing campaigns start without a hold.
Apply migration 022 for durable campaign checkpoint archives and receipts.
Apply migration 023 for scheduled campaign checkpoints.
Apply migration 024 for checkpoint retention policies and pins.
Apply migration 025 for the active canonical continuation and its timeline lineage.
Apply migration 026 for durable campaign revision plans.
Apply migration 027 to activate a prepared revision on a paused successor timeline.
Apply migration 028 to resume play and world time on the restored timeline.
Apply migration 029 so rewinds can resume encounters, offers, death saves, action timing
and timed conditions from the archived moment.
Apply migration 030 to correct a living body's hit points or position while the restored
timeline is paused. Use in-world resurrection when the characters should remember the death.
Apply migration 031 to include selected corrections in the rewind itself and get their receipt
when the corrected continuation becomes active.
Apply migration 032 to reject narration requests that are still running when their timeline is
archived. Operators can still read narration they previously retained for audit.

Durable receipt inspection checks the current database grant, including when another API process
changes an actor's roles. A long-lived API's cached DM grant cannot preserve private access.

Ordinary command receipts omit internal quest, offer, and party projection deltas.
Read-all authority in that world allows inspection of the complete receipt and replay evidence.

Quests use manager-authored movement, defeat, trade or weeding objectives and rewards reserved
from the giver's actual goods/gold. Inspect a nearby giver, accept an offer, then complete its
objectives through ordinary actions. The personal journal follows committed outcomes, including
offscreen work. A quest can designate alternate contacts, item prerequisites, and multiple ways
to finish. Return to a capable nearby contact to claim the funded reward once. For a transferable
quest, its current holder can offer responsibility and the recipient can accept it. The console
shows prerequisites and each approach in the quest offer and journal. Console commands are
`/quest accept|status|claim <quest id>`. Offering a transfer uses the typed API.

Trade uses standing offers backed by the maker's carried goods or gold. In the console, inspect
an adjacent merchant and choose an offer to prepare a command, then send it. `/offer buy|sell
<item> <quantity> <unit price>` posts your own offer; `/trade <offer id> [quantity]` accepts its
fixed terms and `/withdraw <offer id>` returns your reserved resources. Both participants must
be capable, visible and adjacent; an exchange occupies both bodies for six simulated seconds.
Expired or cancelled offers return the unused reserve once. Whole-section verification and
independent acceptance remain separate from individual trade/quest implementation changes.

Attacks use canonical ability scores, weapon rules and training. Shortswords may use the higher
of Strength/Dexterity; unarmed attacks and spears use Strength. `/equip UNARMED|SHORTSWORD|SPEAR`
readies an owned weapon and spends the normal action cost. The live sheet follows current body
scores and attack/damage bonuses, while the authored character card remains separate.

New defeats start death saves every six simulated seconds: three successes stabilize, three
failures kill; a natural 1 counts twice and a natural 20 restores 1 HP. Saves use recorded
kernel-owned damage seeds. Healing can rescue a living body at 0 HP, and `/stabilize <target>`
provides adjacent first aid with a six-second action cost. Stable bodies recover 1 HP after
one simulated hour. Ordinary healing cannot resurrect the dead. Old zero-HP bodies are not
retroactively given a defeat history. `/rest short` takes one simulated hour and restores a
quarter of known maximum HP, rounded up. `/rest long` takes eight hours and also restores HP
and mana to known body-owned caps, at most once per 24 simulated hours. Physical effort or damage
interrupts rest. Offscreen NPC rest and sleep use the same recovery rules. World managers can
start an encounter with kernel-rolled initiative: six-second action windows rotate on the same
world clock, so absent participants never freeze offscreen life. These versioned continuous-time
rules retain ordinary per-body movement/action costs; they are not every tabletop ruleset.

Roster assignments prepare an uncontrolled body and pinned character binding before publishing
the seat and human control together. Failed preparation can be retried. Removing the last seat
keeps the physical character and its history, revokes human control and pauses its runner; it
does not revoke the account's world role. Apply migration 013 before starting this version.

With a world clock configured, each successful controlled physical action reserves that body's next
available simulated time. Combat, spells and other physical actions take six seconds. Speech and
quest bookkeeping do not reserve physical action time. Camera changes are presentation only and
neither wait for readiness nor wake the body. A five-foot grid step uses the body's speed
and rounds up to whole seconds (one second
at speed30, two at speed15). Retries reuse their original cost and receipt. Autonomous characters
wait without losing control budgets, while the world keeps moving. Guards expire after six
simulated seconds. Worlds without a clock retain their existing untimed behavior.

World managers can apply bounded timed conditions through `tabletop.condition.apply`. Timed
conditions stack independently from permanent conditions. Clock advances process expiry,
readiness and weather in time order, so incapacitated or busy people do not accrue offscreen
work or social attendance during blocked intervals. Living needs continue. Divine blessings
expire after six simulated seconds per requested turn; old remaining-turn grants start their
countdown on the first new clock advance.

Language models may propose dialogue or actions, but they never write canonical state. Typed
commands, world-scoped authorization, deterministic handlers, atomic transactions, and an
append-only ledger decide what actually happened.

Controlled relationship reactions now derive from frozen physical evidence: heard speech can
increase familiarity, and a perceived damaging attack can change trust and fear. Callers cannot
label unrelated events as promises kept or lives saved. New snapshots freeze entity identity,
controller and private metadata for nested trials. Apply migration 012 before running this
version; these snapshots remain foundations for complete campaign rewind, not whole-mind checkpoints.
See [snapshots and trials](docs/API_AND_WORKFLOWS.md#snapshots-and-trials).

Character knowledge retrieval uses learned testimony and pinned starting claims rather than the
world's public lore catalog. Older learned facts remain searchable after recent conversation
scrolls out of view. Operator directions cannot emit sensory evidence, and broad scene inspection
does not grant access to another body's memories. Generated replies use the same scoped sources.
See [character knowledge](docs/API_AND_WORKFLOWS.md#character-knowledge).

`POST /api/v2/cognition/decide` accepts an explicit `mode: "CHARACTER"` request with world,
branch, run, embodied entity and idempotency key. It uses the trusted pinned context/proposal
path, returns a proposal without committing, and rejects caller-authored context or action lists.
Legacy caller-authored evaluation remains restricted to privileged playtester flows.

Owners can read a character's canonical body at
`GET /api/v2/player/characters/<character_id>/live-state`. It returns current HP, status, mana,
inventory and equipment with the canonical branch/version, separately from the authored card.
Unbound cards report an authored source; missing or unauthorized bound bodies do not fall back
to old card values. Once a card has a body, card edits cannot change its HP, status, max HP,
armor or speed, or retarget its world. Use authorized world actions for live changes. Identity
editing and unbound-card setup remain available. The Player Dashboard shows live health, status,
mana, inventory, equipment, learned spells and conditions. It also shows gold, initiative,
training, spell costs and current death saves using the same homebrew rules as connected
Hermes players. It refreshes the selected sheet every
five seconds while visible, with a manual Refresh control. Loading and failed reads never show
old card resources as live state. Polling preserves unsaved character identity edits.

Melee proposals choose a target; the kernel resolves owned equipment, ability/training bonuses, reach,
visibility and conditions. Both spell entry points use registered ARCANE_BOLT/MEND definitions
and the body's learned spells. Cast/invoke share fixed power, cost and eligibility. New requests
cannot supply dice, bonuses, spell power or mana cost. The matching console accepts
`/cast MEND <target>` and `/invoke MEND <target>`. Merge and deploy this console/bundle change
together with its backend contract update.
Melee rolls use a recorded run seed and the next committed branch sequence. New identical
attacks get independent seeds; retries return the original receipt. Configured clocks enforce action
readiness, initiative windows, timed conditions, death saves and recovery as described above.

Voluntary actions share incapacity checks. A human-controlled sleeper can wake by a valid
action, including combat or magic; failed attempts leave sleep and resources unchanged. Sleeping
stand-ins wait for wakeup. Ordinary healing cannot resurrect a body marked dead.

Bound characters can now produce persisted, retry-safe action proposals from their pinned identity
and perception-scoped experience. The proposal endpoint uses local deterministic policy and the
perception-scoped movement, speech and tactical catalog. The proposal endpoint itself
does not execute actions, change a human assignment, or run a campaign.
See [character proposals](docs/API_AND_WORKFLOWS.md#trusted-character-proposals).

The console refreshes authorized scenes every 2.5 seconds while visible and resynchronizes on
reconnect or focus. It ignores obsolete/older responses, preserves drafts during background
refresh, and clears local state when choosing another character. Interrupted reads are marked
stale; actions wait for synchronization and projected experience. Unavailable live reads never
become demo scenes. Maps use per-zone configuration and every perceived positioned entity.
Unconfigured/out-of-bounds views use a coordinate grid instead of a fixed Harborport map.

The Game Console now offers **Let character act**, **Pause autonomy**, and **Take control**.
Explicit handoff starts a bounded local character policy through a dedicated executor;
the runner and perception projector continue without a browser connection. Controller epochs
prevent old human or autonomous actions committing after takeover. This is basic unattended
movement, contextual speech and responses to perceived attacks. Comparable human choices guide
direction, reply intent/volume, attack, withdrawal and visible-target priorities, with pinned
persona/card tendencies as fallback. At a visible story opportunity, a stand-in can choose an
offered route or walk away. Its choice draws on the pinned backstory, motives and comparable human
play. A one-attack guard and fixed-cost ARCANE_BOLT/MEND spells
expand combat when resources allow. An optional OpenAI-compatible adapter turns speech intents
into contextual generated utterances; you choose its endpoint, model and credentials. Generation
is off by default. Full tactical planning, relationship strategy and narrative goals remain planned.
See [controller handoff and runner](docs/API_AND_WORKFLOWS.md#controller-handoff-and-runner).

See [generated dialogue and tactical choices](docs/API_AND_WORKFLOWS.md#generated-dialogue-and-tactical-choices)
for activation, exact combat rules and current limits. No provider is silently selected or activated.

**Conversation speed.** In the campaign console open **Clock & activity**, choose
**Conversation pacing → Adaptive**, then **Run world** or **Apply clock settings**.
New Last Lantern games start in this mode. Existing clocks keep their current settings.
An in-world line gives everyone time to respond at ¼ world speed. Four one-second worker
ticks advance one game second. Overlapping conversations share the same interval. Initiative
runs at 1×. Set **Simulated seconds per tick** to choose how fast quiet time passes, or select
**Fixed speed** to use that rate throughout. A slower clock cannot make a character reply.

An opt-in persistent world clock now advances offscreen weeding and rest alongside character
actions, without a browser or nearby observer. Scheduled rain interrupts work at simulated-time
boundaries; returning players see inspected activity/progress in the console. A separate
`world-runner` uses an explicitly granted agent, epoch/step fencing and the normal atomic kernel
transaction. Configure pause, speed, stop boundary and downtime policy through typed commands;
see [world time and offscreen activities](docs/API_AND_WORKFLOWS.md#world-time-and-offscreen-activities).
Population binding, finite meals, daily sleep, local travel and recurring appointments now share
that clock. A routine-bound NPC with a pinned character and an autonomous controller adds
detailed character actions while physically relevant. Its background work continues between
encounters, and it keeps the same controller and unfinished tasks when the party returns.
Activities retain their next completion time while runnable and record actual resources consumed
or produced. When a clock step replaces an activity, its accounting remains in the clock event.
When a need or scheduled commitment pauses work, the activity retains why it paused after
it resumes.
Optional [daily planning](docs/API_AND_WORKFLOWS.md#daily-goal-planning) lets NPCs choose
among prioritized work/rest goals with daily limits, seek shelter, recover from displacement or
injury, and resume unfinished goals. No viewer or additional model provider is required.
Optional [belief/persona motivation](docs/API_AND_WORKFLOWS.md#belief-and-persona-driven-npc-goals)
lets bound NPCs weight duty, curiosity, care and recovery differently, reconsider goals after
perceived claims, and avoid places they believe dangerous. Only their own validated observations
and pinned CHARACTER persona inform those choices. The initial goal vocabulary remains work/rest.

## Product workspaces

| Workspace | Audience | Purpose |
| --- | --- | --- |
| Game Console | signed-in users | View a world, inspect visible events, and submit dialogue or typed tabletop actions |
| Player Dashboard | Player | Create, generate, import, inspect, and manage saved characters |
| Dungeon Master | DM | Create and host games, manage rosters, schedule sessions, and maintain public/private notes |
| Campaign Console | DM for the selected world, or administrator | Set up the world and story, run the clock, direct the AI DM, and manage timeline recovery |
| Admin Dashboard | Administrator | Create, edit, disable, or delete accounts; reset passwords; assign global and world roles; inspect audit history |
| Control Plane | Administrator | Create worlds, actors, entities, runs, snapshots, and isolated branches |
| Persona Studio | Administrator | Generate, validate, version, compile, and inspect persona blueprints |
| Population Studio | Administrator | Generate population pools, define cohorts, sample strata, and manage activation lifecycles |
| Scenario Lab | Administrator | Run reproducible experiments against immutable world snapshots |
| Run Inspector | Administrator | Inspect jobs, trials, ledgers, metrics, decision traces, and replay state |
| Calibration | Administrator | Compare synthetic metrics with evidence, review proposals, and promote approved versions |
| Settings | every account | Manage profile, password, locale, timezone, pronouns, and session state |

DM roster controls explicitly choose Player or Co-DM and can assign a player's saved character
when inviting them or updating an existing membership. Assigned player characters receive an
embodied viewpoint in the Game Console.

From Dungeon Master, open **Campaign console**. Setup accepts the typed campaign and story
definitions and lets you update live faction goals and divine rules. Clock & activity shows
simulated time, resident work, and what continues when players leave. Set a speed and choose
manual pause, a simulated time, or a body arriving in a zone. Story follows narration visible
from the selected viewpoint. The AI DM queue and its decision audit are private to world managers.
On a durable world with timeline authority, browse checkpoints, preview factual corrections,
restore a continuation, set temporary character protection, and resume from Timeline.

Open the Player Dashboard for your saved character's backstory and revision history. In the
Game Console, Character control reports the stand-in's comparable movement evidence and
uncertainty. Use **Let character act** when stepping away and **Take control** on return to see
what your character experienced during the handoff.

After an accepted action, the Game Console reloads that character's perceived scene and waits
up to eight seconds for the corresponding observation. Its feed renders observations once per
source event. A failed refresh preserves the accepted status and retries reads without resending
the action; switching worlds or viewpoints clears local drafts and ignores old responses.

Character cards support a validated backstory, motives, values, bonds, character secrets, and
starting knowledge claims in creation, JSON import, and editing. A deterministic `card_version`
identifies the current authored content. These claims do not grant canonical knowledge or activate
a stand-in. Authored edits now retain private immutable revisions. Assigning a saved character
to a game creates an initial binding that pins its card revision and `CHARACTER` persona to the
world, branch, run, body, and existing mind. Later edits do not silently change that binding;
an explicit successor binding adopts a selected revision without resetting experience or control.
The initial persona uses a deterministic card-seeded baseline with the authored fiction supplied
separately in character context. Accepted human movement now supplies separate private behavior
evidence without changing that persona, card, mind, or control ownership.

Persona APIs distinguish `CHARACTER` from `SIMULATED_PLAYTESTER`. Character compilation uses
in-world core/world traits and omits player controls, onboarding goals, GM relationships, and
interface preferences. Existing evaluation personas retain their playtester behavior. This is the
first knowledge-separation foundation; autonomous character context and unattended campaigns are
still tracked in the [implementation checklist](docs/AUTONOMOUS_CAMPAIGN_CHECKLIST.md).

Embodied context reads now share the perceived-scene service and validate remembered evidence
against same-branch frozen perception grants. Caller-authored cognition requests are privileged
playtester evaluation. Context reads now supply a versioned basic movement-attempt catalog for
controlled, capable bodies, using perceived self state and world-scoped authority. Hidden obstacles
do not filter choices; the kernel checks every attempt. Trusted character proposals and explicit
controller handoff now enable bounded unattended movement through the runner. Caller-authored
evaluation remains separate from live character inputs. Broader actions, narrative planning, and
broader player-history imitation remain in the implementation checklist. See
[movement behavior profiles](docs/API_AND_WORKFLOWS.md#movement-behavior-profiles).

The initial account is `admin` with password `admin123`. The first sign-in is restricted to the
password-change screen, and the replacement password must be at least 12 characters and not a
common default.

## System layers

| Package | Responsibility |
| --- | --- |
| `identity/` | Accounts, secure password hashing, sessions, profile data, audit records, and global/world role grants |
| `kernel/` | Actors, capabilities, typed commands, state transactions, events, visibility, snapshots, branches, replay, and API composition |
| `domains/tabletop/` | Characters, games, sessions, battlefield control modes, squads, unified weapons, dialogue, movement, combat, magic, economy, factions, divine effects, quests, and content rules |
| `persona/` | 80 versioned dimensions, dependency-aware generation, constraints, validation, provenance, compilation, and prompt budgets |
| `cognition/` | Perception, observations, beliefs, memory, relationship vectors, reflexes, utility policy, planning, and typed deliberation |
| `population/` | Parquet persona pools, DuckDB filtering/sampling, cohort feasibility, materialization, activation, and compression |
| `experiments/` | Immutable scenarios, trials, jobs, verifier facts, metrics, reports, comparisons, calibration, and consented telemetry |
| `frontend/` | React single-page application and role-aware workspaces |
| `infra/` | PostgreSQL migrations and the Docker Compose deployment |

The canonical mutation path is:

```text
proposal -> typed validation -> actor/capability/entity-control checks
         -> deterministic domain handler -> atomic projection update
         -> shared event/emission finalization -> frozen entity perception grants
         -> command/event/grants/outbox append -> derived cognition or narration
```

## Quick start

Requirements:

- Python 3.11+
- [uv](https://docs.astral.sh/uv/)
- Node.js 22+ with npm
- Docker with Compose v2 for durable operation

Install dependencies:

```powershell
uv sync --frozen
npm --prefix frontend ci
```

### Recommended: durable stack

```powershell
uv run python scripts/manage.py start
uv run python scripts/manage.py status
```

The manager creates a private `.env` with random database, Redis, and automation secrets; builds
the application; applies every migration; and waits for PostgreSQL, Redis, Qdrant, the API, and
worker. Open [http://127.0.0.1:8000/v2](http://127.0.0.1:8000/v2) and sign in.

To play your first session, create a world in **Control Plane**. In **Admin Dashboard**, create
each player's account and grant **Player** in that world. Each player signs in, changes their
temporary password, and creates a character in **Player Dashboard**. In **Dungeon Master**,
host a game, select each account and its **Playable character**, and start the game. The players
can then open **Game Console** to speak, move, and hand off their character. The
[role setup guide](docs/ROLE_SETUP_GUIDE.md) walks through these screens.

To try a first adventure from the desktop launcher, follow the
[GUI playtest guide](docs/GUI_PLAYTEST_GUIDE.md). It covers two-player setup, local models,
unattended world time, handoff, restart, and timeline recovery. The
[terminal and API playtest](docs/PLAYTEST_GUIDE.md) uses a separate Docker project and
includes checks for exact activity progress, stock, and authored choices.

Use the [campaign backup guide](docs/CAMPAIGN_BACKUP.md) to save a stopped durable stack and
verify a restore in a separate Compose project.

Stop without deleting data:

```powershell
uv run python scripts/manage.py stop
```

Reset this Compose project's volumes and rebuild a fresh installation:

```powershell
uv run python scripts/manage.py start --reset
```

`--reset` permanently deletes this project's database, queues, vector collections, and artifact
volume. It does not target unrelated Docker volumes.

The [campaign status API](docs/API_AND_WORKFLOWS.md#discovery-and-health) gives the DM the active
timeline, world clock, overdue work and worker availability. See the
[campaign workload limits](docs/OPERATIONS.md#campaign-workload-limits) for AI DM planning budgets
and task verification timeouts. The local stack binds to loopback. See the
[remote deployment guide](docs/NETWORK_AND_DEPLOYMENT.md#remote-deployment-requirements) for
authenticated HTTPS access when your players connect from another machine.

### Reference mode

Reference mode is useful for deterministic development without external services:

```powershell
npm --prefix frontend run build
uv run tabletop-dm doctor
uv run tabletop-dm serve
```

Open [http://127.0.0.1:8000/v2](http://127.0.0.1:8000/v2). Canonical state is process-local in
this mode, while file-backed experiment artifacts are stored beneath `artifacts/`. Use the durable
stack for restart guarantees, multi-process work, row-level security, and real queue execution.

For frontend development, keep the API running and start Vite in a second terminal:

```powershell
npm --prefix frontend run dev
```

Vite serves [http://127.0.0.1:5173/v2](http://127.0.0.1:5173/v2) and proxies `/api` to port 8000.

## Authentication and roles

Human browsers authenticate with a secure, HTTP-only `ttdm_session` cookie. Sessions last 12
hours. Five failed logins lock an account for 15 minutes; attempts during a lock neither extend
nor renew it, and the count restarts once the window lapses. Administrators can reset another
account to a temporary password, which forces that user to choose a new private password.

Roles are deliberately split:

- `ADMIN` is global and grants platform administration.
- `DM` is granted per world and enables Dungeon Master tools for that world.
- `PLAYER` is granted per world and enables Player tools for that world.
- A user may hold both `DM` and `PLAYER` in the same or different worlds.

Roles are never unioned across worlds: a grant in one world confers nothing in another, and a
world you hold no role in is not listed to you. Each account acts in the simulation only as its own
actor, so a proposal can never borrow another actor's capabilities or another actor's view of the
event ledger.

`TTDM_OPERATOR_TOKEN` remains available for local automation through the
`X-TTDM-Operator-Token` header. It is not the browser login flow and should not be distributed to
players.

## CLI

```text
tabletop-dm serve [--host HOST] [--port PORT]
tabletop-dm worker
tabletop-dm projector
tabletop-dm runner
tabletop-dm scenario [--cohort-size N] [--seeds ...] [--include-trials N]
tabletop-dm persona --seed SEED [--fixed JSON]
tabletop-dm population --size N --seed SEED --output FILE.parquet
tabletop-dm doctor
```

Examples:

```powershell
uv run tabletop-dm persona --seed 4815162342 --fixed '{"risk_tolerance":"LOW"}'
uv run tabletop-dm scenario --cohort-size 24 --seeds 101 202 303
uv run tabletop-dm population --size 10000 --seed 17 --output artifacts/people.parquet
```

## Health and verification

- `GET /healthz` proves the HTTP process is alive.
- `GET /readyz` checks migration state, PostgreSQL, Redis, and Qdrant when configured.
- `uv run python scripts/test.py fast` runs the function/contract and frontend fast gate.
- `uv run python scripts/test.py all` additionally runs integration and browser lanes against
  services that you started explicitly.

See [Testing](docs/TESTING.md) for the complete matrix.

## Documentation

- [Administrator, Dungeon Master, and Player setup guide](docs/ROLE_SETUP_GUIDE.md)
- [Simulation-kernel contract](docs/SIMULATION_KERNEL.md)
- [Battlefield control modes and renderer hooks](docs/BATTLEFIELD_CONTROL_AND_RENDERER_HOOKS.md)
- [Spatial epistemics and perceived-scene contract](docs/SPATIAL_EPISTEMICS.md)
- [Architecture and invariants](docs/ARCHITECTURE.md)
- [Network and deployment diagram](docs/NETWORK_AND_DEPLOYMENT.md)
- [API and user workflows](docs/API_AND_WORKFLOWS.md)
- [Operations, storage, migrations, and security](docs/OPERATIONS.md)
- [Testing](docs/TESTING.md)
- [Step-by-step GUI campaign playtest](docs/GUI_PLAYTEST_GUIDE.md)
- [Terminal and API campaign playtest](docs/PLAYTEST_GUIDE.md)
- [Repository guidance for coding agents](AGENTS.md)
- [Changelog](CHANGELOG.md)
- [Autonomous campaign implementation checklist](docs/AUTONOMOUS_CAMPAIGN_CHECKLIST.md)

## Conceptual influence, not a dependency

Some design ideas in TableTop DM were inspired by the publicly documented evaluation methods in
[MatrAIx](https://github.com/MatrAIx-ai/MatrAIx-Persona-8B), particularly constrained persona
definitions, seeded cohort sampling, reproducible trials, task-specific verification, normalized
outputs, and population-level comparison. This acknowledgment concerns ideas and methodology—not
software integration.

TableTop DM does **not** contain or require MatrAIx source code, packages, runtime services, models,
datasets, schemas, Harbor stack, frontend, deployment artifacts, or Git submodules. It has no
MatrAIx compatibility or update relationship. The implementations in this repository were built
independently around TableTop DM's own deterministic persistent-world kernel, authorization model,
event ledger, spatial perception, cognition, tabletop domain, and scenario lab. You do not need to
download, install, or run MatrAIx to build or use TableTop DM.

Synthetic people and simulated player cohorts are tools for exploration, stress testing, and
hypothesis generation. They are not substitutes for evidence from real people.

## NPC population routines

Materialized population members can now be bound to existing world bodies and assigned recurring
gardening, rest, meals, home/work commutes, daily sleep and social commitments. The world clock
advances them while the
party is elsewhere, including rain interruptions, fatigue and food shortages. Opening a browser
does not start or stop work. A returning character sees physically perceptible activity and work.

This is opt-in setup through the typed API. Apply migration 011 with the migration owner, configure
the existing world clock/executor, then bind members and enable their routines. See
[population routines](docs/API_AND_WORKFLOWS.md#population-binding-and-npc-routines) for the workflow.
Home/work travel stays within one zone and elevation. Appointments can repeat, wait for participants,
or be missed; they do not invent dialogue or relationships. See
[travel, sleep and obligations](docs/API_AND_WORKFLOWS.md#travel-sleep-and-social-obligations).
General occupations, cross-zone routing, detailed activity planning and autonomous story direction
remain checklist work.

## License

See [LICENSE](LICENSE).
