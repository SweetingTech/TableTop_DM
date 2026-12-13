import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import DungeonMasterPage from "../features/dm/DungeonMasterPage";
import type { AgentRequest, AgentSeat } from "../features/dm/api";

vi.mock("../app/AppContext", () => ({ useAppContext: () => ({ worlds: [], activeWorldId: "world" }) }));

const origin = "http://127.0.0.1:8111";
const agentPath = "/api/v2/dm/games/first/ai-players";
const secret = "private-test-bearer";
const character = {
  name: "Nyra", level: 1, species: "Human", class_name: "Ranger", background: "Sailor",
  ability_scores: { strength: 14, dexterity: 16 }, maximum_hit_points: 11, armor_class: 14,
  backstory: "Grew up on the river.", motive: "Find the ferry.", bond: "My crew.",
  rolls: { hp_die: 7, armor_die: 3 },
};

function respond(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), { status });
}

function dashboard(create: (input: AgentRequest) => Promise<Response>, local = "local-model", peer = origin, hosted = "") {
  const user = userEvent.setup();
  const requests: AgentRequest[] = [];
  let seat: AgentSeat | null = null;
  const fetch = vi.fn(async (path: string, options: RequestInit = {}) => {
    if (path === "/api/v2/games?view=dm") {
      const common = { world_id: "world", max_players: 4, description: "", status: "DRAFT" };
      return respond({ items: [
        { ...common, game_id: "first", name: "The Lantern", members: seat ? [
          { user_id: seat.user_id, display_name: seat.display_name, membership_role: "PLAYER", status: "JOINED" },
        ] : [] },
        { ...common, game_id: "second", name: "The Ferry", members: [] },
      ] });
    }
    if (path === agentPath && options.method === "POST") {
      const input: AgentRequest = JSON.parse(String(options.body));
      requests.push(input);
      const result = await create(input);
      if (result.ok) seat = (await result.clone().json()).seat;
      return result;
    }
    if (path.endsWith("/ai-players")) {
      return respond({ origin: peer, local_model: local, hosted_model: hosted, items: seat && path === agentPath ? [seat] : [] });
    }
    if (path === "/api/v2/dm/games/first/members/agent" && options.method === "DELETE") {
      seat = null;
      return new Response(null, { status: 204 });
    }
    return respond({ items: [] });
  });
  vi.stubGlobal("fetch", fetch);
  render(<MemoryRouter><DungeonMasterPage /></MemoryRouter>);
  return { user, requests, fetch };
}

function added(request: AgentRequest, ready = false) {
  return respond({
    origin, ...(request.provider === "A2A" ? { token: secret } : {}),
    seat: { ...request, user_id: "agent", model: request.provider === "LOCAL" ? "local-model" : "",
      character: ready ? character : null, status: ready ? "READY" : "WAITING" },
  }, 201);
}

describe("DM AI player seats", () => {
  it("keeps the external peer independent and labels hosted creation before sending a brief", async () => {
    const { user, requests } = dashboard(async input => added(input, true), "", origin, "hosted-author");
    await user.type(await screen.findByLabelText("AI player name"), "Harbor player");
    expect(screen.getByLabelText("AI provider")).toHaveValue("A2A");
    await user.selectOptions(screen.getByLabelText("AI provider"), "HOSTED");
    expect(screen.getByText(/may cost credits/)).toBeVisible();
    expect(requests).toHaveLength(0);
    await user.click(screen.getByRole("button", { name: "Add AI player" }));
    await screen.findByRole("article", { name: "Harbor player" });
    expect(requests[0].provider).toBe("HOSTED");
  });

  it("keeps the key through refresh, blocks changes during creation and forgets it on a game switch", async () => {
    let release!: () => void;
    const pending = new Promise<void>(resolve => { release = resolve; });
    const { user, requests, fetch } = dashboard(async input => { await pending; return added(input); });
    await user.type(await screen.findByLabelText("AI player name"), "  Iris  ");
    await user.click(screen.getByRole("button", { name: "Add AI player" }));
    expect(screen.getByRole("button", { name: /The Ferry/ })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Refresh roster" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Refresh AI players" })).toBeDisabled();
    await act(async () => release());
    const key = await screen.findByLabelText("AI player bearer key");
    expect(key).toHaveAttribute("type", "password");
    expect(key).toHaveValue(secret);
    expect(screen.getByText(origin)).toBeVisible();
    expect(requests).toEqual([{ display_name: "Iris", provider: "A2A", request_id: expect.stringMatching(/^[\da-f-]{36}$/) }]);
    expect(fetch).toHaveBeenCalledWith(agentPath, expect.objectContaining({ method: "POST", cache: "no-store" }));
    expect(JSON.stringify([sessionStorage, localStorage])).not.toContain(secret);
    const refresh = screen.getByRole("button", { name: "Refresh AI players" });
    await waitFor(() => expect(refresh).toBeEnabled());
    await user.click(refresh);
    await screen.findByRole("article", { name: "Iris" });
    expect(screen.getByLabelText("AI player bearer key")).toHaveValue(secret);
    await user.click(screen.getByRole("button", { name: /The Ferry/ }));
    await screen.findByRole("heading", { name: "The Ferry" });
    expect(screen.queryByLabelText("AI player bearer key")).not.toBeInTheDocument();
    await user.click(await screen.findByRole("button", { name: /The Lantern/ }));
    await screen.findByRole("article", { name: "Iris" });
    expect(screen.queryByLabelText("AI player bearer key")).not.toBeInTheDocument();
  });

  it("dismisses a key and removes only the selected AI member through the roster adapter", async () => {
    const { user, fetch } = dashboard(async input => added(input));
    await user.type(await screen.findByLabelText("AI player name"), "Iris");
    await user.click(screen.getByRole("button", { name: "Add AI player" }));
    await user.click(await screen.findByRole("button", { name: "Dismiss key" }));
    expect(screen.queryByLabelText("AI player bearer key")).not.toBeInTheDocument();
    await user.click(await screen.findByRole("button", { name: "Remove AI player Iris" }));
    expect(fetch).toHaveBeenCalledWith("/api/v2/dm/games/first/members/agent", expect.objectContaining({ method: "DELETE" }));
    await waitFor(() => expect(screen.queryByRole("article", { name: "Iris" })).not.toBeInTheDocument());
  });

  it("reuses the exact request after a failed POST and on a pending model seat", async () => {
    let attempts = 0;
    const { user, requests } = dashboard(async input => {
      attempts++;
      return attempts === 1 ? respond({ error: secret }, 503) : added(input, attempts === 3);
    });
    await user.selectOptions(await screen.findByLabelText("AI provider"), "LOCAL");
    expect(screen.getByText("local-model")).toBeVisible();
    await user.type(screen.getByLabelText("AI player name"), "Scout");
    const add = screen.getByRole("button", { name: "Add AI player" });
    await user.click(add);
    expect(await screen.findByRole("alert")).not.toHaveTextContent(secret);
    expect(screen.getByLabelText("AI player name")).toHaveValue("Scout");
    await waitFor(() => expect(add).toBeEnabled());
    await user.click(add);
    await user.click(await screen.findByRole("button", { name: "Retry character creation for Scout" }));
    await screen.findByText("READY");
    expect(requests).toHaveLength(3);
    expect(requests[0]).toMatchObject({ display_name: "Scout", provider: "LOCAL" });
    expect(requests[1]).toEqual(requests[0]);
    expect(requests[2]).toEqual(requests[0]);
    const sheet = within(screen.getByRole("article", { name: "Scout" }));
    await user.click(sheet.getByText("Nyra"));
    expect(sheet.getByText("HP roll").parentElement).toHaveTextContent("7");
    expect(sheet.getByLabelText("Starting abilities")).toHaveTextContent("DEX16");
    expect(sheet.getByText(/Find the ferry/)).toBeVisible();
    expect(screen.queryByLabelText("AI player bearer key")).not.toBeInTheDocument();
  });

  it("shows setup guidance with both providers disabled", async () => {
    dashboard(async input => added(input), "", "");
    expect(await screen.findByText(/Enable A2A or configure/)).toBeVisible();
    expect(screen.queryByRole("button", { name: "Add AI player" })).not.toBeInTheDocument();
  });
});
