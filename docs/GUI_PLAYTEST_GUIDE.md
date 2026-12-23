# TableTop DM playtest through the GUI

Use the desktop launcher, your browser, and Docker Desktop. You'll make a new Salt Road test
world in the installed game, play two characters in separate browser profiles, and see what the
world does after everyone leaves. The two starter forms use copy-and-paste data. You can complete
the main walkthrough with the software already installed.

For a direct external agent handoff, follow [Connect Hermes](HERMES_A2A.md) after assigning
a character. The option appears when the host enables A2A. In **Player Dashboard**,
select that character under **Saved characters**. Check the **Campaign state** values
for gold, mana, initiative, equipment training and learned spell costs. After a successful
action, wait five seconds or use **Refresh** on the sheet to see the new resources.

## Play the Last Lantern demo

1. Open the [regular dashboard](http://127.0.0.1:8000/v2/admin) as the hosting
   administrator. Choose **Last Lantern**. If it is unavailable, check the host's
   [launch settings](OPERATIONS.md#last-lantern-host). Keep existing saves and volumes.
2. Choose the outing before creating the table. For the guided test, select
   **Rules for everyone** and leave **Explore until I call the meeting** off.
   For the escort, select a model for the DM and models for all six players.
   **Use six different models** sets player choices where available. Review the
   DM, player and **Secondary models** selections. Hosted requests may cost money.
3. Select **Prepare six players** once. If the table stops at **Preparing**
   after a timeout, check the provider and select **Retry preparation**.
   Continue when the table says **Ready**.
4. For the [princess escort](LAST_LANTERN.md#the-princess-escort), click
   **Play the princess escort** directly. For the guided test, click **Start game**.
   A third option, [The Missing Shipment](LAST_LANTERN.md#the-missing-shipment),
   starts from paused **Explore** and needs exploration enabled at setup.
5. Select **Expand map → Follow party**. Use **Live** for current positions and
   **Context** for recent events. Expand **Company** to check who is deciding
   for each character and whether a backup was used.
6. During the escort, look for volunteers, a passage decision and a rally at the
   crossing. Find the last traveller step in **Ledger**. Open **Replay** and
   compare the roster with what people said. A spoken promise can go unfulfilled.
7. Select **Pause game** to interrupt play. Closing the tab leaves the host running.
   Use **Resume game** for an interrupted outing. The escort pauses at its ending
   or at its time limit. Review that table in **Replay**. The **Session sheet**
   control belongs to a completed session.

### Earlier standalone demo

These steps apply only to a separately provisioned demo on port 8001.

1. Open the demo launcher or visit [The Last Lantern](http://localhost:8001/v2) if your demo
   project is already running. Use its demo player sign-in. This project has its own saved
   world, separate from the regular installation.
2. Open **Player dashboard**, then enter the **Last Lantern** game as **Nera**. Use **Game
   Console** to see the scene, speak, and move. Follow the missing sluice crew quest or explore
   the pub while the world clock runs.
3. Open **Dungeon Master → Campaign console → AI DM** to check the Warden's instruction and
   verified steps. The local model picks a route and the game verifies the quest's state. Use
   the player console to play Nera.
4. In the same campaign console, open **Library**. Choose **DM Books** for rules and stat blocks
   or **Lore** for settings and campaign history. Enter a title, choose a searchable PDF, and
   click **Upload PDF**. When the document says **READY**, search and open the page citation.
   The indexer chunks the text in the background. Scanned pages need OCR first.

## Review a finished session

1. Sign in as the game manager. Open **Dungeon Master**, select the game and scroll
   to **Sessions**. If an outing is running, leave its host running too. Refresh
   the page after the last arrival. Expect a **Completed** session and **Lobby** game.
2. Select **Download DM sheet** for the completed row. Open the text download to
   see the session times, public recap and private review. Only the host can supply
   play statistics. A manually recorded session includes its saved notes.
3. Compare the arrival records and HP with the feed. Check who chose a route,
   who actually witnessed the encounter, and whether intervention was possible.
   Use **Edit session** to add observations to the private DM notes. Keep the
   downloaded copy private. Players can read the public part in **Session notes**.
4. To play again in a regular game in the lobby, choose **Continue game** on
   its latest finished session. For the dedicated director, use
   [Continue adventure](LAST_LANTERN.md#continue-a-finished-adventure).
   The old sheet stays available.

For a manual ending, use **End session** on the live row while the game is live.
This closes the session immediately. The game-level **Complete** button ends the
whole game. An independently running world clock has its own controls.

## Join from another computer

1. Connect to the installation running the game. The regular game and its built-in
   Last Lantern panel both use port 8000 by default. A separately installed
   legacy demo on 8001 has its own accounts, game list and saves.
2. If the host already allows your SSH login, open PowerShell on the second computer.
   Replace `USER` and `HOST` with the host OS account and the host's LAN name or address.
   If the host publishes another port, substitute that port after the second
   `127.0.0.1`. Keep the first port free on the second computer.

   ```powershell
   ssh -N -o ExitOnForwardFailure=yes -L 127.0.0.1:8000:127.0.0.1:8000 USER@HOST
   ```

   Verify the host key on first use. Leave that window open. A quiet window after sign-in
   is normal. Open [the tunneled game](http://127.0.0.1:8000/v2). Closing SSH stops
   this connection. The original host can open the admin panel to watch.
   The remaining steps add a human player to a regular hosted game. An invitation
   does not transfer control of a director seat.
3. On the host, choose **Admin Dashboard → Add account**. Grant **Player** in the
   game's world under **World roles** and save. Use a separate browser profile for the DM.
4. On the second computer sign in with the new game account. Replace the temporary password.
   Choose **Player Dashboard → Build character**, then **Save character**.
5. In **Dungeon Master**, select the same game. Count existing characters and pending
   invitations. Use **Add one seat** if needed. Select the new account, choose **Player**
   and **Invite**. On the second computer choose **Player Dashboard → My games →
   Check invitations → Accept invitation**.
6. The host selects **Refresh roster**, the joined player and their **Playable character**,
   then **Update member**. Start the game if needed. The player opens **Game Console**
   and chooses their character under **Embodied viewpoint**. Check **You are playing**
   and speak to a nearby character. Confirm only one copy of the line appears.

For a table with one human and two AI players, leave three places available. Follow
[Start with a blank seat](HERMES_A2A.md#start-with-a-blank-seat) once per agent.
Another hosted game in the same world still shares that world's simulation.

## 1. Open the game and make a test world

1. Open **Docker Desktop** and wait for it to finish starting.
2. Double-click **Launch TableTop DM.cmd** if it is already on your desktop. If the game
   is already running, you can go straight to [TableTop DM](http://127.0.0.1:8000/v2).
   On a Windows checkout without the shortcut, open its **scripts** folder in File Explorer,
   right-click [start.ps1](../scripts/start.ps1), and choose **Run with PowerShell**. On
   Windows 11 you may need **Show more options** first. This startup option expects Python
   on your PATH. Once it finishes, open the game link in your browser.
3. Sign in with your existing administrator account. A brand-new installation starts with
   `admin` and `admin123` and asks you to change the password. On an existing installation,
   use the password you set for `admin` or the temporary password you were given.
4. Open **Control Plane**. Under **Worlds**, enter **Salt Road GUI test** as **World name**
   and select **Create world**. Select that world as **Active world**. Under **Runs**, use
   **Run kind** `LIVE`, enter **Seed** `101`, and select **Start run** if this world has no
   live run. Keep the test world selected when installing the adventure or using Timeline.

## 2. Seat two characters

1. Open **Admin Dashboard** and select **Add account**. Create two disposable accounts with
   distinct usernames and temporary passwords. Select each new account and, under
   **World roles**, choose **Salt Road GUI test** and **Player**. Select **Save world roles**
   for each account.
2. Open a separate browser profile for each player. One regular window, one private window,
   and a different browser also work for the three independent sign-ins. Sign in with each
   temporary password and set the requested replacement.
3. In each player's **Player Dashboard**, select **Build character**. Create **Aster**, who
   grew up at the harbor and wants to keep passage open, and **Rowan**, who wants to safeguard
   the village's supplies. Use **Backstory** and **Motives** for those details. Complete the
   other builder fields and select **Save character**.
4. In the administrator's browser, open **Dungeon Master**. In **Host a game**, select the
   test world, enter a **Game name**, and select **Create game**. In the game's roster, select
   an **Eligible user**, set **Membership role** to **Player**, and choose that account's
   exact **Playable character** as a suggestion. Select **Invite**. Repeat for the other account.
5. Have each player open **Player Dashboard → My games → Check invitations** and select
   **Accept invitation**. Return to the DM window and select **Refresh roster**. Select each
   joined user again, choose their **Playable character**, and select **Update member**.
   Both should now say **READY**. Select **Start game**.
6. Under **Sessions**, set the title, local time, public notes and private DM notes.
   Select **Add session**. Check **Player Dashboard → My games → Session notes** in a player
   window. Only the public notes should appear. Use **Edit session** in the DM window to
   change the schedule, notes or status.
7. In each player's browser, open **Game Console**. Check **Embodied viewpoint** offers their
   own playable character. With **You are playing** displayed under **Character control**,
   put a line of dialogue in **Command or dialogue** and select **Send proposal**. Try
   `/move east` in that same game field and look at the map and **Observation feed**. Keep
   both characters close and check whether a visible or audible action appears once in the
   other player's view. Get several similar movement actions in before starting the clock if
   you want to compare the stand-in with your choices later.

[Account and role setup](ROLE_SETUP_GUIDE.md)

## 3. Install the starter adventure

In the administrator's browser, go to **Dungeon Master → Campaign console**. Set
**Campaign world** to **Salt Road GUI test** and open **Setup**. Copy the contents of each
block into its matching form. The test keeps the player bodies near Mira and puts the
Saltworks encounter in its own area.

**Campaign definition (JSON)**. Paste this and select **Install starting world**.

```json
{
  "campaign_id": "6cf0bb33-aa19-4f7f-89c0-2ff4c48ac933",
  "title": "Salt Road GUI test",
  "locations": [
    {
      "zone_id": "ca20be05-6b14-470e-a1c0-6b1e0882db5c",
      "name": "Saltworks",
      "resources": {"salt": 8}
    }
  ],
  "residents": [
    {
      "entity_id": "4e9be586-a40e-4479-a28a-dfa6504a8901",
      "name": "Mira",
      "zone_id": "world",
      "x": 1,
      "y": 1
    },
    {
      "entity_id": "ac2bf353-1b42-4461-8ef6-fd546652cf91",
      "name": "Brigg",
      "zone_id": "ca20be05-6b14-470e-a1c0-6b1e0882db5c",
      "x": 2,
      "y": 2
    }
  ],
  "factions": [
    {
      "faction_id": "guild",
      "name": "Salt Guild",
      "members": ["ac2bf353-1b42-4461-8ef6-fd546652cf91"],
      "goals": ["Take control of Saltworks supplies"]
    },
    {
      "faction_id": "boats",
      "name": "Free Boats",
      "members": ["4e9be586-a40e-4479-a28a-dfa6504a8901"],
      "territory": ["ca20be05-6b14-470e-a1c0-6b1e0882db5c"],
      "goals": ["Protect the village supply route"]
    }
  ]
}
```

**Story definition (JSON)**. Paste this and select **Install story milestones**.

```json
{
  "set_pieces": [
    {
      "scene_id": "first_raid",
      "title": "Raid at the Saltworks",
      "strength": "REQUIRED_EVENT",
      "location_id": "ca20be05-6b14-470e-a1c0-6b1e0882db5c",
      "opens_seconds": 15,
      "deadline_seconds": 160,
      "effect": {"kind": "RAID", "attacker": "guild", "defender": "boats", "item": "salt", "units": 2}
    },
    {
      "scene_id": "crossroads",
      "title": "Brigg's Warning",
      "strength": "OPPORTUNITY",
      "location_id": "ca20be05-6b14-470e-a1c0-6b1e0882db5c",
      "opens_seconds": 20,
      "deadline_seconds": 240,
      "prerequisites": [{"scene_id": "first_raid"}],
      "participants": [{"entity_id": "ac2bf353-1b42-4461-8ef6-fd546652cf91", "role": "INFORMANT"}],
      "effect": {
        "kind": "CLUE",
        "text": "Brigg saw sacks carried away from the Saltworks.",
        "choices": [
          {"choice_id": "bargain", "text": "Offer terms", "ending": "Uneasy truce"},
          {"choice_id": "leave", "text": "Leave by boat", "ending": "Harbor abandoned"}
        ]
      }
    },
    {
      "scene_id": "second_raid",
      "title": "Follow-up Raid",
      "strength": "REQUIRED_EVENT",
      "location_id": "ca20be05-6b14-470e-a1c0-6b1e0882db5c",
      "opens_seconds": 60,
      "deadline_seconds": 360,
      "prerequisites": [{"scene_id": "crossroads", "choice_id": "leave"}],
      "effect": {"kind": "RAID", "attacker": "guild", "defender": "boats", "item": "salt", "units": 2}
    }
  ]
}
```

Open **Story** and check the three names appear under **Story milestones**. At the start,
the raid is **Pending**. Test world setup and story installation once on the starting timeline.

## 4. Save a checkpoint and let the game run

1. Open **AI DM**. Under **AI DM permissions**, check **Enable the AI DM in this world** and
   select **Save permissions**. This makes the world's clock executor available even without
   a language model configured.
2. Open **Clock & activity**. Set **Simulated seconds per tick** to `1`,
   **When the worker is offline** to **Freeze time**, **Run until** to **A simulated time**,
   and **Stop at simulated second** to `1`. Select **Run world**. Use the campaign toolbar's
   **Refresh** until **World time** shows **Day 1, 00:00:01** and the clock shows **Paused**.
3. In **Timeline**, expand **Capture a checkpoint** and select **Hold world for capture**.
   Use **Check checkpoint hold** if it is still waiting. Enter **Before the Saltworks raid**
   as **Checkpoint label** and select **Capture and release**. Record the active branch
   shown below the campaign toolbar.
4. In both player windows, find **Character control**. Record whether the stand-in describes
   its card and backstory or shows comparable movement history. Set **Autonomous action limit**
   to `3` and select **Let character act**. Look for **Character is acting**. To test a
   timed disconnect instead, keep that player in human control and choose
   **Let character act after 15 seconds** under **On disconnect**.
5. Back in the administrator's **Clock & activity**, set **Stop at simulated second** to
   `45` and select **Run world**. Close the three browser windows or profiles while the
   clock is running. Leave Docker Desktop and the game services running.
6. Reopen the administrator's browser after about a minute. Refresh **Clock & activity** and
   check for **Day 1, 00:00:45** and **Paused**. In **Story**, check **Raid at the Saltworks**
   reached **Completed**. **Brigg's Warning** can reach **Offered** and **Follow-up Raid**
   stays **Pending** at this boundary. If you use a world with an existing NPC routine,
   **World activity** lists its kind and status.

In a world where the character can perceive the informant nearby, **Let character act** also
allows the character to take an offered route or move away. This JSON walkthrough starts the
characters outside Brigg's authored zone. Use the [Salt Wharf fixture with character placements](PLAYTEST_GUIDE.md#4-install-the-starter-world-and-story)
to test unattended route choices.

## 5. Drop in and play again

1. Reopen Aster's **Game Console**. Check the autonomous action count. Select **Take control**
   and confirm **You are playing**. Select **Show character recap** if it did not open on
   return. Check the recap against Aster's experience. An empty recap can mean nothing was
   witnessed during the handoff.
2. Reopen Rowan's **Game Console** and select **Take control** if Rowan is still acting
   autonomously or paused. Wait for **You are playing** in both windows. Speak a distinctive
   line as Aster, such as “Count the blue lanterns before dawn.” Check **Observation feed**
   and, if close enough to hear it, Rowan's view. Submit a reply as Rowan.
3. In the manager's **AI DM → Campaign audit**, under **Why a character acted**, select a
   **Recorded action** for Aster if there is one. Record what the character actually did,
   its decision tier, and any fallback reason. Comparable history and confidence are evidence
   of profile inputs. Use the actual selected action to assess how it played.

## 6. Restart and rewind

1. Record the current world time, active branch, completed raid, and the distinctive line.
   In Docker Desktop, open **Containers** and find the **tabletop-dm-v2** project. Select
   its **Stop** action and wait for the group to stop. This pauses the services for all worlds
   in this installation. Keep the project, containers, and volumes.
2. Start the game the same way as in [step 1](#1-open-the-game-and-make-a-test-world). Reopen
   the test world. Check the same active branch, world time, raid status, and player
   observations. The clock was paused before shutdown, so this checks whether the saved state
   survives a service restart.
3. In the administrator's **Timeline**, choose **Before the Saltworks raid** from **Checkpoint**.
   Enter a **Reason for restoring**, select **Preview restoration**, inspect the preview,
   and select **Activate restored timeline**. If the game is still draining, wait and check
   again in the same panel.
4. Before selecting **Resume restored world**, compare the restored clock and the new branch.
   **History branch** lets the manager inspect the archived branch. In **Story**, the first
   raid should be back to **Pending**. Refresh the active player view and check that the
   distinctive post-checkpoint line is gone from its active observations and recap.
5. Return to **Timeline**, select **Resume restored world**, and use the clock controls to
   run through simulated second 15 again. Observe whether the raid completes on this new
   branch. A raid on the archived branch and one on the new branch are separate occurrences.

[Docker Desktop container controls](https://docs.docker.com/desktop/use-desktop/container/)

## 7. Optional local AI DM test

If you already have a provider, [verify a real task](#verify-a-real-task-from-the-ai-dm-screen).
To start locally, run one of these servers on the same PC as Docker Desktop.

| Provider | Start from Windows | Model list in the browser | URL for TableTop DM |
| --- | --- | --- | --- |
| LM Studio | Load an installed model, then turn on **Start server** in **Developer** | [LM Studio model list](http://127.0.0.1:1234/v1/models) | `http://host.docker.internal:1234/v1` |
| Ollama | Open **Ollama** from Start and leave it running in the system tray | [Ollama model list](http://127.0.0.1:11434/v1/models) | `http://host.docker.internal:11434/v1` |

Copy the exact model `id` from the browser list. LM Studio with an installed Gemma 3 4B model,
a 16,384-token context, and JSON mode `0` completed a previous verified AI DM test. In LM
Studio, the per-model settings under **My Models** let you set that context size before loading
the model. Use the actual server port if you changed it. [LM Studio server](https://lmstudio.ai/docs/developer/core/server) · [LM Studio model settings](https://lmstudio.ai/docs/app/advanced/per-model) · [Ollama on Windows](https://docs.ollama.com/windows)

### Choose models in the dashboard

1. Sign in as administrator. Open **Admin Dashboard → AI providers**. Settings apply to all
   worlds on this installation. Start with **Ollama** or **LM Studio**. Give the profile a name,
   keep the suggested **Base URL** for Docker and enter the exact **Model** ID.
2. For a hosted service, choose **OpenRouter** or **Custom OpenAI-compatible**. Use the
   provider's HTTPS base URL and a model ID available to your account. Last Lantern
   can reuse [host defaults](OPERATIONS.md#openrouter-defaults-and-artwork). For
   a separate saved profile put the key in **API key**. A hosted provider
   may bill for requests and see campaign text. A DM task can include private instructions
   and excerpts from your books. Only use a provider you trust with that material.
3. Leave all roles unchecked and choose **Save provider**. In **Saved profiles**, select
   **Test** for that profile and confirm **Send test request**. This sends a short sample
   without game data. A successful reply verifies connectivity. Try a real task below
   to check that the selected model handles structured instructions.
4. Choose **Edit**. Check **AI DM**, **Character creation**, **Dialogue** or
   **Character decisions**, then **Save provider**. A blank key keeps the old one at the
   same endpoint. Save another profile to split roles between models. Changes apply to
   future requests. Unchecking a role or deleting its profile restores the server setting.
5. For an in-game player, choose **Dungeon Master → AI players**. **Configured model**
   uses a local author. **Hosted model** sends the character brief to the hosted author.
   The built-in runner plays these seats. For [Hermes or Iris](HERMES_A2A.md#start-with-a-blank-seat),
   choose **Hermes or Iris (A2A)**. Give each peer its own player key privately. No provider
   profile is required for an external player.

### Optional environment configuration

Use these advanced settings for an unassigned role, for example if the model requires
a different token parameter or JSON mode. Skip to verification if you used the dashboard.

1. In File Explorer, open the TableTop DM checkout. On the PC with the desktop launcher it is
   usually `D:\github\TableTop_DM`. Open its existing `.env` in Notepad. In Notepad's
   **File → Open** dialog, choose **All files** if you cannot see it.
2. Add or replace these settings and keep the rest of your file. Use the exact model ID and
   choose the provider's URL from the table. For Ollama, start with JSON mode `1`. For LM
   Studio, use `0`.

   ```ini
   TTDM_OPERATOR_MODE=openai-compatible
   TTDM_OPERATOR_BASE_URL=http://host.docker.internal:1234/v1
   TTDM_OPERATOR_MODEL=YOUR_MODEL_ID
   TTDM_OPERATOR_RUNTIME_KIND=LOCAL_LLM
   TTDM_OPERATOR_TIMEOUT=30
   TTDM_OPERATOR_MAX_TOKENS=1024
   TTDM_OPERATOR_TOKEN_PARAMETER=max_tokens
   TTDM_OPERATOR_JSON_MODE=0
   TTDM_OPERATOR_SEND_SEED=0
   ```

   For model-driven character choices or generated dialogue, use the same fields with
   `TTDM_DELIBERATION_` or `TTDM_DIALOGUE_` in place of `TTDM_OPERATOR_`. Start with
   `MAX_TOKENS=256` for those tiers. For a hosted endpoint use its API base, exact model,
   supported token parameter, and `HOSTED_LLM` as **RUNTIME_KIND**. The corresponding
   `API_KEY` belongs in the private `.env` when the provider asks for one.
3. Save the file as `.env`. In **Docker Desktop → Containers**, **Stop** the exact
   **tabletop-dm-v2** group, then start it as in [step 1](#1-open-the-game-and-make-a-test-world).
   Startup applies the settings to the stopped project. In-game **Save permissions**
   controls world authorization.

### Verify a real task from the AI DM screen

1. In **Story**, confirm **Raid at the Saltworks** is **Completed** on the current test timeline.
2. Open **AI DM**. In **Instruction**, enter “Inspect the world and verify that Raid at the
   Saltworks has reached Completed. Leave the world as it is.” Expand **Set a specific outcome**
   and paste this into **Outcome conditions (JSON)**.

   ```json
   {"conditions":[{"kind":"STORY_STAGE","scene_id":"first_raid","stage":"COMPLETED"}]}
   ```

3. Select **Queue instruction**. Refresh the campaign view or reopen **AI DM** if it still
   shows **Queued**. Open the task row and look for **Completed**, **Verified steps**, and
   the outcome check. Use the provider's request log if you need to corroborate which model
   actually ran. A responsive model list proves reachability. Completion with a verified
   outcome tests the integration.

## 8. Write down what happened

Use **PASS**, **FAIL**, or **BLOCKED** for each check you tried.

| Check | What to record |
| --- | --- |
| Two player seats | Correct playable character in each profile, and what the other character saw or heard |
| Unattended world | Time before closing the browsers and after return, the raid's milestone, and any visible resident activity |
| Player handoff | Action count, what the stand-in did, takeover and recap |
| Restart and rewind | Branch and clock readings, raid status, and where the distinctive line appeared |
| Real AI DM | Provider and model ID, task status, verified outcome, or the displayed failure |
| Authored route, scheduled weeding, exact stock | The Game Console has no authored route-choice control. Use the [typed route test](PLAYTEST_GUIDE.md#optional-typed-choice-for-route-verification) for the ending and the [terminal/API readback](PLAYTEST_GUIDE.md#record-the-clock-and-stock-numbers) for stock and work seconds. The starter forms cannot schedule Mira's weeding. Existing resident activities show a kind and status under **World activity**. |

To end the test, pause its world clock if it is still running. Keep the separate test world so
you can compare later sessions.
