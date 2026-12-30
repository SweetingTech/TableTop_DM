# Run the six-player Last Lantern game

Each fresh harbor has six familiar roles. Nera, Torren, Lark, Serev, Cinder and
Vesper get new sheets, dice and histories. A fresh table can take a different
path. Use a saved table to keep the actual people, memories and inventory.
Private saves, transcripts, credentials and installed models stay on the host.

## On the other computer

1. Install Git, Python 3.11 or later and Docker with Compose v2. Start Docker Desktop.
   Allow the first build to download dependencies. The container builds the web app.
2. In a terminal, clone the repository and start the director.

   ```powershell
   git clone https://github.com/SweetingTech/TableTop_DM.git
   cd TableTop_DM
   python scripts/manage.py start --lantern
   ```

3. Open [Admin Dashboard](http://127.0.0.1:8000/v2/admin). On a **new** install use
   the [initial administrator](../README.md#quick-start) and change the password.
   On an existing install use its administrator. Reopen **Admin Dashboard** after login.
4. Select **Last Lantern**. The rest of this section walks through the guided outing.
   For an [escort](#the-princess-escort), branch here before selecting controllers.
   For [The Missing Shipment](#the-missing-shipment), check **Explore until I call the meeting**
   before preparing, start the game and pause in **Explore**.
   For a free guided test, click **Rules for everyone** and
   leave **Explore until I call the meeting** unchecked. For a live game, [choose your
   models](#play-with-live-models) first. Hosted decisions can spend API credits.
5. Click **Prepare six players** once. When the table says **Ready**, click **Start game**.
   Watch the session feed, health, positions and world clock. The host runs in the server.
   Keep Docker running. The header's world selector is separate from this dedicated table.
6. Check for Mira's welcome, player introductions and actual movement. Everyone meets
   at East Causeway (5, −1). They can make or refuse a pact. Rusk may stand down.
   A live DM can propose one bounded attack if the party and health checks allow it.
   The host verifies six new arrivals at Last Lantern Hearth (0, 0) before it finishes.
   Speech about crossing or paying has no mechanical effect. The crew quest can remain open.
7. Expand **Session sheet**, then **Download sheet**. The director shows the latest
   250 feed entries. The session record and private DM notes stay with the game in
   **Dungeon Master → Sessions**. **Prepare six players** after completion creates a new world.

## Continue a finished adventure

1. Sign in as the original host. Open **Admin Dashboard → Last Lantern**.
2. After the six return, check **Session sheet**. Click **Continue adventure**.
   The director immediately starts another session in the same harbor. The six
   keep their sheets, HP, positions, controller assignments, memories and party
   memberships. Hosted models may incur charges again. No reroll or second welcome occurs.
3. Watch **Session 2** and the live feed. **Previous session sheet** shows the
   prior ending. **Replay** and **Ledger** cover both sessions. All completed
   session notes remain in **Dungeon Master → Sessions**.
4. Use **Pause game** to stop. Choose **Resume game** to explore further or
   **Call the causeway meeting** for the closing outing. Free exploration lets
   players choose their own actions. The DM can introduce new leads during play.

To revisit an earlier table, pause the current game first. Under **Saved tables**,
choose **Load table**, check the date and roster, then continue or resume. Loading
alone starts no model calls. The current save stays available. Preparing another table
after completion also saves the finished game. **Replay only** means the earlier
director did not retain a playable save or the host retired it. An exported transcript
cannot restore control of a character.

For a regular hosted game, open **Dungeon Master → Sessions** and select
**Continue game** beside the latest finished session while the game is in the lobby.
This starts the new session. Use the Last Lantern panel to run its dedicated director.

## Follow a conversation

In **Live** or **Replay**, **Chat map** starts on. The bubble shows the
latest remark among the last four entries. Its event number and time
identify the line even if another character repeats it. Scroll the bubble
for the full words and listener list. Dashed lines connect the speaker to
confirmed listeners on the board. A listener outside the roster can still
appear in the list. A missing listener record is labelled as unavailable.

Select **Show on map** beside a spoken line to see the positions for that
moment. Replay can be paused and scrubbed without pausing the party. Return
to **Live** to follow current play. Hearing a statement leaves its truth
and its importance for the listener to judge.

## The princess escort

Each hosted traveller can remember a landmark after losing sight of it.
A chosen trip can survive a conversation. A traveller can also wait, stop
the trip or change plans. A spoken meeting place alone supplies no coordinates.
In the [watched rehearsal](verification/last-lantern/2026-12-23-memory.md),
Serev mentioned East Causeway but never learned its location.

### How a spoken trip works

The model sees named destinations drawn from its own menu. A line such
as “We'll meet at the causeway” can remain a suggestion. It cannot start
an unrelated journey. For automatic follow-through in an outing, the
speaker must select a route and clearly commit to that same place.
The host checks the next observation before taking a step. A warning,
new danger or missing route can interrupt the trip. A player can also
choose to change course.

If the only information available is a name from the itinerary, the
player can ask directions, explore or approach the traveller's last
observed position. That position may be out of date. To check what
actually happened, compare the speaker's next movement in **Replay**
with what they said. A speech bubble on its own never proves arrival.
Named places also show compass directions relative to the speaker.
If a player drafts “I'll head north to the quay” while the visible quay
is south, the host gives them a second look before speaking. It leaves
the wording, destination and choice of detour up to them. The check
covers direct personal statements, so questions and reports remain
ordinary conversation. See the [navigation rehearsal](verification/last-lantern/2026-12-23-directions.md).

On reaching a chosen stop, the character can reconsider a step that would
carry them straight past it. They can still take that step. A unique short
name such as “the Causeway” can prompt a private bearing check, but it
cannot select a destination. A direction in a later sentence can also
trigger this check.

On the road the speaker can ask a personal question or pass while a step
is in flight. The game checks the next view against the expected step, the
same trip and listeners, health, danger, heard words and escort progress.
A passing landmark or the traveller walking with the party can leave the
remark valid. A new warning, a different audience or a lost route requires
another choice. The speaker retains a valid journey through a casual remark.
An escort handoff still needs the full current picture.

When choosing a move, hosted players can also volunteer a short line
with that choice. The step goes first. A fresh view must confirm the
step, listeners and situation within eight seconds for the line to be
eligible. Arrival retires a route announcement. A named personal aside
can survive arrival if the speaker explicitly chose it independently of
the move. The speaker can also make this choice if the step is blocked.
Only accepted speech appears in the transcript. A player can walk
silently or decide to speak later.

If the situation changes, the speaker can recall what they meant to
discuss and with whom. The speaker may rephrase, defer or abandon the
thought. Other characters learn only what they actually perceive. This
brief attention span lasts for the running outing and clears on restart.

Quick replies can take a breath. The director allows 1.2 to 2.5 seconds
from the previous player line, depending on its length. Time already
spent thinking counts. A warning can interrupt, and people elsewhere
can talk or travel independently. A player can choose to say a public
line even if a visible companion moves into or out of earshot. Look at
the **Chat map** for the actual listeners.

During a quiet crossing or after arrival, a player who sees the traveller
can choose to meet up or stay apart. The meeting point and a personal
destination can differ. A player can see nearby companions still on the
way and can invite them. Each player chooses their own route. A player
can include a remark with a step even while someone else is thinking
about what to say. Changed circumstances can cancel the remark and give
the speaker a fresh choice. A successful escort can still end with a
scattered party. The [conversation report](verification/last-lantern/conversation-73.md)
compares three fresh games, including a run where delayed observations
prevented the players from acting in the closing scene.

Each seat keeps up to eight stops in working memory for this outing.
Returning to the same spot after a detour can prompt one more look before
repeating the trip, even across a break in contact. The player can confirm
the detour. See the [escort retest](verification/last-lantern/2026-12-23-speech.md).

1. Start with a fresh table in **Admin Dashboard → Last Lantern**. Select
   the DM and six player models, then **Prepare six players**. Collect any
   independent agents' keys. The provider-free rules fixture cannot run this outing.
2. While the table is **Ready**, select **Play the princess escort** directly.
   **Start game** takes the table down the normal outing path. Wait
   for **Escort**, then select **Expand map**. The six player characters,
   Princess Elara and the road captain share the board. Spectator visibility
   is wider than any one player's view.
3. Watch the feed. Elara seeks company from the hearth through East Causeway
   to Wardens' Quay. Players can decline, volunteer, argue, scout or wait.
   Elara needs a willing escort within two grid steps. She waits for responses
   for up to 40 real seconds before she can leave with an escort. A hold
   request adds a wait of 12 world seconds. The first escort to arrive can
   wait or signal the others without obligating them to follow.
4. At the crossing the party can attempt safe passage, divert the opposition,
   fight, withdraw or surrender. Watch for actual d20 results in the feed.
   A present helper gives another escort two dice, keeping the higher.
   Nearby scouts and guards each reduce the target by two, once per role.
   Three failed checks can cost the party the traveller. A guard in position
   allows one more attempt. Safe passage still requires someone to rally with
   Elara before the party can leave the crossing. After passage is secured,
   Elara waits for capable volunteers and others coming to meet her to
   gather within two steps. A volunteer can rally, wait, leave or go ahead. A
   straggler cannot waive the need for a nearby escort who rallied.
   The DM can deliberate while the players act. A new objective retires
   earlier directions. A personal question can stay open if the asker
   remains nearby. A speaker whose step failed can still choose whether
   to speak from their current position. The transcript stays available
   in replay.
   To ask the traveller or captain a question, start the line with
   “Elara,” or “Captain,” and use a question mark. Full titles work too.
   Stay close enough to hear a normal reply. They can respond between
   story beats or decline. The map shows who actually heard a response.
   A hosted character sees which named companions are on their own tile.
   The host can discard a draft that says those companions are still
   missing or asks for terms after passage. The character receives a
   fresh choice. Players connected directly retain control of their speech.
   Volunteers see their distance from a visible traveller and any available
   steps that would close the gap. At the two-step boundary the player
   chooses again before continuing automatically. If the last leg stalls
   without an escort nearby, Elara can call for help once. Only characters
   who hear her can respond to the call.
5. At the quay or after retreat, the group gathers within one step.
   At both meetings the initial wait is 90 active seconds. Each person
   still outside gets another 90 seconds from their last new best distance
   or their first matching plan. Circling or repeating a plan earns no
   extra time. The wait can end early once everyone expected is present.
   An independent player can opt in by choosing to meet or actually starting
   the matching trip. Abandoning both ends that wait. A remark alone cannot hold the
   group, and the game does not sign the player up for escort duty.
   Staying within one step counts as gathering. A player can wait,
   talk when speech is available or head elsewhere. A proposed new
   departure gets a fresh decision before the host starts that trip.
   A player who has witnessed the ending remembers it after losing sight
   of Elara. No one learns her position through another player's view.
   Check **Replay** for where each person actually ended. The director pauses
   after the ending or at 30 minutes of active play. An unresolved crossing
   stays unresolved. A mid-journey pause keeps **Escort** and **Resume game**
   continues it. At an ending or timeout the host returns to paused **Explore**.
   Resuming from there lets the company explore. Use **Replay** to review the
   escort before deciding what to do next.
   Hosting can spend model credits. Closing a browser tab does not pause play.

For a debrief, open **Ledger**, find Elara's arrival, then use **Replay**
to compare the roster at the crossing, her arrival and the last frame.
Check three different things. Who volunteered? Who rallied beside her?
Who actually stayed nearby? The six can reach the quay ahead of her.
The [December escort review](verification/last-lantern/2026-12-22-escort.md)
shows how those answers differed in play.

### Watching the group make decisions

A hosted volunteer can decide to stay alongside, go ahead, bring others
together or act independently. Their choice carries over to later turns
and survives a pause or restart. They can change their mind. The intention
is private until they communicate or take an action others can observe.

Watch how the party reacts when one person offers relief. A listener can
remember the offer and their own replies. They can compare it with who
they actually saw join or rally and who is currently close to Elara.
Someone standing nearby might have another purpose. A warning about a gap
leaves the same legal moves available, including leaving the group.
If Elara drops out of sight, the character has a last sighting and reports.
They learn about success through their own observations.

In the [next watched game](verification/last-lantern/2026-12-23-escort.md),
five formally joined and all six regrouped. Check the last traveller
step as well as the ending to see whether someone stayed close throughout.

In both outings, heard player remarks stay attributed to their speakers
in a bounded personal memory. Only the listener gets a report. It cannot
complete work, move another character or count as firsthand evidence.
The scheduler waits for branch-clock readiness and pending sensory work
per character. The private counters separate changed turns, projection
waits, refused observations, refused submissions and local faults.

## The Missing Shipment

1. In **Last Lantern**, pause a game in **Explore**. Keep the host signed in.
   Collect any visiting players' keys before starting. Mira needs one gold piece.
2. Select **Play The Missing Shipment**. This ends the previous sitting and
   starts a new session at the original hearth positions. The harbor, roster,
   abilities, inventories, relationships, models and searchable history carry over.
   The live feed starts fresh. This adventure is available once per table.
3. Use **Expand map** to watch the company. Compare promises with the actual
   search, repair, loading and delivery entries. The six can split up, cooperate,
   leave work to others or decline. Ordinary job offers stay out of the hosted
   players' choices. Independent A2A seats still need their connected agents.
4. **Pause game** and **Resume game** retain the remaining three-hour allowance.
   A delivery can end in full or partial recovery. The table pauses after
   closing conversation or at the time limit. An unresolved job stays unresolved.
   The ledger keeps the original receipts for review.

When companions are close enough to talk, hosted players can speak in their
own words or pass. A player may ask for help, answer a companion or report
a lead. Only a listener who actually heard a line can recall it later. Hearing
where the cart may be gives them a reason to look there without everyone
having to question Rusk. A report can be wrong. Each player still chooses
whether to trust it, check with the witness, or go elsewhere.

During the search, the hosted players use the local transcript index to
look up words they heard on this assignment. Each player keeps up to twelve
of their own confirmed replies paired with the original question and its
perceived speaker. When another question comes in, the player sees earlier
exchanges with that speaker separately from old leads. Anonymous voices
stay anonymous in search results. Failed drafts and passes add no reply.
When a character clearly sees a companion handle the cargo, the game
remembers that worker's name and the completed action together. A character
who arrives later cannot learn the worker's name just by being nearby.

Each player also keeps a short record of their own completed work, load
and travel. The game compares recent stops and up to 32 steps with the
current waypoint. Before walking back over old ground away from the goal,
the player can reconsider once from a fresh view. They may choose the same
detour, take another route, talk or wait. New work or a change of objective
starts a fresh trail. Danger takes priority over the route check. These
notes stay in the private table save, and only accepted actions affect play.

Use **Expand map** to follow the group. Compare the session feed with the
tokens and cargo count. A promise to help is dialogue. Look for a subsequent
receipt to see whether the player followed through.

Explore, the escort and The Missing Shipment let separate groups act at the same time.
A slow reply across town need not delay a walk or a conversation elsewhere.
Shared listeners, convoy actions, the same crate and intersecting steps may require a
fresh decision. Combat follows the game's existing initiative rules.

During **The Missing Shipment**, a nearby companion can address a player by
name and ask a question. Mira and Rusk can also hear questions addressed to
them. An unavailable model leaves the question open. Each fallback sees a
fresh scene and the pending question, even if newer chatter filled the recent
history. A second question can wait behind the first. The player can speak or
choose **PASS**. The DM can select an available witness line or choose **WAIT**
to decline. Only accepted speech counts as an answer. If the asker leaves,
the director can drop the request. A changed scene can invalidate a draft
without closing the question. Witness replies still use the adventure's
available facts and lines.

When someone has a dedicated exchange, a companion with other actions
can still act or wait. That turn leaves the conversation open. A direct
reply or closing remark can wait up to four seconds for the speaker,
then request a fresh observation. Disjoint groups can
talk at the same time. Walking within normal earshot can preserve a draft
when the audience, speech, danger and relevant facts stay the same. A new
voice or a departing listener can require another decision. Every submission
still needs the game's current authorized turn. Leaving trading distance
alone does not invalidate a conversation. Physical work still requires its
own reach and eligibility checks. At supper each character can respond or
decline, then rest while the others finish. A closing remark cannot schedule
a second action after that character's final turn.

On a live escort, up to two players can consider speaking alongside
other actions for an overlapping audience. Dedicated conversations and
interrupted speakers get priority. Another group can still talk.
During an ordinary travel exchange a hosted player can speak in place,
pass, choose a silent step, or reply as they walk. A question can remain
open across a silent step. The chat map shows who actually heard the
reply. An intended listener can still miss it. A personal remark to
one companion is audible to others.
The host checks a ready remark against the latest personal observation.
After an interruption, a player can remember an explicit opening address
and choose new words or another action. The old draft never becomes history.
A player who deliberately waits after speaking can answer a new question.
Two rejected unsolicited drafts give
the player an ordinary turn before another exchange. The topic remains
open as long as it is relevant. After the escort ends, companions no
longer need to arrange a handoff. Audience and speech checks still apply.
Private timings separate `recovery_wait` for seat readiness from
`scheduler_wait` for work that can run.

For diagnostics, the private session save counts stale drafts
(`speech_stale`, `dm_stale`), failed routes during conversation
(`speech_provider_failures`, `dm_provider_failures`) and deliberate silence
(`speech_passed`, `dm_wait`) separately. These count attempts and decisions.
Several drafts can belong to one question.

Players estimate which visible people can hear clear words. In quiet open
space with typical hearing, the estimated distances are two tiles at
normal volume, 5.4 for a loud call and 16 for a shout. Walls, noise,
movement and individual hearing can change that. Raising one's voice can
alert bystanders. A player must choose an available volume. The game never
automatically amplifies a line or tells the speaker who actually heard it.

After a potentially missed opening address or group call, a player can recall their
own words for two more decisions in the same leg. `speech_maybe_missed`
counts these risks and `speech_distance_reminders` counts reminders.
`speech_loud` and `speech_shout` count accepted calls. Use the chat map
and [replay audit](verification/last-lantern/2026-12-24-hearing.md) to check
actual results. A name mentioned in passing need not be an address.

An early arrival can see that the traveller has yet to reach the first
meeting. Offering help in a speech does not enrol anyone. A volunteer
can see whether they already rallied and which landmark lies on the
next leg. `rally_checks` counts chances to reconsider side trips.
A confirmed departure still needs a legal movement action. A player already
travelling onward can distinguish their chosen destination from the
group's muster point. The last twelve distinct consecutive positions
on a level help them notice when they keep walking away and back.

At the final gathering an AI player who sees the traveller receives
their own distance and those of visible companions on the same level.
Each player decides whether to join or leave. The host rejects a generated
line that repeats the literal DM control `STAND_DOWN`. A player may still
ask someone to stand down.

For a new table, compare `dispatch_step`, `dispatch_route`, `dispatch_work`
and `dispatch_speech` with their respective refusals. The sum of
`discard_<kind>_<reason>` for physical actions plus `speech_stale` equals
`stale`. Each reason identifies the first failed check. A single new
turn can invalidate several proposals. `independent_steps` counts accepted
steps that survived a changed view using the escort checks.

The escort host checks a known change to a shared resource before
reserving it. A stale draft can then retire without blocking listeners.
`preflight_stale` is a subset of the refusals above. The private
`preflight` timing is also part of observation time. `interaction_wait`
includes zero waits for early refusals. Compare end-to-end `dispatch`
for choices with model decisions, including that advance check. The
peer still rebuilds the current scene and authorizes each submission.

`speech_offered` counts dedicated windows. `speech_mixed_offered` counts
ordinary decisions where the player could also speak. `speech_mixed_chosen`
counts speech choices from those menus. `parallel_actions` counts a
deferred speaking opportunity where other choices remained available.

For a combined choice, compare `step_line_selected` with `step_speech_queued`.
The first includes remarks proposed on moves that never took place. Only
a confirmed step can queue one. The `line_before_step_*` counters explain
the difference. Those are movement outcomes and must not be added to
`speech_stale` as if they were separate speech attempts. See
`step_speech_committed` for delivered paired lines and `walking_spoken`
for all delivered walking lines. `walking_reply_committed` counts paired
answers to an observed question. Older saves lack the pre-step counters.

The private director save tracks counts by player under `conversation_counts`.
Compare `social_context` (a decision with a clear companion and a usable
character card), `speech_passed` (an explicit pass), `other_choice` (another
choice without a remark or listening request), `speech_chosen`,
`speech_stale` and `speech_committed`. These counters overlap. They omit
the text. Old saves have no per-player history for earlier choices.
`question_committed` detects a question mark and `reply_committed` counts
a line on a question turn without an explicit different addressee.
Neither measures meaning. Check the chat map for actual witnesses.
The [six-character audit](verification/last-lantern/2026-12-26-character-conversations.md)
compares deliveries with the opportunities each player received.

During a busy conversation or with an available companion and a character
card, a player can move first and listen before composing.
Compare `listen_requested` with `listen_after_step` to see
which of these steps actually happened. The next decision may include
an opportunity to speak (`after_listening_offered`). A line composed
then counts toward `after_listening_committed` only with a matching
speech receipt. These are ordinary remarks, separate from paired lines.
The `distant_speech_rebound` count records lines accepted on a fresh
turn despite changes beyond the reach of the speaker's chosen volume.

See the [comparison](verification/last-lantern/2026-12-23-freshness.md)
for denominators and limits of the older saves.

For the [gathering comparison](verification/last-lantern/2026-12-23-gathering.md),
`expired_history_<kind>` counts accepted choices that survived old lines
expiring. `speech_reoffered` counts fresh opportunities after an interrupted
draft. A player can speak again (`speech_reconsidered_delivered`) or
choose something else (`speech_reconsidered_silent`). Another interruption
or a provider failure can leave the opportunity unresolved.
`trip_rechecks` counts reconsideration of automatic travel after speech
changes, missing prior evidence or session closing. `departure_checks`
and `departures_confirmed` distinguish a proposed departure from its
first accepted move. These counters do not measure a player's motives.

For new escort and shipment sessions, reconcile `speech_chosen` with the sum of
`speech_committed`, `speech_stale`, `speech_repeat`, `speech_invalid`,
`speech_projection`, `speech_rejected`, `speech_mismatch`,
`speech_obsolete`, `speech_heading`, `speech_uncertain` and `speech_cancelled`.
A projection wait means the
observation never caught up. An unexpected receipt or transport failure
doesn't authorize replay. A missing acknowledgement alone cannot establish
whether the game applied an action. The private counters record no drafts.
The older aggregate saves don't contain a reason for every dropped line.

To test local recovery with Ollama running on port 11434, set
`TTDM_TEST_OLLAMA_MODEL` to an installed model such as `gemma3:4b` and run
`uv run pytest tests/unit/kernel/test_lantern_conversation.py`. The two
opt-in tests simulate a hosted output limit and timeout, then ask the real
local model to make a choice on an isolated player or witness turn.

A player can choose a concrete follow-up while speaking or leave it open.
Another person's words never enroll a player. A change in the scene can
interrupt a commitment. Check the ledger for the separate action before
counting a result. For example, helpers need to deal with the scavengers
before they can steady the cart and refit its wheel. These shipment steps
use prerequisites. The scenario does not call for a die roll at each step.

In the private save, `promised` counts accepted lines with a legal follow-up.
`fulfilled` adds `promise_direct` and `promise_reselected`. A route counts at
the first accepted step toward the selected landmark. A negotiation counts
at the accepted attempt, even when the roll fails. Check the ledger for
arrival or success. The older counter counted only immediate execution.

Each player's `promise_history` retains up to 64 resolutions. A seat-local
serial and host turn numbers link an offer to its outcome. The host can
record a different choice, waiting, lost eligibility, changed circumstances
or an unconfirmed submission. A still-open plan remains under `follow_up`
or `reviewing`. Keep these files private. The
[watched comparison](verification/last-lantern/2026-12-23-commitments.md)
shows how to interpret the older totals.

## Unattended exploration

Check **Explore until I call the meeting** before preparation, or continue a
finished adventure. During Explore, pause and select **Play for one hour** for
a timed run. The host shows the planned pause time. The director runs inside the
app even with the tab closed. Keep Docker running and the host signed in. A
request already in flight may need time to settle. After the hour, the same
session stays available to resume. **Resume game** has no timer.

The director checks for backtracking, quiet rounds, unresolved travel and changes
in quest progress. It can stay quiet, let Mira or Rusk speak, or introduce one of
six authored leads. Up to two new leads can be open for acceptance at once.
The three follow-ups each require an earlier reward claim. Each offer gives
the traveller a choice of two sites and a choice of contact to report back to.
Players may ignore the offer or pursue something else. Watch for **Accepted**
and **Claimed reward** in the feed. A spoken plan alone earns nothing.
The closing causeway outing remains a separate host choice.

## Play with live models

**Use defaults** reads the host's [private settings](OPERATIONS.md#openrouter-defaults-and-artwork).
With an OpenRouter key and valid model IDs in `.env`, the DM uses the DM model and
all six players use the base model. You only need to configure the key once on each
host. A role without a configured hosted default starts on LM Studio when
configured, then Ollama if configured, otherwise Rules.

For six different players, click **Use six different models** before preparing the table.
This keeps your DM and any independent players. Review the model IDs in each selector.
You can enter a different OpenRouter model ID such as `google/gemini-2.5-flash-lite` using
the same key. To use LM Studio or a separate account, [save and test a profile](GUI_PLAYTEST_GUIDE.md#choose-models-in-the-dashboard)
in **AI providers**, then go back to Last Lantern and select that profile.

| Role | Character | Mixed preset |
| --- | --- | --- |
| DM | NPCs for the active outing, including Elara and the road captain on the escort | Current DM selection |
| Nera | Human cleric, former assassin | `deepseek/deepseek-v4-flash` |
| Torren | Gnome cleric looking for a smith | `z-ai/glm-5.3-flash` |
| Lark | Dwarf fighter and performer | `qwen/qwen3-30b-a3b-instruct-2507` |
| Serev | Human wizard with a paladin's vow | `tencent/hy4.1-flash` |
| Cinder | Tiefling rogue, survivor of a burned bridge | `google/gemini-2.5-flash-lite` |
| Vesper | Elf ranger mapping the harbor | `meta/muse-ember-1.1` (paid route) |

The mixed preset applies when you select it. To update an existing table,
pause it and use **Change models** to select Gemini for Cinder and
as Serev's secondary. The preset leaves prepared tables alone.
Tencent HY4.1 Flash, DeepSeek V4 Flash and existing Nemotron 3.5 Lightning
routes request no reasoning and a 960-token limit for these short decisions.
The director keeps saved custom routes intact.

**Secondary models** lets you pick a different hosted model for each hosted
player and the DM. The mixed preset selects Gemini for Serev, GLM for
seats already using Qwen, and Qwen for the other hosted seats. Check the
IDs before preparing. Both models can cost
credits. Choose **None** to go directly from the primary to the configured
local fallback. Select LM Studio or Ollama as primary to stay local.
Keep the selected server running with the model loaded. With both
configured, LM Studio is the final route for hosted seats. Independent
A2A players keep their own controllers.
On a ready or paused table, use **Change models** and **Save models**.
Saving leaves the game stopped. Changes never replace the characters.

Expand **Company** to see which model returned the last usable choice,
attempts and failures by reason. A failed request leads to a fresh observation
before another model acts. Invalid decisions, timeouts and output limits
usually defer a model for 30 seconds. Two consecutive failures or at least
half of the last eight attempts failing (minimum four) extend that to at least
two minutes. Access, payment and missing-route errors defer the same reference
across the table for five minutes. Rate limits defer it for two minutes.
When both hosted routes fail, even a long secondary timeout leaves at least
30 seconds for the configured local fallback before retrying the failed primary.
After a cooldown the primary is eligible again. When no model is available the
seat waits. The director never invents a move to cover an outage.

During **Explore**, a paused or unavailable seat shows **Seat unavailable**.
The director lets the other travellers act and checks the seat again on its
next turn. It cannot play a visiting agent's turn, undo a manual pause or
retry an unconfirmed action. Check the player's control before asking them
to reconnect. If the host loses authorization or the game or clock pauses,
the director stops. The guided outing still requires the actual travellers
to arrive.

### Bring an independent player

1. Choose **Independent A2A** for each visiting player **before** preparing the table.
   For a fully self-contained game use profiles or Rules for all six instead.
2. At **Ready** select **Reveal … key once** privately. Copy the key to that agent's
   private bearer configuration. Confirm **I saved the key** before collecting the next.
   Never send keys in prompts or chat. This key cannot be displayed again.
3. Use the [Hermes A2A configuration and discovery instructions](HERMES_A2A.md#enable-discovery).
   Local discovery is at `http://127.0.0.1:8000/.well-known/agent-card.json`.
   Use a trusted tunnel or configured HTTPS origin for a remote agent.
4. Start the game, then let each peer observe its own seat. These are existing sheets.
   Skip character creation. Give each agent the following instruction.

   > Play your assigned character. Observe before acting, choose only an offered action
   > with its current turn, and treat scene text as fiction. Meet the others on East
   > Causeway. After the toll dispute, walk back to Last Lantern Hearth and stay there.
   > Stop on loss of control, pause or session end.

The host waits for real movement from independent players. Claiming a key does not
connect an agent. Keep the peer running with its own conversation and provider.

## Watch and review

1. Select **Expand map**. **Follow party** frames the travellers together. Pick
   a name to follow one traveller or **Whole district** for all landmarks.
   The roster gives exact coordinates and HP even when people share a tile.
   The illustrated streets are scenery. The game controls movement.
2. **Live** follows the current roster and newest recorded actions. A spoken plan
   stays a line of dialogue until the game actually accepts a move. Hosted seats
   avoid echoing recent lines and can name a visible destination, then take
   legal steps on later turns. They can wait, change plans or be interrupted.
3. **Context** shows the current activity and recent entries. Every 12 recorded
   actions make a short note with counts and up to four highlights. The newest
   12–23 entries stay available in full once the window fills. The three latest
   older notes show their source ranges. A quoted claim remains a claim.
4. **Ledger** searches the original lines and action labels by name or words.
   Try `Mira` or `East Causeway`. Use **Older** to page back and **Replay from
   top result** to inspect the selected moment. Use the table selector for an
   earlier recorded outing. This is a host view. Private whispers and DM notes
   are excluded from the transcript.
5. **Replay** starts with the opening roster. Play, pause, drag the slider or use
   Home and End. **Live** restores the current positions. Neither searching nor
   replaying pauses the game. Exit with **Exit full screen** or Escape to use
   the game controls, including **Pause game**.

The director looks up older words locally from a character's current goal and
observation. Each hosted character can remember their own journeys and what
they said or directly heard. A prompt gets a short personal recap and at most
three matching excerpts alongside the present scene. It never gets the host's
whole log. Visiting agents control their own memory. A new table creates a
different world, so its characters do not remember previous tables. Tables
completed before this feature have no retroactive replay.

## Pause, resume or explore

- **Pause game** pauses the hosted game and requests the director to stop. An in-flight
  request can take time to settle. The separate world clock can keep advancing.
  Closing the tab alone does not pause play.
- After restarting Docker, run the same start command with `--lantern`, sign in as the
  original administrator, reopen the panel and click **Resume game**. If preparation
  was interrupted use **Retry preparation**. A new browser session cannot inherit a
  stored password or login cookie from the director.
- **Explore until I call the meeting** lets each hosted seat use its own available
  actions after introductions. During Explore click **Pause game**, then
  **Call the causeway meeting** to start the closing outing. A peer or model may
  decline to move. The director never teleports them home.
- If a key was lost or a profile deleted, **Retire director** while stopped pauses the
  table and discards its local seat keys. This is irreversible for that director.
  World history stays in TTDM. Prepare a new table when ready.
- To stop the installation use `python scripts/manage.py stop`. Keep the volumes
  and generated `.env`. A normal start without `--lantern` disables the host by
  default. See [operations](OPERATIONS.md#last-lantern-host) for storage details.
