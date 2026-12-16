import { ChevronRight, Flame, Pause, Play } from "lucide-react";
import { useEffect, useState } from "react";
import { Status } from "../../components/ui/Primitives";
import { useAsyncResource } from "../../core/hooks/useAsyncResource";
import {
  collectKey, controlLantern, getLantern, loadProviders,
  type LanternAction, type LanternState,
} from "./api";
import "./lantern.css";
import { LanternBoard } from "./LanternBoard";

const company = ["DM", "Nera", "Torren", "Lark", "Serev", "Cinder", "Vesper"];
const router = "openrouter:";
const mixed: Record<string,string> = {
  "Nera": "deepseek/deepseek-v4-flash",
  "Torren": "z-ai/glm-5.3-flash",
  "Lark": "qwen/qwen3-30b-a3b-instruct-2507",
  "Serev": "nvidia/nemotron-3-nano-30b-a3b",
  "Cinder": "openai/gpt-oss-20b",
  "Vesper": "meta/muse-ember-1.1:free"
};

export function Lantern() {
  const profiles = useAsyncResource(loadProviders, []);
  const [choices, setChoices] = useState<Record<string,string>>({});
  const [custom, setCustom] = useState<Record<string,string>>({});
  const [free, setFree] = useState(false);
  const [table, setTable] = useState<LanternState>();
  const [busy, setBusy] = useState(false);
  const [fault, setFault] = useState("");
  const [offline, setOffline] = useState("");
  const [grant, setGrant] = useState<{ name: string; token: string }>();
  const env = table?.environment;
  const selected = (name: string) => choices[name] ?? (name === "DM" ? env?.dm : env?.player) ?? "rules";
  const models = Object.fromEntries(company.map(name => [
    name, selected(name) === "custom" ? router + (custom[name] ?? "").trim() : selected(name),
  ]));
  const routerModels = [...new Set([env?.dm, env?.player, ...Object.values(mixed).map(id => router + id)]
    .filter((value): value is string => !!value?.startsWith(router)))];
  const invalid = company.some(name => selected(name) === "custom" &&
    !/^[a-z\d][a-z\d._-]*\/[a-z\d][a-z\d._-]*(?::[a-z\d_-]+)?$/i.test((custom[name] ?? "").trim()));

  useEffect(() => {
    if (busy) return;
    const abort = new AbortController();
    let timer: number;
    async function poll() {
      try {
        const state = await getLantern(abort.signal);
        if (abort.signal.aborted) return;
        setTable(state);
        setOffline("");
        if (!state.enabled) return;
      } catch (error) {
        if (abort.signal.aborted) return;
        setOffline(error instanceof Error ? error.message : "Lost connection");
      }
      timer = window.setTimeout(poll, 2000);
    }
    void poll();
    return () => { abort.abort(); window.clearTimeout(timer); };
  }, [busy]);

  async function control(action: LanternAction | "claim", name = "") {
    if (action === "retire" && !window.confirm(
      "Pause this game and permanently release the director’s seat keys? World history stays available. This director cannot resume it.",
    )) return;
    setBusy(true);
    setFault("");
    try {
      if (action === "claim") {
        const result = await collectKey(table!.id!, name);
        setGrant({ name, token: result.token });
      } else {
        setTable(await controlLantern(action, table?.id, action === "new" ? models : undefined,
          free, table?.session, action === "restore" ? name : undefined));
      }
    } catch (error) {
      setFault(error instanceof Error ? error.message : "Could not update the table");
    } finally {
      setBusy(false);
    }
  }

  const phase = table?.phase;
  const setup = !phase || phase === "Completed" || phase === "Retired";
  const ready = phase === "Ready";
  const preparing = phase === "Preparing";
  const modelName = (key: string) => key === "rules" ? "Rules" : key === "peer" ?
    "Independent A2A" : key === "env:ollama" ? "Ollama · " + env?.local :
    key.startsWith(router) ? "OpenRouter · " + key.slice(router.length) :
    profiles.data?.items.find(p => p.id === key)?.model || "Saved profile";
  return <section aria-label="The Last Lantern" className="panel lantern">
    <div className="lantern-bar">
      <h2><Flame size={22} aria-hidden /> The Last Lantern</h2>
      {phase && <Status value={phase} />}
      {table?.session && <span>Session {table.chapter ?? 1}</span>}
      {table?.seconds != null && <span>World time · {table.seconds}s</span>}
    </div>
    {offline && <p role="alert">Updates interrupted. Retrying. {offline}</p>}
    {fault && <p role="alert">{fault}</p>}
    {!table && !offline && <p role="status">Checking the director…</p>}
    {table && !table.enabled && <p>Start the local stack with <code>python scripts/manage.py start --lantern</code> and refresh this page.</p>}
    {table?.enabled && <>
      {phase && <p role="status">{table.running ? "Running" : setup ? "Stopped" : "At rest"} · {table.status}</p>}
      {table.running && table.pause_at && <p>Automatic pause at <time dateTime={table.pause_at}>
        {new Date(table.pause_at).toLocaleTimeString()}</time></p>}
      {Object.entries(table.errors ?? {}).map(([name, message]) =>
        <p role="alert" key={name}>{name} · {message}</p>)}
      {phase === "Completed" && table.session && <fieldset className="lantern-bar" disabled={busy || !!offline || table.running}>
        <button className="button primary" onClick={() => control("continue")}>
          <Play size={15}/>Continue adventure</button>
        <span>Start the next session here with the same party, world and memories. Hosted models can spend credits.</span>
      </fieldset>}
      {!setup && <fieldset className="lantern-bar" disabled={busy || !!offline || !!grant}>
        {table.running ? !preparing && !ready && <button className="button" onClick={() => control("pause")}>
          <Pause size={15}/>Pause game</button> : <>
          {preparing ? <button className="button" onClick={() => control("prepare")}>Retry preparation</button> :
            <button className="button primary" disabled={!!table.pending.length} onClick={() => control("start")}>
              <Play size={15}/>{ready ? "Start game" : "Resume game"}</button>}
          {phase === "Explore" && <>
            {!table.shipment_started && <>
              <button className="button" aria-describedby="shipment-help" onClick={() => control("shipment")}>Play The Missing Shipment</button>
              <span id="shipment-help">Ends this session and starts a new one at the hearth with the same six. Plays up to three hours. Hosted models can spend credits.</span>
            </>}
            <button className="button" onClick={() => control("hour")}>Play for one hour</button>
            <button className="button" onClick={() => control("rally")}>Call the causeway meeting</button>
          </>}
          {table.pending.map(name => <button key={name} className="button"
            onClick={() => control("claim", name)}>Reveal {name} key once</button>)}
          <button className="button" onClick={() => control("retire")}>Retire director</button>
        </>}
      </fieldset>}
      {grant && <div className="lantern-grant">
        <label>Private key for {grant.name} · Copy once and share only with that agent.
          <input readOnly autoComplete="off" spellCheck={false} value={grant.token}
            onFocus={e => e.currentTarget.select()} /></label>
        <button className="button" onClick={() => setGrant(undefined)}>I saved the key</button>
      </div>}
      {ready && Object.values(table.models ?? {}).includes("peer") &&
        <p>Connect visiting agents to the host’s <code>/a2a</code> endpoint. They must play their own turns, meet at East Causeway and walk back to Last Lantern Hearth.</p>}
      {phase && table.id && table.sites && <LanternBoard key={table.session ?? table.id} table={table} offline={offline} />}
      {table.previous_sheet && <details><summary>Previous session sheet</summary>
        <pre>{table.previous_sheet}</pre>
      </details>}
      {!!table.archives?.length && <details><summary>Saved tables</summary>
        <p>Pause before switching. Loading a save leaves the director at rest.</p>
        {table.archives.map(save => <div key={save.id} className="lantern-bar">
          <span>{new Date(save.created).toLocaleString()} · {save.phase} · {save.entries} entries</span>
          {save.saved ? <button className="button"
            disabled={busy || !!offline || table.running || ready || preparing || !!grant}
            onClick={() => control("restore", save.id)}>Load table</button> : <span>Replay only</span>}
        </div>)}
      </details>}
      {phase && <details className="lantern-models"><summary>Company · controllers and last decisions</summary>
        <div>
          <h3>Company</h3>
          {Object.entries(table.models ?? {}).sort(([a], [b]) => company.indexOf(a)-company.indexOf(b)).map(([name, model]) => {
            const hero = table.roster?.find(p => p.name === name);
            const last = table.audit?.[name];
            return <div key={name} className="lantern-seat"><div><strong>{name}</strong> {hero && <span>{hero.hp} HP · ({hero.x}, {hero.y})</span>}</div>
              <small>{modelName(model)}</small>
              {last && <div><small>Last decision · {last.runtime === "LOCAL_LLM" ? "Local" : "Hosted"} · {last.model}{last.fallback && " · Backup"}</small></div>}
            </div>;
          })}
        </div>
      </details>}
      {phase === "Completed" && table.sheet && <details><summary>Session sheet</summary>
        <pre>{table.sheet}</pre>
        <a download="last-lantern.txt" href={"data:text/plain;charset=utf-8," + encodeURIComponent(table.sheet)}>Download sheet</a>
      </details>}
      {setup && <fieldset disabled={busy || !!offline}>
        <h3>{phase ? "Prepare another table" : "Six travellers · one night in the harbor"}</h3>
        <p>Rules use built-in choices and spend no credits. Pick saved AI providers for live decisions, or let visiting agents bring their own models. Remote providers may charge per turn.</p>
        {env?.router && <p>OpenRouter uses the key on this computer.
          {env.local && <> If unavailable, the director switches to Ollama · {env.local}.</>}</p>}
        <div className="lantern-bar">
          <button className="button" onClick={() => setChoices({})}>Use defaults</button>
          {env?.router && <button className="button" onClick={() => {
            const updated = {...choices};
            for (const [name,id] of Object.entries(mixed)) {
              if (selected(name) !== "peer") updated[name] = router + id;
            }
            setChoices(updated);
          }}>Use six different models</button>}
          <button className="button" onClick={() => setChoices(Object.fromEntries(
            company.map(name => [name, "rules"]),
          ))}>Rules for everyone</button>
        </div>
        {profiles.error && <p role="alert">{profiles.error}</p>}
        <div className="lantern-picks">
          {company.map(name => <div key={name}><label>{name}
            <select aria-label={name} value={selected(name)} onChange={e => setChoices({...choices, [name]: e.target.value})}>
              <option value="rules">Rules · no model</option>
              {name !== "DM" && <option value="peer">Independent A2A</option>}
              {env?.router && <optgroup label="OpenRouter · installation key">
                {routerModels.map(id => <option key={id} value={id}>{id.slice(router.length)}</option>)}
                <option value="custom">Other OpenRouter model…</option>
              </optgroup>}
              {env?.local && <option value="env:ollama">Ollama · {env.local}</option>}
              {profiles.data?.items.map(p => <option key={p.id} value={p.id}>{p.name} · {p.model}</option>)}
            </select></label>
            {selected(name) === "custom" && <label>OpenRouter model for {name}
              <input maxLength={120} placeholder="provider/model" autoComplete="off" value={custom[name] ?? ""}
                onChange={e => setCustom({...custom,[name]: e.target.value})} /></label>}
          </div>)}
        </div>
        <div className="lantern-bar">
          <button className="button" onClick={profiles.reload}>Refresh providers</button>
          <label><input type="checkbox" checked={free} onChange={e => setFree(e.target.checked)}/> Explore until I call the meeting</label>
          <button className="button primary" disabled={invalid} onClick={() => control("new")}>Prepare six players <ChevronRight size={15}/></button>
        </div>
        {invalid && <p role="alert">Enter each custom model as provider/model.</p>}
        <p>{free ? "Pause during exploration to call the causeway meeting." :
          "Guided outing from Mira’s inn to East Causeway and back. The director checks all six arrivals before closing."}</p>
      </fieldset>}
    </>}
  </section>;
}
