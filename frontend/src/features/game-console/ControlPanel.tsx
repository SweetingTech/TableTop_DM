import { useCallback, useEffect, useRef, useState } from "react";
import { Panel } from "../../components/ui/Primitives";
import { listCharacters, listGames } from "../player/api";
import { connectAgent } from "./api";
import { handoffController, loadCharacterRecap, loadController, loadStandInProfile, renewControllerPresence,
  type CharacterRecap, type ControllerScope, type ControllerState, type ControlMode, type StandInProfile } from "./api";

const disconnectOptions = [15, 60, 300];
type RecapRead = { key: string } & (
  { status: "loading" } | { status: "failed"; message: string } |
  { status: "ready"; data: CharacterRecap }
);
type ProfileRead = { key: string; data: StandInProfile | null };

export default function ControlPanel({ scope, onModeChange, onProgress }: {
  scope: ControllerScope;
  onModeChange: (mode: ControlMode | "UNAVAILABLE", epoch?: number) => void;
  onProgress: (step: number) => void;
}) {
  const [control, setControl] = useState<ControllerState | null>(null);
  const [loaded, setLoaded] = useState(false);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [origin, setOrigin] = useState("");
  const [tables, setTables] = useState<{ id: string; name: string }[] | null>(null);
  const [tableId, setTableId] = useState("");
  const [grant, setGrant] = useState<{ token: string; epoch: number } | null>(null);
  const [agentError, setAgentError] = useState("");
  const [copied, setCopied] = useState(false);
  const [recap, setRecap] = useState<RecapRead | null>(null);
  const [profile, setProfile] = useState<ProfileRead | null>(null);
  const [limitText, setLimitText] = useState("20");
  const limit = Number(limitText);
  const [revision, setRevision] = useState(0);
  const initializedLimit = useRef(false);
  const actionGeneration = useRef(0);
  const retry = useRef<{
    mode: ControlMode; epoch: number; limit: number; key: string; timeout?: number | null;
  } | null>(null);
  const recapRequest = useRef<AbortController | null>(null);
  const returnEpoch = useRef<{ key: string; epoch: number } | null>(null);
  const { world, branch, run, entity } = scope;
  const recapKey = `${world}/${branch}/${run}/${entity}`;

  useEffect(() => () => recapRequest.current?.abort(), [world, branch, run, entity]);

  const reviewRecap = useCallback(async () => {
    recapRequest.current?.abort();
    const controller = new AbortController();
    recapRequest.current = controller;
    setRecap({ key: recapKey, status: "loading" });
    try {
      const data = await loadCharacterRecap({ world, branch, run, entity }, controller.signal);
      if (!controller.signal.aborted) setRecap({ key: recapKey, status: "ready", data });
    } catch (failure) {
      if (!controller.signal.aborted) setRecap({ key: recapKey, status: "failed",
        message: failure instanceof Error ? failure.message : "Could not read character recap." });
    }
  }, [world, branch, run, entity, recapKey]);

  useEffect(() => {
    const controller = new AbortController();
    loadStandInProfile({ world, branch, run, entity }, controller.signal).then(
      data => { if (!controller.signal.aborted) setProfile({ key: recapKey, data }); },
      () => { if (!controller.signal.aborted) setProfile({ key: recapKey, data: null }); },
    );
    return () => controller.abort();
  }, [world, branch, run, entity, recapKey, revision]);

  useEffect(() => {
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout> | undefined;
    let active = true;
    let nextPresenceAt = 0;
    let presenceEpoch: number | undefined;
    const read = async () => {
      try {
        const result = await loadController({ world, branch, run, entity }, controller.signal);
        if (!active) return;
        const current = result.control;
        setOrigin(result.a2a_origin ?? "");
        setGrant(old => old && current?.driver === "A2A" && current.epoch === old.epoch &&
          current.mode === "AUTONOMOUS" ? old : null);
        if (!initializedLimit.current) {
          setLimitText(String(current?.max_steps ?? 20));
          initializedLimit.current = true;
        }
        setControl(current); setLoaded(true); setError("");
        onModeChange(current?.mode ?? "HUMAN", current?.epoch);
        onProgress(current?.step ?? 0);
        const returned = returnEpoch.current;
        if (returned?.key === recapKey && current && current.epoch >= returned.epoch) {
          returnEpoch.current = null;
          if (current.mode === "HUMAN") void reviewRecap();
        }
        if (current?.mode === "HUMAN" && current.disconnect_after_seconds &&
          (presenceEpoch !== current.epoch || Date.now() >= nextPresenceAt)) {
          await renewControllerPresence({ world, branch, run, entity }, current.epoch, controller.signal);
          presenceEpoch = current.epoch;
          nextPresenceAt = Date.now() + 5000;
        }
      } catch (failure) {
        if (!active) return;
        setError(failure instanceof Error ? failure.message : "Could not read character control.");
        onModeChange("UNAVAILABLE");
      } finally {
        if (active) timer = setTimeout(read, 1000);
      }
    };
    void read();
    return () => { active = false; actionGeneration.current += 1; controller.abort(); clearTimeout(timer); };
  }, [world, branch, run, entity, recapKey, revision, onModeChange, onProgress, reviewRecap]);

  async function change(mode: ControlMode, timeout?: number | null) {
    setGrant(null);
    setTables(null);
    setAgentError("");
    const generation = actionGeneration.current;
    const epoch = control?.epoch ?? 0;
    const pending = retry.current;
    const operation = pending && pending.mode === mode && pending.epoch === epoch &&
      pending.limit === limit && pending.timeout === timeout
      ? pending : { mode, epoch, limit, key: crypto.randomUUID(), timeout };
    retry.current = operation;
    setBusy(true); setError("");
    try {
      const steps = validLimit ? limit : control?.max_steps ?? 20;
      const result = await handoffController({ world, branch, run, entity }, mode, epoch, steps, operation.key, timeout);
      if (generation !== actionGeneration.current) return;
      if (mode === "HUMAN" && control && control.mode !== "HUMAN") {
        returnEpoch.current = { key: recapKey, epoch: result.state.epoch };
      }
      retry.current = null;
      setRevision((value) => value + 1);
    } catch (failure) {
      if (generation !== actionGeneration.current) return;
      setError(failure instanceof Error ? failure.message : "Handoff failed; reload control and retry.");
    } finally {
      if (generation === actionGeneration.current) setBusy(false);
    }
  }

  async function prepareAgent() {
    const generation = actionGeneration.current;
    setBusy(true); setAgentError("");
    try {
      const [games, cards] = await Promise.all([listGames(), listCharacters()]);
      if (generation !== actionGeneration.current) return;
      const card = cards.find(row => row.entity_id === entity && row.world_id === world);
      const options = games.filter(game => card && game.world_id === world &&
        game.members.some(row => row.character_id === card.character_id && row.membership_role === "PLAYER"))
        .map(game => ({ id: game.game_id, name: game.name }));
      setTables(options);
      setTableId(options[0]?.id ?? "");
    } catch {
      if (generation === actionGeneration.current) setAgentError("Could not load your game assignments. Try again.");
    } finally {
      if (generation === actionGeneration.current) setBusy(false);
    }
  }

  async function delegate() {
    const generation = actionGeneration.current;
    setBusy(true); setAgentError(""); setCopied(false);
    try {
      const result = await connectAgent(scope, tableId, control?.epoch ?? 0, limit);
      if (generation !== actionGeneration.current) return;
      setGrant(result); setTables(null); setRevision(value => value + 1);
    } catch {
      if (generation === actionGeneration.current) {
        setAgentError("Could not issue a key. Check the assignment and current control. Take control to revoke a lost key.");
        setRevision(value => value + 1);
      }
    } finally {
      if (generation === actionGeneration.current) setBusy(false);
    }
  }

  const mode = control?.mode ?? "HUMAN";
  const timeout = control?.disconnect_after_seconds ?? 0;
  const validLimit = Number.isInteger(limit) && limit >= 1 && limit <= 1000;
  const activeRecap = recap?.key === recapKey ? recap : null;
  const activeProfile = profile?.key === recapKey ? profile : null;
  const delegated = control?.driver === "A2A" && mode === "AUTONOMOUS";
  return <Panel title="Character control" meta={<span role="status">{loaded ? mode === "HUMAN" ? "You are playing" : delegated ? "A2A agent assigned" : mode === "AUTONOMOUS" ? "Character is acting" : "Autonomy paused" : "Loading control…"}</span>}>
    <p>{delegated ? "Only the assigned agent can act. If it disconnects, this character waits. Pause or take control to revoke the key." : "Your character draws on your play history and its persona. A paused world stops autonomous actions."}</p>
    <p aria-live="polite">{!activeProfile ? "Reading stand-in profile…" : !activeProfile.data ? "Stand-in profile unavailable." :
      activeProfile.data.comparable_count === 0 ? "The stand-in starts from your character card and backstory. There is no comparable movement history yet." :
      `${activeProfile.data.comparable_count} comparable movement ${activeProfile.data.comparable_count === 1 ? "action" : "actions"} · ${Math.round(activeProfile.data.confidence * 100)}% movement confidence. ${activeProfile.data.conflicts.length ? "Your recent choices vary. " : ""}The stand-in can still make uncertain choices.`}</p>
    <p>{control ? `${control.step} / ${control.max_steps} autonomous actions` : "Autonomy is off until you enable it."}{control?.last_error ? ` · ${control.last_error === "step_limit" ? "Action limit reached." : "The runner paused or is waiting. Take control or explicitly resume."}` : ""}</p>
    {control?.handoff_reason === "DISCONNECT_TIMEOUT" ? <p>Connection timed out. Take control when ready.</p> : null}
    <label>Autonomous action limit<input aria-label="Autonomous action limit" type="number" min={1} max={1000} value={limitText} disabled={!loaded || busy} onChange={(event) => setLimitText(event.target.value)} /></label>
    <label>On disconnect<select aria-label="On disconnect" value={timeout}
      disabled={!loaded || busy || Boolean(error) || mode !== "HUMAN" || !validLimit}
      onChange={(event) => void change("HUMAN", Number(event.target.value) || null)}>
      <option value={0}>Keep me in control</option>
      {disconnectOptions.map((seconds) => <option key={seconds} value={seconds}>Let character act after {seconds} seconds</option>)}
      {timeout && !disconnectOptions.includes(timeout) ? <option value={timeout}>Let character act after {timeout} seconds</option> : null}
    </select></label>
    <div style={{ display: "flex", flexWrap: "wrap", gap: 8 }}>
      <button className="button" type="button" disabled={!loaded || busy || Boolean(error) || mode === "AUTONOMOUS" || !validLimit} onClick={() => void change("AUTONOMOUS")}>Let character act</button>
      <button className="button" type="button" disabled={!loaded || busy || mode === "HUMAN"} onClick={() => void change("HUMAN")}>Take control</button>
      <button className="button" type="button" disabled={!loaded || busy || mode !== "AUTONOMOUS"} onClick={() => void change("PAUSED")}>Pause autonomy</button>
      {control && (mode !== "HUMAN" || control.epoch > 1) ? <button className="button" type="button"
        disabled={activeRecap?.status === "loading"} onClick={() => void reviewRecap()}>Show character recap</button> : null}
    </div>
    {origin && mode !== "AUTONOMOUS" && loaded ? <section aria-label="External player">
      {tables === null ?
        <button type="button" className="button" disabled={busy || Boolean(error)} onClick={() => void prepareAgent()}>Connect Hermes via A2A</button> :
        <>
          {tables.length ? <>
            <p>Allow the agent to read this character’s backstory, perceptions and memories and choose actions up to your limit. Only connect an agent you trust.</p>
            <label>Hosted game<select value={tableId} disabled={busy} onChange={event => setTableId(event.target.value)}>
              {tables.map(table => <option key={table.id} value={table.id}>{table.name}</option>)}
            </select></label>
            <button type="button" className="button" disabled={busy || !validLimit || !tableId || Boolean(error)} onClick={() => void delegate()}>Hand over and create key</button>
          </> : <p role="status">Accept a game invitation and ask the DM to assign this character first.</p>}
          <button type="button" className="button" disabled={busy} onClick={() => setTables(null)}>Cancel</button>
        </>}
    </section> : null}
    {delegated && grant && grant.epoch === control?.epoch ? <section aria-label="Agent credentials">
      <p>Set the Hermes peer URL to <code style={{ overflowWrap: "anywhere" }}>{origin}</code>. Save the bearer key in your private Hermes configuration. It is shown only here.</p>
      <label>Agent bearer key<input type="password" readOnly autoComplete="off" value={grant.token} onFocus={event => event.target.select()} /></label>
      <button className="button" type="button" onClick={async () => {
        try { await navigator.clipboard.writeText(grant.token); setCopied(true); setAgentError(""); }
        catch { setAgentError("Select the key field and copy the key with your keyboard."); }
      }}>{copied ? "Key copied" : "Copy key"}</button>
      <button className="button" type="button" onClick={() => setGrant(null)}>Dismiss key</button>
    </section> : null}
    {agentError ? <p role="alert" className="field-error">{agentError}</p> : null}
    {activeRecap?.status === "failed" ? <p className="field-error" role="alert">{activeRecap.message}</p> : null}
    {activeRecap?.status === "loading" ? <p role="status">Reading character recap…</p> : null}
    {activeRecap?.status === "ready" ? <section aria-label="Character recap">
      {activeRecap.data.entries.length ? <ul>{activeRecap.data.entries.map((entry) =>
        <li key={entry.narration_id}>{entry.text}</li>)}</ul> :
        <p>{activeRecap.data.available ? "No narrated experiences during this handoff." : "No recorded handoff recap yet."}</p>}
    </section> : null}
    {error ? <p className="field-error" role="alert">{error} <button type="button" className="button" onClick={() => setRevision((value) => value + 1)}>Reload control</button></p> : null}
  </Panel>;
}
