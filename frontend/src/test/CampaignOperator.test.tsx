import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import CampaignOperatorPage from "../features/campaign/CampaignOperatorPage";

const auth = vi.hoisted(() => ({ refresh: vi.fn(), setActiveWorldId: vi.fn() }));
vi.mock("../app/AppContext", () => ({ useAppContext: () => ({
  worlds: [{ world_id: "play", name: "Player world" }, { world_id: "manage", name: "Managed world" }],
  activeWorldId: "play", setActiveWorldId: auth.setActiveWorldId, loading: false, error: "", source: "live", refresh: auth.refresh,
}) }));
vi.mock("../features/auth/AuthContext", () => ({ useAuth: () => ({ user: {
  user_id: "test-dm", is_admin: false, has_dm_role: true, world_roles: [{ world_id: "play", roles: ["PLAYER"] }, { world_id: "manage", roles: ["DM"] }],
} }) }));

const world = "/api/v2/worlds/manage";
const branch = `${world}/branches/canon`;
const clock = { paused: true, seconds: 45, epoch: 3, executor_actor_id: "clock-actor", seconds_per_tick: 10, offline_policy: "FREEZE", max_catch_up_ticks: 10 };
const queued = { task_id: "task", status: "QUEUED", revision: 2, request: { instruction: "Create three rival factions" }, progress: { active_branch_id: "canon", active_run_id: "live", receipts: [], failure: null, failed_step: null, last_receipt: null, question: null, plan: null } };
function reply(data: unknown, status = 200) {
  return new Response(JSON.stringify(data), { status, headers: { "Content-Type": "application/json" } });
}
function renderCampaign() {
  return render(<MemoryRouter initialEntries={["/dm/campaign"]}><CampaignOperatorPage /></MemoryRouter>);
}

beforeEach(() => {
  let taskSent = false;
  let restored = false;
  const plan = { request_id: "revision", expected_epoch: 0, successor_branch_id: "restored", successor_run_id: "next-run", candidate_state_hash: "preview-hash", provenance: { planned_correction: { resulting_state_hash: "corrected-hash", request: { corrections: [{ fact: "HIT_POINTS", entity_id: "hero", hit_points: 8 }] } } } };
  vi.mocked(fetch).mockImplementation(async (input, init) => {
    const path = String(input);
    const active = restored ? "restored" : "canon";
    const activeRun = restored ? "next-run" : "live";
    const activeBranch = `${world}/branches/${active}`;
    if (path === `${world}/viewpoints`) return reply({
      items: [{ entity_id: "hero", name: "Gardener", can_act: false, entity_type: "NPC" }],
      timeline: { branch_id: active, continuation_epoch: restored ? 1 : 0, run: { run_id: activeRun, status: restored ? "PAUSED" : "RUNNING" } },
    });
    if (path === `${activeBranch}/operator/tools/world.inspect`) return reply({ status: "DONE", output: {
      canonical_branch_id: active, continuation_epoch: restored ? 1 : 0, campaign_configured: true,
      continuations: [{ branch_id: "canon", active: !restored }, ...(restored ? [{ branch_id: active, active: true }] : [])],
      protections: {},
      entities: [{ entity_id: "hero", name: "Gardener", type: "NPC" }], zones: { dock: { name: "Docks" } },
      factions: { singleton: { boats: { revision: 4, faction: { faction_id: "boats", name: "Boat faction", members: ["hero"], leader_id: "hero", territory: ["dock"], goals: [] } } } },
      gods: {}, deity_definitions: [],
      story_outline: [], story_progress: {},
    } });
    if (path === `${activeBranch}/clock`) return reply({ clock, activities: { hero: { kind: "WEED", status: "ACTIVE" } } });
    if (path === `${branch}/operator/tools/tabletop.clock.configure` || path === `${branch}/operator/tools/tabletop.faction.configure`) return reply({ status: "DONE", output: {} });
    if (path === `${world}/operator/principal`) return reply({ enabled: true, allow_revision: false, actor_id: "ai" });
    if (path === `${world}/operator/tasks` && init?.method === "POST") {
      taskSent = true;
      return reply(queued, 201);
    }
    if (path === `${world}/operator/tasks`) return reply({ tasks: taskSent ? [queued] : [] });
    if (path === `${activeBranch}/operator/audit`) return reply({
      interventions: [{ event_id: "protected", entity_id: "hero", behavior: "NONLETHAL", source: "MELEE", seconds: 20, proposed_damage: 12, applied_damage: 3 }],
      decisions: [{ event_id: "decided", entity_id: "hero", event_type: "tabletop.moved", created_at: "2040-01-01T00:00:00Z" }],
    });
    if (path === `${activeBranch}/operator/audit/events/decided`) return reply({ event_id: "decided", available: true, chosen_action: "move", rationale: "The garden needed care." });
    if (path === `${branch}/narration`) return reply({ entries: [{ narration_id: "observation", text: "The gardener bends over the path." }] });
    if (path === `${activeBranch}/operator/tools`) return reply({ tools: ["checkpoint.list", "revision.prepare", "revision.activate", "revision.resume", "tabletop.protection.configure"].map(name => ({ name, available: true })) });
    if (path === `${activeBranch}/operator/tools/checkpoint.list`) return reply({ status: "DONE", output: { checkpoints: [{ label: "Before the raid", manifest: { checkpoint_id: "checkpoint", boundary: { simulated_seconds: 9 } } }] } });
    if (path === `${branch}/operator/tools/revision.prepare` || path === `${branch}/operator/tools/revision.inspect`) return reply({ status: "DONE", output: plan });
    if (path === `${branch}/operator/tools/revision.activate`) { restored = true; return reply({ status: "DONE", output: { phase: "COMMITTED" } }); }
    if (path === `${branch}/operator/tools/revision.resume`) return reply({ status: "DONE", output: {} });
    return reply({ error: "unexpected test route" }, 404);
  });
});

describe("campaign console", () => {
  it("selects a world managed by this DM and runs its current clock to a set time", async () => {
    const user = userEvent.setup();
    renderCampaign();
    expect(await screen.findByText("Day 1, 00:00:45")).toBeVisible();
    expect(screen.queryByRole("option", { name: "Player world" })).toBeNull();
    expect(screen.getByText("Gardener")).toBeVisible();
    const pacing = screen.getByLabelText("Conversation pacing");
    expect(pacing).toHaveValue("fixed");
    await user.selectOptions(pacing, "adaptive");
    expect(screen.getByText(/Dialogue slows the whole world/)).toBeVisible();
    await user.selectOptions(screen.getByLabelText("Run until"), "time");
    await user.type(screen.getByLabelText("Stop at simulated second"), "120");
    await user.click(screen.getByRole("button", { name: "Run world" }));
    await screen.findByText("World clock updated.");
    const write = vi.mocked(fetch).mock.calls.find(([input]) => String(input).endsWith("/tabletop.clock.configure"));
    expect(JSON.parse(String(write?.[1]?.body))).toMatchObject({
      run_id: "live", parameters: { expected_epoch: 3, executor_actor_id: "clock-actor", paused: false, seconds_per_tick: 10, adaptive: true, until_seconds: 120 },
    });
  });

  it("submits and displays a private AI DM task on the active timeline", async () => {
    const user = userEvent.setup();
    renderCampaign();
    await user.click(await screen.findByRole("button", { name: "AI DM" }));
    await user.type(screen.getByLabelText("Instruction"), "Create three rival factions");
    await user.click(screen.getByRole("button", { name: "Queue instruction" }));
    expect(await screen.findByText("Create three rival factions")).toBeVisible();
    const [, options] = vi.mocked(fetch).mock.calls.find(([url, init]) => url === `${world}/operator/tasks` && init?.method === "POST") ?? [];
    expect(JSON.parse(String(options?.body))).toMatchObject({ instruction: "Create three rival factions", branch_id: "canon", run_id: "live" });
    expect(screen.queryByRole("button", { name: "Save permissions" })).toBeNull();
  });

  it("requests only the spectator projection for the chosen viewpoint", async () => {
    const user = userEvent.setup();
    renderCampaign();
    await user.click(await screen.findByRole("button", { name: "Story" }));
    expect(await screen.findByText("The gardener bends over the path.")).toBeVisible();
    await waitFor(() => {
      const [, options] = vi.mocked(fetch).mock.calls.find(([url]) => url === `${branch}/narration`) ?? [];
      expect(JSON.parse(String(options?.body))).toMatchObject({ audience: "SPECTATOR", observer_entity_id: "hero", run_id: "live" });
    });
  });

  it("shows the intervention and reads the explanation for a selected branch event", async () => {
    const user = userEvent.setup();
    renderCampaign();
    await user.click(await screen.findByRole("button", { name: "AI DM" }));
    expect(await screen.findByText("Damage applied 3 of 12")).toBeVisible();
    await user.selectOptions(screen.getByLabelText("Recorded action"), "decided");
    expect(await screen.findByText("The garden needed care.")).toBeVisible();
    const [, options] = vi.mocked(fetch).mock.calls.find(([input]) => input === `${branch}/operator/audit/events/decided`) ?? [];
    expect(options?.cache).toBe("no-store");
  });

  it("does not show campaign controls after an authorization denial", async () => {
    vi.mocked(fetch).mockResolvedValue(reply({ error: "Campaign scope denied" }, 403));
    renderCampaign();
    expect(await screen.findByText("Campaign scope denied")).toBeVisible();
    expect(screen.queryByRole("button", { name: "Run world" })).toBeNull();
  });

  it("uses the installed faction revision and preserves its world assignments when editing goals", async () => {
    const user = userEvent.setup();
    renderCampaign();
    await user.click(await screen.findByRole("button", { name: "Setup" }));
    await user.type(screen.getByLabelText("Faction goals (one per line)"), "Trade at the docks");
    await user.click(screen.getByRole("button", { name: "Save faction" }));
    const [, wire] = vi.mocked(fetch).mock.calls.find(([url]) => url === `${branch}/operator/tools/tabletop.faction.configure`) ?? [];
    expect(JSON.parse(String(wire?.body))).toMatchObject({ run_id: "live", parameters: {
      expected_revision: 4, faction_id: "boats", members: ["hero"], territory: ["dock"], goals: ["Trade at the docks"],
    } });
  });

  it("previews corrections and resumes an activated successor using the source revision", async () => {
    const user = userEvent.setup();
    renderCampaign();
    await user.click(await screen.findByRole("button", { name: "Timeline" }));
    await user.type(await screen.findByLabelText("Reason for restoring"), "Return before the raid");
    await user.click(screen.getByText("Include factual corrections"));
    const corrections = [{ fact: "HIT_POINTS", entity_id: "hero", hit_points: 8 }];
    await user.click(screen.getByLabelText("Corrections (JSON)"));
    await user.paste(JSON.stringify(corrections));
    await user.click(screen.getByRole("button", { name: "Preview restoration" }));
    expect(await screen.findByText("preview-hash")).toBeVisible();
    expect(screen.getByText("Set hit points to 8")).toBeVisible();
    const [, preview] = vi.mocked(fetch).mock.calls.find(([url]) => url === `${branch}/operator/tools/revision.prepare`) ?? [];
    expect(JSON.parse(String(preview?.body))).toMatchObject({ parameters: {
      source_checkpoint_id: "checkpoint", expected_epoch: 0, source_live_run_id: "live", corrections,
    } });
    await user.click(screen.getByRole("button", { name: "Activate restored timeline" }));
    await user.click(await screen.findByRole("button", { name: "Resume restored world" }));
    const [, resume] = vi.mocked(fetch).mock.calls.find(([url]) => url === `${branch}/operator/tools/revision.resume`) ?? [];
    expect(JSON.parse(String(resume?.body))).toMatchObject({ parameters: { revision_request_id: "revision", expected_epoch: 1, run_clock: true } });
  });
});
