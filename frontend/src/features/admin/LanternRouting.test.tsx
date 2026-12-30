import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { Lantern } from "./Lantern";
import { controlLantern, getLantern, loadProviders, type LanternState } from "./api";

vi.mock("./api", () => ({ getLantern: vi.fn(), loadProviders: vi.fn(), controlLantern: vi.fn() }));
vi.mock("./LanternBoard", () => ({ LanternBoard: () => null }));

const base: LanternState = {
  enabled: true, running: false, pending: [],
  environment: { router: true, local: "gemma3:4b", dm: "openrouter:test/dm", player: "openrouter:test/base" },
};
const qwen = "openrouter:qwen/qwen3-30b-a3b-instruct-2507";
const glm = "openrouter:z-ai/glm-5.3-flash";
const gemini = "openrouter:google/gemini-2.5-flash-lite";

describe("Last Lantern model routes", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(getLantern).mockResolvedValue(base);
    vi.mocked(controlLantern).mockResolvedValue(base);
    vi.mocked(loadProviders).mockResolvedValue({ enabled:true, items:[],
      presets:{ OLLAMA:"", LM_STUDIO:"", OPENROUTER:"" } });
  });

  it("offers an independent escort outing on a fresh table", async () => {
    const user = userEvent.setup();
    vi.mocked(getLantern).mockResolvedValue({...base, id:"fresh", phase:"Ready"});
    render(<Lantern/>);
    await user.click(await screen.findByRole("button", {name:"Play the princess escort"}));
    await waitFor(() => expect(vi.mocked(controlLantern).mock.calls[0][0]).toBe("escort"));
  });

  it("sets distinct backups and leaves independent and local seats out", async () => {
    const user = userEvent.setup();
    render(<Lantern/>);
    await user.selectOptions(await screen.findByLabelText("Cinder"),"peer");
    await user.click(screen.getByText("Use six different models"));
    await user.selectOptions(screen.getByLabelText("Vesper"),"env:ollama");
    await user.click(screen.getByText(/Secondary models · 5 selected/));
    expect(screen.getByLabelText("Lark secondary")).toHaveValue(glm);
    expect(screen.queryByLabelText("Cinder secondary")).toBeNull();
    await user.selectOptions(screen.getByLabelText("Nera secondary"),"");
    await user.click(screen.getByText("Prepare six players"));
    await waitFor(() => expect(controlLantern).toHaveBeenCalled());
    const request = vi.mocked(controlLantern).mock.calls[0];
    expect(request[2]).toMatchObject({
      Cinder:"peer",Vesper:"env:ollama",Lark:qwen,Serev:"openrouter:tencent/hy4.1-flash"
    });
    expect(request[6]).toEqual({DM:qwen,Lark:glm,Torren:qwen,Serev:gemini});
  });

  it("offers LM Studio first for recovery and keeps explicit Ollama and mixed routes distinct", async () => {
    const user = userEvent.setup();
    vi.mocked(getLantern).mockResolvedValue({...base, environment:{...base.environment!,studio:"muse-glimmer"}});
    render(<Lantern/>);
    await user.click(await screen.findByText("Use six different models"));
    expect(screen.getByLabelText("Cinder")).toHaveValue(gemini);
    expect(screen.getByText(/LM Studio · muse-glimmer is last/)).toBeVisible();
    await user.selectOptions(screen.getByLabelText("Vesper"),"env:lmstudio");
    await user.selectOptions(screen.getByLabelText("Torren"),"env:ollama");
    await user.click(screen.getByText("Prepare six players"));
    await waitFor(() => expect(controlLantern).toHaveBeenCalled());
    const request = vi.mocked(controlLantern).mock.calls[0];
    expect(request[2]).toMatchObject({Cinder:gemini,Torren:"env:ollama",Vesper:"env:lmstudio"});
    expect(request[6]).toEqual({DM:qwen,Nera:qwen,Lark:glm,Serev:gemini,Cinder:qwen});
  });

  it("shows failure counts and edits only a paused table without starting it", async () => {
    const user = userEvent.setup();
    const state: LanternState = {...base, id:"table", session:"original", phase:"Explore",
      models:{DM:glm,Nera:"peer"}, secondary:{DM:qwen},
      model_health:{DM:{[glm]:{model:"GLM",attempts:6,failures:2,retry_at:0,reasons:{"Access restricted":2}}}}};
    vi.mocked(getLantern).mockResolvedValue(state);
    vi.mocked(controlLantern).mockResolvedValue(state);
    render(<Lantern/>);
    await user.click(await screen.findByText(/Company · controllers/));
    expect(screen.getByText(/2 failed of 6.*Access restricted × 2/)).toBeVisible();
    await user.click(screen.getByText("Change models"));
    expect(screen.getByLabelText("Nera")).toBeDisabled();
    await user.click(screen.getByText(/Secondary models · 1 selected/));
    await user.selectOptions(screen.getByLabelText("DM secondary"),"custom");
    await user.type(screen.getByLabelText("Secondary model for DM"),"test/alternate");
    await user.click(screen.getByText("Save models"));
    expect(controlLantern).toHaveBeenCalledWith("routes","table",expect.objectContaining({Nera:"peer"}),
      false,"original",undefined,{DM:"openrouter:test/alternate"});
    expect(controlLantern).toHaveBeenCalledTimes(1);
  });
});
