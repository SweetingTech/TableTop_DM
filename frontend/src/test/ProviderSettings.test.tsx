import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import AdminDashboardPage from "../features/admin/AdminDashboardPage";
import type { ProviderDetails, ProviderProfile } from "../features/admin/api";

vi.mock("../app/AppContext", () => ({ useAppContext: () => ({ worlds: [], activeWorldId: "" }) }));

const path = "/api/v2/admin/ai-providers";
const presets = {
  OLLAMA: "http://host.docker.internal:11434/v1",
  LM_STUDIO: "http://host.docker.internal:1234/v1",
  OPENROUTER: "https://openrouter.ai/api/v1",
};
const home: ProviderProfile = {
  id: "first", name: "Home", kind: "OLLAMA", base_url: presets.OLLAMA,
  model: "test:local", roles: ["operator", "creation"], has_key: false,
};
const secret = "test-only-sensitive-credential";
const response = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });

function setup(initial: ProviderProfile[] = [], options: { enabled?: boolean; failWrite?: boolean; failRead?: boolean } = {}) {
  const user = userEvent.setup();
  let items = initial;
  const fetch = vi.fn(async (url: string, init: RequestInit) => {
    if (url === "/api/v2/admin/users") return response({ items: [] });
    if (!url.startsWith(path)) return response({}, 404);
    if (!init.method) return options.failRead ? response({ error: secret }, 403)
      : response({ items, presets, enabled: options.enabled ?? true });
    if (init.method === "DELETE") {
      items = items.filter(item => url !== path + "/" + item.id);
      return new Response(null, { status: 204 });
    }
    if (url.endsWith("/test")) return response({ ok: true });
    if (options.failWrite) return response({ error: secret }, 400);
    const { api_key, ...settings }: ProviderDetails & { api_key?: string } = JSON.parse(String(init.body));
    const prior = items.find(item => url === path + "/" + item.id);
    const saved: ProviderProfile = { ...settings, id: prior?.id ?? "second", has_key: Boolean(api_key || prior?.has_key) };
    items = [...items.filter(item => item.id !== saved.id).map(item => ({
      ...item, roles: item.roles.filter(role => !settings.roles.includes(role)),
    })), saved];
    return response(saved);
  });
  vi.stubGlobal("fetch", fetch);
  render(<AdminDashboardPage />);
  const toggle = () => user.click(screen.getByRole("button", { name: "AI providers" }));
  return { user, toggle, fetch };
}

const button = (name: string) => screen.getByRole("button", { name });
const field = (name: string) => screen.getByLabelText(name);

describe("administrator provider profiles", () => {
  it("loads on demand with local presets and shows the impact of transferring a role", async () => {
    const { user, toggle, fetch } = setup([home]);
    expect(fetch.mock.calls.some(([url]) => url === path)).toBe(false);
    await toggle();
    expect(await screen.findByLabelText("Provider")).toHaveValue("OLLAMA");
    expect(field("Base URL")).toHaveValue(presets.OLLAMA);
    await user.selectOptions(field("Provider"), "LM_STUDIO");
    expect(field("Base URL")).toHaveValue(presets.LM_STUDIO);
    expect(field("API key")).not.toBeRequired();
    await user.type(field("Profile name"), "Laptop");
    await user.type(field("Model"), "loaded-model");
    await user.click(field("AI DM"));
    await user.click(field("Dialogue"));
    expect(screen.getByText(/AI DM will move from Home/)).toBeVisible();
    await user.click(button("Save provider"));
    const laptop = await screen.findByRole("article", { name: "Laptop" });
    expect(laptop).toHaveTextContent("AI DM");
    expect(screen.getByRole("article", { name: "Home" })).not.toHaveTextContent("AI DM");
    expect(fetch).toHaveBeenCalledWith(path, expect.objectContaining({
      method: "POST", cache: "no-store", body: JSON.stringify({
        name: "Laptop", kind: "LM_STUDIO", base_url: presets.LM_STUDIO, model: "loaded-model",
        roles: ["operator", "dialogue"],
      }),
    }));
    expect(fetch.mock.calls.some(([url]) => url.endsWith("/test"))).toBe(false);
  });

  it("keeps OpenRouter fixed, clears the secret and omits a blank key when editing", async () => {
    const { user, toggle, fetch } = setup();
    await toggle();
    await user.selectOptions(await screen.findByLabelText("Provider"), "OPENROUTER");
    expect(field("Base URL")).toHaveAttribute("readonly");
    expect(field("Base URL")).toHaveValue(presets.OPENROUTER);
    expect(field("API key")).toBeRequired();
    expect(field("API key")).toHaveAttribute("type", "password");
    expect(screen.getByText(/Hosted models may charge/)).toBeVisible();
    await user.type(field("Profile name"), "Cloud");
    await user.type(field("Model"), "org/first");
    await user.type(field("API key"), secret);
    await user.click(field("Character decisions"));
    await user.click(button("Save provider"));
    await screen.findByRole("article", { name: "Cloud" });
    const post = fetch.mock.calls.find(([, init]) => init.method === "POST");
    expect(JSON.parse(String(post?.[1].body))).toMatchObject({ api_key: secret, roles: ["deliberation"] });
    await user.click(button("Edit Cloud"));
    expect(field("API key")).toHaveValue("");
    expect(field("API key")).not.toBeRequired();
    await user.clear(field("Model"));
    await user.type(field("Model"), "org/next");
    await user.click(button("Save provider"));
    expect(await screen.findByText(/org\/next/)).toBeVisible();
    const put = fetch.mock.calls.find(([, init]) => init.method === "PUT");
    expect(put?.[0]).toBe(path + "/second");
    expect(JSON.parse(String(put?.[1].body))).not.toHaveProperty("api_key");
    expect(fetch.mock.calls.some(([url]) => url.includes(secret))).toBe(false);
    expect(document.body.innerHTML).not.toContain(secret);
    expect(JSON.stringify([localStorage, sessionStorage])).not.toContain(secret);
  });

  it("requires a fresh credential for a different hosted endpoint and clears it on request failure", async () => {
    const { user, toggle, fetch } = setup([{ ...home, kind: "CUSTOM", base_url: "https://first.example/chat", has_key: true }],
      { failWrite: true });
    await toggle();
    await user.click(await screen.findByRole("button", { name: "Edit Home" }));
    await user.type(field("API key"), secret);
    await user.clear(field("Base URL"));
    await user.type(field("Base URL"), "https://second.example/chat");
    expect(field("API key")).toHaveValue("");
    expect(field("API key")).toBeRequired();
    await user.type(field("API key"), secret);
    await user.click(button("Save provider"));
    expect(await screen.findByRole("alert")).toHaveTextContent("Unable to save");
    expect(field("API key")).toHaveValue("");
    expect(field("Model")).toHaveValue(home.model);
    expect(document.body.innerHTML).not.toContain(secret);
    await user.clear(field("Base URL"));
    await user.type(field("Base URL"), "https://second.example/chat?key=bad");
    await user.type(field("API key"), secret);
    await user.click(button("Save provider"));
    expect(screen.getByText(/without credentials, query or fragment/)).toBeVisible();
    expect(fetch.mock.calls.filter(([, init]) => init.method === "PUT")).toHaveLength(1);
  });

  it("requires confirmation before a synthetic test or deletion", async () => {
    const { toggle, user, fetch } = setup([home]);
    await toggle();
    await user.click(await screen.findByRole("button", { name: "Test Home" }));
    expect(screen.getByText(/cost credits/)).toBeVisible();
    expect(fetch.mock.calls.some(([url]) => url.endsWith("/test"))).toBe(false);
    await user.click(button("Send test request"));
    expect(await screen.findByText("Connection test passed.")).toBeVisible();
    expect(fetch).toHaveBeenCalledWith(path + "/first/test", expect.objectContaining({ method: "POST", body: "{}" }));
    await user.click(button("Delete Home"));
    await user.click(within(screen.getByRole("article", { name: "Home" })).getByText("Cancel"));
    expect(fetch.mock.calls.some(([, init]) => init.method === "DELETE")).toBe(false);
    await user.click(button("Delete Home"));
    await user.click(button("Confirm deletion"));
    expect(await screen.findByText("Provider deleted.")).toBeVisible();
    expect(fetch).toHaveBeenCalledWith(path + "/first", expect.objectContaining({ method: "DELETE" }));
    expect(screen.queryByRole("article", { name: "Home" })).not.toBeInTheDocument();
  });

  it("withholds the editor when the server has disabled settings", async () => {
    const { toggle } = setup([], { enabled: false });
    await toggle();
    expect(await screen.findByText(/Provider settings are disabled/)).toBeVisible();
    expect(screen.queryByLabelText("API key")).not.toBeInTheDocument();
  });

  it("shows a safe retry path when access fails", async () => {
    const { toggle } = setup([], { failRead: true });
    await toggle();
    expect(await screen.findByRole("alert")).not.toHaveTextContent(secret);
    expect(button("Retry")).toBeEnabled();
    expect(screen.queryByLabelText("API key")).not.toBeInTheDocument();
  });
});
