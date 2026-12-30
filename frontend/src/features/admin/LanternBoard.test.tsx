import { act, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { LanternBoard } from "./LanternBoard";
import { type LanternState, replayLantern, searchLantern } from "./api";

vi.mock("./api",()=>({replayLantern:vi.fn(),searchLantern:vi.fn()}));
const opening=[{name:"Nera",hp:12,x:-1,y:-1}];
const line={id:55,name:"Mira",text:"A broken circle",at:"2026-12-15T15:00:00Z",kind:"tabletop.dialogue.speak"};
const table:LanternState={id:"demo",phase:"Explore",enabled:true,running:true,pending:[],sites:{Inn:[0,0]},
  roster:[{...opening[0],x:4}],feed:[line],entries:25,memory:{recent:13,
    notes:[{first:1,last:12,phase:"Explore",counts:"5 steps",highlights:["#4 Nera arrived"]}]}};

describe("Last Lantern board",()=>{
  it("reveals only new accepted lines once and preserves their own listeners across polls",()=>{
    vi.useFakeTimers();
    try {
      const live={...table,speech_turns:true};
      const view=render(<LanternBoard table={live} offline=""/>);
      const bubble=()=>screen.getByLabelText("Map dialogue");
      expect(bubble().querySelector(".harbor-words")).toBeNull();
      const one={...line,id:56,heardBy:["Nera"]};
      const two={...line,id:57,heardBy:["Torren"]};
      const feed=[one,two,...[58,59,60,61].map(id=>({...line,id,kind:"move"}))];
      view.rerender(<LanternBoard table={{...live,feed}} offline=""/>);
      const words=bubble().querySelector(".harbor-words");
      expect(words?.childElementCount).toBe(3);
      expect(bubble()).toHaveTextContent("Heard by Nera");
      act(()=>vi.advanceTimersByTime(700));
      view.rerender(<LanternBoard table={{...live,feed:feed.map(e=>({...e}))}} offline=""/>);
      expect(bubble().querySelector(".harbor-words")).toBe(words);
      act(()=>vi.advanceTimersByTime(501));
      expect(bubble()).toHaveTextContent("Heard by Torren");
      expect(bubble().querySelector(".harbor-words")).not.toBe(words);
      view.rerender(<LanternBoard table={{...live,session:"another",feed:[two]}} offline=""/>);
      expect(bubble().querySelector(".harbor-words")).toBeNull();
    } finally { vi.useRealTimers(); }
  });
  it("keeps replay instant and drops the live presentation on view change",async()=>{
    const user=userEvent.setup();
    const live={...table,speech_turns:true};
    vi.mocked(replayLantern).mockResolvedValue({id:"demo",total:1,opening,sites:{Inn:[0,0]},
      events:[{...line,n:1,phase:"Hearth",roster:opening}]});
    const view=render(<LanternBoard table={live} offline=""/>);
    view.rerender(<LanternBoard table={{...live,feed:[{...line,id:56}]}} offline=""/>);
    expect(screen.getByLabelText("Map dialogue").querySelector(".harbor-words")).toBeTruthy();
    await user.click(screen.getByRole("button",{name:"Replay"}));
    await user.click(await screen.findByRole("button",{name:"Play replay"}));
    const bubble=await screen.findByLabelText("Map dialogue");
    expect(bubble).toHaveTextContent(line.text);
    expect(bubble.querySelector(".harbor-words")).toBeNull();
  });
  it("uses just the original direct audience in live and replay chat",async()=>{
    const user=userEvent.setup();
    const spoken={...line,heardBy:["Nera"]};
    vi.mocked(replayLantern).mockResolvedValue({id:"demo",total:25,opening,sites:{Inn:[0,0]},
      events:[{...spoken,n:25,phase:"Hearth",roster:opening}]});
    const view=render(<LanternBoard table={{...table,feed:[spoken]}} offline=""/>);
    const bubble=()=>screen.getByLabelText("Map dialogue");
    expect(bubble()).toHaveTextContent("Heard by Nera");
    await user.click(screen.getByRole("button",{name:"Chat map"}));
    expect(screen.queryByLabelText("Map dialogue")).toBeNull();
    await user.click(screen.getByRole("button",{name:"Replay remark 55"}));
    expect(await screen.findByLabelText("Map dialogue")).toHaveTextContent("Heard by Nera");
    view.rerender(<LanternBoard table={{...table,feed:[{...spoken,heardBy:[]}]}} offline=""/>);
    expect(bubble()).toHaveTextContent("Heard by Nera");
    await user.click(screen.getByRole("button",{name:"Live"}));
    expect(bubble()).toHaveTextContent("No confirmed direct listeners");
    view.rerender(<LanternBoard table={table} offline=""/>);
    expect(bubble()).toHaveTextContent("Listener data unavailable");
  });
  it("preserves replay position when live data advances and returns to the actual roster",async()=>{
    const user=userEvent.setup();
    vi.mocked(replayLantern).mockResolvedValue({id:"demo",total:25,opening,sites:{Inn:[0,0]},
      events:[{...line,n:1,phase:"Hearth",roster:opening}]});
    const view=render(<LanternBoard table={table} offline=""/>);
    const roster=()=>screen.getByRole("group",{name:"Company roster"});
    expect(roster()).toHaveTextContent("(4, -1)");
    await user.click(screen.getByRole("button",{name:"Replay"}));
    expect(await screen.findByText(/12 HP · \(-1, -1\)/)).toBeVisible();
    view.rerender(<LanternBoard table={{...table,roster:[{...opening[0],x:5}]}} offline=""/>);
    expect(roster()).toHaveTextContent("(-1, -1)");
    await user.click(screen.getByRole("button",{name:"Live"}));
    expect(roster()).toHaveTextContent("(5, -1)");
    expect(screen.queryByRole("slider")).toBeNull();
  });
  it("separates summaries from transcript matches and keeps a live roster while searching",async()=>{
    const user=userEvent.setup();
    vi.mocked(searchLantern).mockResolvedValue({items:[{...line,n:1,phase:"Hearth"}],more:false});
    render(<LanternBoard table={table} offline=""/>);
    await user.click(screen.getByRole("button",{name:"Context"}));
    expect(screen.getByText("#4 Nera arrived")).toBeVisible();
    await user.click(screen.getByRole("button",{name:"Ledger"}));
    await user.type(screen.getByLabelText("Search transcript"),"Mira");
    const results=await screen.findByRole("list",{name:"Transcript results"});
    expect(within(results).getByText("A broken circle")).toBeVisible();
    expect(searchLantern).toHaveBeenCalledWith("demo","Mira",0,expect.any(AbortSignal));
    expect(screen.getByRole("group",{name:"Company roster"})).toHaveTextContent("(4, -1)");
  });
});
