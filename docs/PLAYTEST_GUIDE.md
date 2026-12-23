# Autonomous campaign playtest

For a walkthrough using the desktop launcher and browser screens, open the
[GUI playtest guide](GUI_PLAYTEST_GUIDE.md).

To watch six players in the harbor, use the [Last Lantern setup](LAST_LANTERN.md#on-the-other-computer)
and the [escort walkthrough](LAST_LANTERN.md#the-princess-escort). The director
runs inside the regular app. Use the [observations from two runs](verification/last-lantern/2026-12-22-escort.md)
as a comparison, allowing players to choose different actions.

The test below uses a separate Docker Compose project and a short Salt Road adventure.
You can repeat it with the same setup and compare the results. Use the results sheet
to record what passed, failed, or needs more evidence.

## 1. Start a clean test project

Run these commands in PowerShell from your TableTop DM checkout. Start Docker Desktop first. Keep this shell open so the project and environment-file variables remain available.

```powershell
git status --short --branch
git rev-parse --short HEAD
uv sync --locked

$playtestProject = 'ttdm-campaign-playtest-' + (Get-Date -Format 'yyyyMMdd-HHmmss')
$playtestDir = Join-Path (Get-Location) ".local-run\$playtestProject"
$playtestEnv = Join-Path $playtestDir 'stack.env'
New-Item -ItemType Directory -Path $playtestDir | Out-Null

$testOwnerPassword = [guid]::NewGuid().ToString('N')
$testRuntimePassword = [guid]::NewGuid().ToString('N')
$testRedisPassword = [guid]::NewGuid().ToString('N')
$testOperatorToken = [guid]::NewGuid().ToString('N')

@(
    "POSTGRES_PASSWORD=$testOwnerPassword"
    "APP_DATABASE_PASSWORD=$testRuntimePassword"
    "REDIS_PASSWORD=$testRedisPassword"
    "TTDM_OPERATOR_TOKEN=$testOperatorToken"
    "TTDM_IMAGE_TAG=$playtestProject"
    'APP_BIND_ADDRESS=127.0.0.1'
    'PORT=18780'
    'POSTGRES_BIND_ADDRESS=127.0.0.1'
    'POSTGRES_PORT=15432'
    'REDIS_BIND_ADDRESS=127.0.0.1'
    'REDIS_PORT=16379'
    'QDRANT_BIND_ADDRESS=127.0.0.1'
    'QDRANT_HTTP_PORT=16333'
    'QDRANT_GRPC_PORT=16334'
) | Set-Content -LiteralPath $playtestEnv -Encoding utf8

function Invoke-PlaytestCompose {
    docker compose --env-file $playtestEnv -p $playtestProject -f infra/docker-compose.yml @args
    if ($LASTEXITCODE -ne 0) { throw "Docker Compose exited $LASTEXITCODE" }
}
Write-Output "Test project $playtestProject"
Write-Output "Private configuration file $playtestEnv"
```

Choose unused loopback ports if one of these is occupied. The published ports in the private file take effect unless the shell overrides the same variables. Use an ordinary PowerShell window without those overrides. The unique project name separates this run’s volumes and containers from your regular campaign, and the unique image tag keeps its build separate.

## 2. Start a model provider

Choose one installed model. Run the inference server on the same Windows machine as Docker Desktop for local play.

- **LM Studio.** Open the **Developer** tab, select a downloaded chat model, and turn on the local server. The default port is 1234. To use the CLI, use `lms ls`, `lms load <model-key> --context-length 16384`, and `lms server start --port 1234 --bind 127.0.0.1`. The verified local AI DM smoke test used the installed Gemma 3 4B model with a 16,384-token context and JSON mode set to `0`. [LM Studio local server](https://lmstudio.ai/docs/developer/core/server) · [OpenAI-compatible API](https://lmstudio.ai/docs/developer/openai-compat)
- **Ollama.** In a separate PowerShell window, set `$env:OLLAMA_HOST = '127.0.0.1:11434'` and `$env:OLLAMA_NO_CLOUD = '1'`, then run `ollama serve`. Keep the window open. Run `ollama list` with the same host setting in another terminal if you need the installed tags. [Ollama local settings](https://docs.ollama.com/faq) · [OpenAI-compatible API](https://docs.ollama.com/api/openai-compatibility)

Use Windows loopback to check the model list and the Docker Desktop host address for requests from TableTop DM containers. [Docker Desktop networking](https://docs.docker.com/desktop/features/networking/)

| Runtime | List models from Windows | Base URL inside Docker Desktop |
| --- | --- | --- |
| LM Studio local server, default port | `http://127.0.0.1:1234/v1/models` | `http://host.docker.internal:1234/v1` |
| Ollama running on Windows, default port | `http://127.0.0.1:11434/v1/models` | `http://host.docker.internal:11434/v1` |

Use your actual listener port. For a provider on another machine, use its reachable API base ending in `/v1` in both places. For a bare-host TableTop DM process and a same-host model server, use the server’s loopback base URL instead.

```powershell
# Use 1234 for LM Studio or 11434 for Ollama.
$playtestProviderPort = 11434
(Invoke-RestMethod "http://127.0.0.1:${playtestProviderPort}/v1/models").data |
    Select-Object -ExpandProperty id
```

Copy an exact existing model ID from that result. The application has separate switches for AI DM planning, character deliberation, and generated dialogue. For a local test you can choose the same endpoint and model for all three:

```powershell
$playtestModelBase = Read-Host 'Enter the container-reachable OpenAI-compatible base URL ending in /v1'
$playtestModelId = Read-Host 'Enter the exact model ID from /v1/models'
$playtestJsonMode = '1' # Use '0' with LM Studio.
foreach ($playtestTier in 'OPERATOR', 'DELIBERATION', 'DIALOGUE') {
    $playtestTokens = if ($playtestTier -eq 'OPERATOR') { 1024 } else { 256 }
    @(
        "TTDM_$($playtestTier)_MODE=openai-compatible"
        "TTDM_$($playtestTier)_BASE_URL=$playtestModelBase"
        "TTDM_$($playtestTier)_MODEL=$playtestModelId"
        "TTDM_$($playtestTier)_TIMEOUT=30"
        "TTDM_$($playtestTier)_MAX_TOKENS=$playtestTokens"
        "TTDM_$($playtestTier)_TOKEN_PARAMETER=max_tokens"
        "TTDM_$($playtestTier)_JSON_MODE=$playtestJsonMode"
        "TTDM_$($playtestTier)_SEND_SEED=0"
        "TTDM_$($playtestTier)_RUNTIME_KIND=LOCAL_LLM"
    ) | Add-Content -LiteralPath $playtestEnv -Encoding utf8
}
```

These are starting settings for a local endpoint. Select `HOSTED_LLM` for a hosted provider and use the token parameter its API accepts. If the selected endpoint needs bearer authentication, edit the private test file and set the applicable `TTDM_OPERATOR_API_KEY`, `TTDM_DELIBERATION_API_KEY`, and `TTDM_DIALOGUE_API_KEY` values. Keep keys, the private file, and authentication details out of your notes and screenshots. With local authentication disabled, Docker Desktop can use this probe after the stack starts:

```powershell
Invoke-PlaytestCompose exec -T app python -c 'import json,os,urllib.request; models = json.load(urllib.request.urlopen(os.environ["TTDM_DIALOGUE_BASE_URL"].rstrip("/") + "/models", timeout=8)); print([m["id"] for m in models["data"]])'
```

An unreachable endpoint or missing model ID points to provider setup. Check the model server, listener port, and endpoint from the model server UI. For an authenticated provider, verify through the configured AI DM request and keep the key in the private file. If no model is available, run the deterministic setup and recovery checks and record the model-backed steps as blocked.

Send one short prompt in the provider before queuing the campaign. This loads the model and
makes it easier to distinguish a cold-start timeout from a rejected plan. A model-list response
confirms reachability. A successful AI DM run also needs a prompt response within the configured
timeout and a plan that passes application validation. If the provider explicitly rejects
`response_format: json_object`, set the affected tier's `TTDM_*_JSON_MODE=0` and retry after
recreating the test services. That mode accepts plain JSON or a single complete Markdown JSON
block. TableTop DM validates the returned plan or choice before it can be used.

## 3. Start the stack and prepare two players

```powershell
Invoke-PlaytestCompose config --quiet
Invoke-PlaytestCompose up -d --build app worker projector runner world-runner operator-runner
Invoke-PlaytestCompose ps
Invoke-RestMethod 'http://127.0.0.1:18780/readyz'
```

Repeat the readiness request after startup until `ready` is `true` and `storage_mode` is `postgres`. Check that all six named services are running. Readiness covers the application and durable stores. Prove model use separately in the AI DM task and Campaign audit.

1. Open [the test app](http://127.0.0.1:18780/v2) in your regular browser profile. Sign into the new test installation as `admin` with the fresh-install bootstrap password `admin123` and complete the password change.
2. In **Control Plane**, create a world named **Salt Road playtest**. Select it and start a **LIVE** run with seed `101` if the chosen world has no live run.
3. In **Admin Dashboard**, create two disposable player accounts and grant **Player** in that world. Use two separate browser profiles for these player sessions. Each player changes their temporary password and creates a card from **Player Dashboard**. For the first, give Aster a motive to keep passage open and a backstory about helping the harbor. For the second, give Rowan a motive to protect the village’s supplies and a different backstory.
4. As the administrator, open **Dungeon Master**, host a game in that world, add each account with its exact **Playable character**, then select **Start game**. Check each signed-in player can open **Game Console** and select their own body.
5. Get each bound **entity ID** using its owner’s browser. Open `http://127.0.0.1:18780/api/v2/player/characters` in a separate tab and copy only that card’s `entity_id`. It is populated after the game body is bound. Save the primary card’s `world_id` for the evidence notes.

[Role setup guide](ROLE_SETUP_GUIDE.md)

## 4. Install the starter world and story

From the same test shell, enter the two bound body IDs. This uses the same Saltworks fixture that the durable browser story test imports. It adds a second player placement and lengthens the clue window so you can deliberately test the two routes.

```powershell
$env:TTDM_PLAYTEST_PRIMARY_BODY = Read-Host 'Aster entity_id'
$env:TTDM_PLAYTEST_SECOND_BODY = Read-Host 'Rowan entity_id'
$env:TTDM_PLAYTEST_OUTPUT = $playtestDir

@"
import json
import os
from pathlib import Path
from uuid import UUID

from domains.tabletop.campaign.setup import WorldDefinition
from domains.tabletop.campaign.story import StoryDefinition
from tests.unit.tabletop.test_campaign_story import adventure

first = str(UUID(os.environ["TTDM_PLAYTEST_PRIMARY_BODY"]))
second = str(UUID(os.environ["TTDM_PLAYTEST_SECOND_BODY"]))
if first == second:
    raise SystemExit("Use two different bound bodies.")
directory = Path(os.environ["TTDM_PLAYTEST_OUTPUT"])
world, story = adventure(first)
wharf = world["locations"][0]["zone_id"]
world["placements"].append({"entity_id": second, "zone_id": wharf, "x": 11, "y": 12})
world["factions"][1]["members"].append(second)
story["set_pieces"][0]["opens_seconds"] = 15
story["set_pieces"][0]["deadline_seconds"] = 160
story["set_pieces"][1]["opens_seconds"] = 20
story["set_pieces"][1]["deadline_seconds"] = 240
story["set_pieces"][2]["opens_seconds"] = 60
story["set_pieces"][2]["deadline_seconds"] = 360
WorldDefinition.model_validate(world)
StoryDefinition.model_validate(story)
for name, payload in (("world", world), ("story", story)):
    (directory / f"{name}.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")
print("Mira entity_id:", world["residents"][0]["entity_id"])
print("Saltworks zone_id:", world["locations"][-1]["zone_id"])
"@ | uv run --no-sync python -
if ($LASTEXITCODE -ne 0) { throw 'Starter fixtures did not generate.' }

Get-Content -Raw -LiteralPath (Join-Path $playtestDir 'world.json') | Set-Clipboard
```

1. From **Dungeon Master**, open **Campaign console** and select **Salt Road playtest**. Open **Setup**. Paste the world JSON into **Campaign definition (JSON)** and select **Install starting world**.
2. Copy the story file with the following command, paste into **Story definition (JSON)**, then select **Install story milestones**.

   ```powershell
   Get-Content -Raw -LiteralPath (Join-Path $playtestDir 'story.json') | Set-Clipboard
   ```

3. Open **Story** and check the three milestones are visible to the manager. The required raid changes Saltworks stock. The clue gives the character two possible outcomes, and only one choice opens the follow-up raid. Test world setup and story installation once per timeline.
4. In **AI DM**, enable the service for this test world and select **Save permissions**. Open **Clock & activity**, set **Simulated seconds per tick** to `1`, choose **A simulated time** under **Run until**, enter `1`, and select **Run world**. Wait for the clock to pause at second 1. This initializes the clock before any work is scheduled.
5. Start Mira's weeding from the manager's signed-in test browser. Paste this into its developer console after replacing the two IDs. The first comes from the player card, and the second is printed by the fixture command above.

   ```javascript
   {
     const worldId = "paste the test card's world_id";
     const miraId = "paste Mira's entity_id";
     const base = "/api/v2/worlds/" + worldId;
     const { timeline } = await (await fetch(base + "/viewpoints")).json();
     if (!timeline?.run?.run_id) throw new Error("Start the test world's live run first.");
     const reply = await fetch("/api/v2/commands", {
       method: "POST",
       headers: { "Content-Type": "application/json" },
       body: JSON.stringify({
         command_type: "tabletop.activity.start",
         world_id: worldId,
         branch_id: timeline.branch_id,
         run_id: timeline.run.run_id,
         idempotency_key: "playtest-weed-" + crypto.randomUUID(),
         parameters: { entity_id: miraId, kind: "WEED", duration_seconds: 180 }
       })
     });
     if (!reply.ok) throw new Error("Activity request failed with HTTP " + reply.status);
     console.log("Weeding activity accepted", await reply.json());
   }
   ```

6. In **Timeline**, select **Hold world for capture**. Use **Check checkpoint hold** until ready, then label the checkpoint **Before the Saltworks raid** and select **Capture and release**. Capture it before the clock reaches simulated second 15.

## 5. Verify the model and unattended play

1. In **AI DM**, enable the AI DM in this test world and select **Save permissions** as the administrator. Queue an unambiguous instruction in **Instruction**, then select **Queue instruction**. Use **Verify that Aster is alive**, select **Set a specific outcome**, and enter `{"conditions":[{"kind":"BODY_ALIVE","entity_id":"<Aster entity ID>"}]}` in **Outcome conditions (JSON)**. The typed outcome lets you verify what the AI DM actually checked. Confirm the task reaches **Completed**, **Verified steps** shows the verified body check, and Aster is alive in the active world. The private task API retains the saved plan’s `provider_version`. Mark the live-model check PASS after a provider-backed plan reaches a verified outcome. If you change the test environment file after starting the stack, run `Invoke-PlaytestCompose up -d --force-recreate app runner operator-runner` to apply the new model settings.
2. On Aster’s **Character control**, record existing movement evidence. Have Aster make a few ordinary movement and speech choices around the wharf, keeping within range of Mira. Record whether the profile starts from the card and backstory or reports comparable human actions. Have Rowan speak to Aster from nearby, then select **Let character act** on Aster so a reply can be selected. Use an **Autonomous action limit** high enough for the test without leaving it unlimited. Put Rowan on **Let character act** before the unattended window too.
3. In **Clock & activity**, record the starting clock value and Mira's activity. Set **Simulated seconds per tick** to `1`, choose **Freeze time** when the worker is offline, set **Run until** to **A simulated time**, enter `45`, and select **Run world**. Close both player profiles and the DM browser. Reopen after the clock has had time to reach the boundary. Check that **Raid at the Saltworks** completed, Saltworks stock dropped from 8 to 6, and Mira's weeding progressed while the browsers were closed.
4. In **AI DM → Campaign audit → Why a character acted**, check the model tier and any fallback reason. For a selected generated reply, retain the private proposal’s dialogue status `GENERATED` and the visible in-character exchange. The character chooser consults its model when eligible choices are close. A single deterministic action is inconclusive. [Character decisions and dialogue](API_AND_WORKFLOWS.md#generated-dialogue-and-tactical-choices)
5. Record whether a stand-in takes an offered route or moves away. Give the bound character a
   backstory tied to its preferred approach and keep it near Mira when the clue opens.
   Check **Story** for the actual ending and any later raid. A character who walks away can leave
   the clue open for someone else. Let the clock pass the clue deadline to verify a missed
   opportunity. The typed player command below can separately verify each authored ending.

### Record the clock and stock numbers

Run this from the signed-in manager's test browser before starting the unattended interval and
after returning. Use the IDs printed earlier. The UI displays the activity and story stages. This
read adds the numeric progress and stock for the same active branch. [World time and offscreen activities](API_AND_WORKFLOWS.md#world-time-and-offscreen-activities)

```javascript
{
  const worldId = "paste the test card's world_id";
  const miraId = "paste Mira's entity_id";
  const saltworksId = "paste the Saltworks zone_id";
  const base = "/api/v2/worlds/" + worldId;
  const { timeline } = await (await fetch(base + "/viewpoints")).json();
  const branch = base + "/branches/" + timeline.branch_id;
  const [clock, inspection] = await Promise.all([
    fetch(branch + "/clock"),
    fetch(branch + "/operator/tools/world.inspect", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ idempotency_key: "playtest-inspect-" + crypto.randomUUID(), parameters: {} })
    })
  ]);
  if (!clock.ok || !inspection.ok) {
    throw new Error(`Clock HTTP ${clock.status}, inspection HTTP ${inspection.status}`);
  }
  const timing = await clock.json();
  const { output } = await inspection.json();
  console.log({
    branch: timeline.branch_id,
    seconds: timing.clock?.seconds,
    miraWorkSeconds: timing.activities?.[miraId]?.progress_seconds,
    salt: output.regional_stock?.[saltworksId]?.resources?.salt,
    story: output.story_progress
  });
}
```

### Optional typed choice for route verification

From a player’s own signed-in browser, select **Take control** and keep the player body near Mira before the clue deadline. Replace the two IDs below. The browser session supplies actor authority and the code reads the exact live branch, run, and controller epoch for this character.

```javascript
{
  const worldId = "paste the test card's world_id";
  const entityId = "paste this player's entity_id";
  const base = "/api/v2/worlds/" + worldId;
  const viewpoints = await (await fetch(base + "/viewpoints")).json();
  const branchId = viewpoints.timeline.branch_id;
  const runId = viewpoints.timeline.run.run_id;
  const scopedBody = base + "/branches/" + branchId + "/entities/" + entityId;
  const scene = await (await fetch(scopedBody + "/scene")).json();
  console.log(scene.story_opportunities);
  const control = await (await fetch(scopedBody + "/control?run_id=" + runId)).json();
  const response = await fetch("/api/v2/commands", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      command_type: "tabletop.campaign.choose",
      world_id: worldId,
      branch_id: branchId,
      run_id: runId,
      embodied_entity_id: entityId,
      control_epoch: control.control.epoch,
      idempotency_key: "playtest-" + crypto.randomUUID(),
      parameters: { scene_id: "crossroads", choice_id: "leave" }
    })
  });
  console.log(response.status, await response.json());
}
```

With `leave`, look for **Harbor abandoned** in the choice receipt. Resume the clock to a later simulated second and check that **Follow-up Raid** can remove two more units of salt. Replay the route test from the checkpoint and use `bargain` for **Uneasy truce** without that follow-up raid. A missed opportunity, absent informant, or lost body control is a different result. Record it and retry from the checkpoint when appropriate.

## 6. Drop in, leave, and return

1. Reopen Aster’s **Game Console** and select **Take control**. Confirm **You are playing**. Review the **Character recap** and make sure it contains only Aster’s permitted experience from the active timeline.
2. Act in character for several moves or lines of dialogue. Check the other player’s separate browser sees the scene update once and perceives only what their character can sense. If you check Aster’s private recap endpoint from Rowan’s account, record the authorization denial. The Game Console only offers Rowan their own playable body.
3. Select **Let character act** again, or set **On disconnect** to a finite timeout while you are in human control and actually close that browser profile. Leave the clock running through a known boundary. Check Aster acts under a single controller and the other character and world continue. Rejoin and select **Take control**. Verify the handoff changes controller once, the recap arrives, and later human commands use the new controller state.
4. Record whether similar recent actions informed an observable stand-in choice. For the first run with no comparable actions, separately record that the profile falls back to the card and backstory. A confidence badge alone does not prove the stand-in followed a preference in play.

## 7. Restart, rewind, and test what characters remember

1. After the first raid, speak a unique in-world phrase that you can identify later. Record active branch and run IDs, simulated time, story stage, and one visible event ID.
2. Stop and restart the full test project without deleting its volumes.

   ```powershell
   Invoke-PlaytestCompose stop
   Invoke-PlaytestCompose up -d app worker projector runner world-runner operator-runner
   Invoke-PlaytestCompose ps
   Invoke-RestMethod 'http://127.0.0.1:18780/readyz'
   ```

3. Sign back in if necessary. Verify the pre-restart branch and run are current, the clock obeyed the selected offline policy, and the raid, character progress, and phrase did not get applied twice. Resume the clock through the next boundary.
4. Open **Timeline**, select **Before the Saltworks raid**, enter a reason and select **Preview restoration**. Review the preview, select **Activate restored timeline**, then **Resume restored world**. If activation reports the world is still draining, check again as directed by the UI.
5. Check the continuation has a new active branch and run, the clock is back at the checkpoint, and the old branch is shown as archived to the operator. Reopen the player view or check its automatic refresh. The post-checkpoint phrase and discarded raid consequence should be absent from the active character’s scene and recap. Characters should not speak about archived events, control handoffs, test instructions, checkpoints, or private DM knowledge. The raid can happen anew when the resumed clock crosses its scheduled boundary. Compare its timeline to the archived occurrence when checking for duplicate effects.

## 8. Save the result and stop the test

Save a small Markdown result outside the repository or in the private test directory. Include the tested Git revision, model ID and whether its endpoint was local or hosted, branch/run IDs before and after rewind, clock readings, and outcomes for each row. Record observed receipts, accepted event IDs, or screenshots with secrets and operator-only notes removed.

| Check | Evidence to record |
| --- | --- |
| Two-player session | Owned bodies, one scene refresh per action, and private view boundaries |
| Unattended world | Clock and world activity counts before and after all browsers closed |
| Real models | AI DM verified effect, a model-selected character action if observed, and generated dialogue if observed |
| Authored outcomes | Ending reached, whether anyone supplied a route choice, and the branch for each result |
| Player handoff | Controller states, comparable behavior evidence or card fallback, and private recap |
| Durable restart | Stored results survive and actions are applied once |
| Rewind | Restored boundary and current relevant state with no discarded observations |

Use `PASS`, `FAIL`, or `BLOCKED` for each row. Note what you observed before deciding whether to mark a campaign milestone complete. Keep the provider secret and private dotenv file out of any shared package.

To free running resources and preserve the test save:

```powershell
Invoke-PlaytestCompose stop
```

After saving your evidence, you can remove the test containers and network and keep its saved state with `Invoke-PlaytestCompose down`. Use `Invoke-PlaytestCompose down --volumes` only when you intend to delete this uniquely named test campaign’s own volumes permanently. Keep your regular campaign under its own project and configuration. [Operations and backup](OPERATIONS.md#backup-and-restore)
