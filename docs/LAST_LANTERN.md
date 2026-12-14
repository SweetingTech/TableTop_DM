# Run the six-player Last Lantern game

This creates a fresh harbor with the six original roles, the failed summoning, Mira,
the missing sluice crew, thirteen landmarks and Rusk at East Causeway. Each seat gets
a new character, dice and history. Events can differ on each run. The private playtest
save, transcripts, account credentials and models stay on the original machine.

## On the other computer

1. Install Git, Python 3.11 or later and Docker with Compose v2. Start Docker Desktop.
   Allow the first build to download dependencies. The container builds the web app.
2. In a terminal, clone the branch containing the feature. After it merges, clone main.

   ```powershell
   git clone --branch codex/37-portable-last-lantern https://github.com/SweetingTech/TableTop_DM.git
   cd TableTop_DM
   python scripts/manage.py start --lantern
   ```

3. Open [Admin Dashboard](http://127.0.0.1:8000/v2/admin). On a **new** install use
   the [initial administrator](../README.md#quick-start) and change the password.
   On an existing install use its administrator. Reopen **Admin Dashboard** after login.
4. Select **Last Lantern**. For the first run keep all seven selectors on **Rules · no model**
   and leave **Explore until I call the meeting** unchecked. This is the built-in guided
   test. It works with local models switched off and consumes no API credits.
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

## Play with live models

Go to **Admin Dashboard → AI providers** and [save and test profiles](GUI_PLAYTEST_GUIDE.md#choose-models-in-the-dashboard).
Start Ollama or LM Studio with a chat model, or configure a hosted provider with your own
credentials. Profiles may be saved without taking over global roles. Select **Refresh providers**
in Last Lantern before preparing the table. Pick a profile for the DM and separately for
each locally managed character. The same profile may serve several roles. For a setup like
the original playtest use the following assignments.

| Role | Character | Suggested controller |
| --- | --- | --- |
| DM | Mira and Rusk | An instruction-following chat model |
| Nera | Human cleric, former assassin | DeepSeek |
| Torren | Gnome cleric looking for a smith | GLM |
| Lark | Dwarf fighter and performer | Qwen |
| Serev | Human wizard with a paladin's vow | Nemotron |
| Cinder | Tiefling rogue, survivor of a burned bridge | Lil D via independent A2A |
| Vesper | Elf ranger mapping the harbor | Iris via independent A2A |

Model names above are suggestions. No paid provider is selected automatically. The model
sees its role's context and proposes an action from its current menu. Replies can cost
money even if invalid. The director limits repeated errors and stops for the host to
inspect. Fix the existing profile, then resume. A model may choose to wait.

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
