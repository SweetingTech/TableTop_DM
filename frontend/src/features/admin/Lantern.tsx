import { ChevronRight, Flame, Pause, Play } from "lucide-react";
import { useEffect, useState } from "react";
import { Status } from "../../components/ui/Primitives";
import { useAsyncResource } from "../../core/hooks/useAsyncResource";
import {
  collectKey, controlLantern, getLantern, loadProviders,
  type LanternAction, type LanternState,
} from "./api";
import "./lantern.css";

const company = ["DM", "Nera", "Torren", "Lark", "Serev", "Cinder", "Vesper"];

export function Lantern() {
  const profiles = useAsyncResource(loadProviders, []);
  const [models, setModels] = useState<Record<string,string>>(
    () => Object.fromEntries(company.map(name => [name, "rules"])),
  );
  const [free, setFree] = useState(false);
  const [table, setTable] = useState<LanternState>();
  const [busy, setBusy] = useState(false);
  const [fault, setFault] = useState("");
  const [offline, setOffline] = useState("");
  const [grant, setGrant] = useState<{ name: string; token: string }>();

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
        setTable(await controlLantern(action, table?.id, action === "new" ? models : undefined, free));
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
    "Independent A2A" : profiles.data?.items.find(p => p.id === key)?.model || "Saved profile";
  return <section aria-label="The Last Lantern" className="panel lantern">
    <div className="lantern-bar">
      <h2><Flame size={22} aria-hidden /> The Last Lantern</h2>
      {phase && <Status value={phase} />}
      {table?.seconds != null && <span>World time · {table.seconds}s</span>}
    </div>
    {offline && <p role="alert">Updates interrupted. Retrying. {offline}</p>}
    {fault && <p role="alert">{fault}</p>}
    {!table && !offline && <p role="status">Checking the director…</p>}
    {table && !table.enabled && <p>Start the local stack with <code>python scripts/manage.py start --lantern</code> and refresh this page.</p>}
    {table?.enabled && <>
      {phase && <p role="status">{table.running ? "Running" : setup ? "Stopped" : "At rest"} · {table.status}</p>}
      {Object.entries(table.errors ?? {}).map(([name, message]) =>
        <p role="alert" key={name}>{name} · {message}</p>)}
      {!setup && <fieldset className="lantern-bar" disabled={busy || !!offline || !!grant}>
        {table.running ? !preparing && !ready && <button className="button" onClick={() => control("pause")}>
          <Pause size={15}/>Pause game</button> : <>
          {preparing ? <button className="button" onClick={() => control("prepare")}>Retry preparation</button> :
            <button className="button primary" disabled={!!table.pending.length} onClick={() => control("start")}>
              <Play size={15}/>{ready ? "Start game" : "Resume game"}</button>}
          {phase === "Explore" && <button className="button" onClick={() => control("rally")}>Call the causeway meeting</button>}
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
      {phase && <div className="lantern-stage">
        <div>
          <h3>Company</h3>
          {Object.entries(table.models ?? {}).sort(([a], [b]) => company.indexOf(a)-company.indexOf(b)).map(([name, model]) => {
            const hero = table.roster?.find(p => p.name === name);
            return <div key={name} className="lantern-seat"><div><strong>{name}</strong> {hero && <span>{hero.hp} HP · ({hero.x}, {hero.y})</span>}</div>
              <small>{modelName(model)}</small></div>;
          })}
        </div>
        <div>
          <h3>Session feed · newest first</h3>
          {table.feed?.length ? <ol className="lantern-feed" aria-label="Session feed" tabIndex={0}>
            {[...table.feed].reverse().map(line => <li key={line.id}>
              <time dateTime={line.at}>{new Date(line.at).toLocaleTimeString()}</time>
              <div><strong>{line.name}</strong> {line.text}</div>
            </li>)}
          </ol> : <p>Committed actions and public speech will appear here.</p>}
        </div>
      </div>}
      {phase === "Completed" && table.sheet && <details><summary>Session sheet</summary>
        <pre>{table.sheet}</pre>
        <a download="last-lantern.txt" href={"data:text/plain;charset=utf-8," + encodeURIComponent(table.sheet)}>Download sheet</a>
      </details>}
      {setup && <fieldset disabled={busy || !!offline}>
        <h3>{phase ? "Prepare another table" : "Six travellers · one night in the harbor"}</h3>
        <p>Rules use built-in choices and spend no credits. Pick saved AI providers for live decisions, or let visiting agents bring their own models. Remote providers may charge per turn.</p>
        {profiles.error && <p role="alert">{profiles.error}</p>}
        <div className="lantern-picks">
          {company.map(name => <label key={name}>{name}
            <select value={models[name]} onChange={e => setModels({...models, [name]: e.target.value})}>
              <option value="rules">Rules · no model</option>
              {name !== "DM" && <option value="peer">Independent A2A</option>}
              {profiles.data?.items.map(p => <option key={p.id} value={p.id}>{p.name} · {p.model}</option>)}
            </select></label>)}
        </div>
        <div className="lantern-bar">
          <button className="button" onClick={profiles.reload}>Refresh providers</button>
          <label><input type="checkbox" checked={free} onChange={e => setFree(e.target.checked)}/> Explore until I call the meeting</label>
          <button className="button primary" onClick={() => control("new")}>Prepare six players <ChevronRight size={15}/></button>
        </div>
        <p>{free ? "Pause during exploration to call the causeway meeting." :
          "Guided outing from Mira’s inn to East Causeway and back. The director checks all six arrivals before closing."}</p>
      </fieldset>}
    </>}
  </section>;
}
