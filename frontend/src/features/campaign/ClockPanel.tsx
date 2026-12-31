import { useLayoutEffect, useRef, useState, type FormEvent } from "react";
import { Pause, Play } from "lucide-react";
import { DefinitionList, Panel, Status } from "../../components/ui/Primitives";
import { EmptyState } from "../../components/ui/States";
import { configureClock, type CampaignSnapshot, type ClockConfiguration } from "./api";

function campaignTime(seconds: number) {
  const withinDay = seconds % 86_400;
  const parts = [Math.floor(withinDay / 3600), Math.floor(withinDay / 60) % 60, withinDay % 60];
  return `Day ${Math.floor(seconds / 86_400) + 1}, ${parts.map(part => String(part).padStart(2, "0")).join(":")}`;
}

export function ClockPanel({ snapshot, reload }: { snapshot: CampaignSnapshot; reload: () => void }) {
  const { current, scope, inspection } = snapshot;
  const clock = current.clock;
  const [speed, setSpeed] = useState(String(clock?.seconds_per_tick ?? 1));
  const [adaptive, setAdaptive] = useState(clock ? Boolean(clock.adaptive) : true);
  const [policy, setPolicy] = useState<ClockConfiguration["offline_policy"]>(clock?.offline_policy ?? "FREEZE");
  const [stop, setStop] = useState<"none" | "time" | "arrival">(clock?.until_arrival ? "arrival" : clock?.until_seconds != null ? "time" : "none");
  const [untilSeconds, setUntilSeconds] = useState(String(clock?.until_seconds ?? ""));
  const [entity, setEntity] = useState(clock?.until_arrival?.entity_id ?? "");
  const [zone, setZone] = useState(clock?.until_arrival?.zone_id ?? "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [updated, setUpdated] = useState("");
  const runButton = useRef<HTMLButtonElement>(null);
  const restoreFocus = useRef(false);
  const canConfigure = Boolean(scope.runId && (clock || snapshot.grant.enabled));

  useLayoutEffect(() => {
    if (!clock?.paused || busy || !restoreFocus.current) return;
    restoreFocus.current = false;
    if (document.activeElement === document.body) runButton.current?.focus();
  }, [clock?.paused, busy]);

  async function save(settings: ClockConfiguration) {
    setBusy(true);
    setError("");
    setUpdated("");
    try {
      const receipt = await configureClock(snapshot, settings);
      if (receipt.status !== "DONE") throw new Error("The world clock change has not completed.");
      setUpdated(settings.paused ? "World clock paused." : "World clock updated.");
      reload();
    } catch (reason) {
      restoreFocus.current = false;
      setError(reason instanceof Error ? reason.message : "Unable to update the world clock.");
    } finally {
      setBusy(false);
    }
  }

  function run(event: FormEvent) {
    event.preventDefault();
    if (!canConfigure || busy) return;
    const previousTarget = clock?.until_arrival;
    void save({
      paused: false,
      adaptive,
      seconds_per_tick: Number(speed),
      offline_policy: policy,
      max_catch_up_ticks: clock?.max_catch_up_ticks ?? 10,
      until_seconds: stop === "time" ? Number(untilSeconds) : null,
      until_arrival: stop === "arrival" ? {
        entity_id: entity, zone_id: zone,
        ...(previousTarget?.entity_id === entity && previousTarget.zone_id === zone
          ? { point: previousTarget.point } : {}),
      } : null,
    });
  }

  return <Panel title="World clock" meta={<Status value={clock ? clock.paused ? "PAUSED" : "RUNNING" : "UNCONFIGURED"} />}>
    <div className="campaign-panel-body">
      <DefinitionList items={[
        ["World time", clock ? campaignTime(clock.seconds) : "Not started"],
        ["When players leave", clock && !clock.paused ? "Continues while the world worker runs" : "Waiting for the clock to run"],
      ]} />
      {!scope.runId ? <EmptyState title="No live run" detail="A live run is required for clock controls." />
        : !canConfigure ? <p>Enable the AI DM for this world or ask an administrator to assign a clock executor.</p>
          : <form className="campaign-form" onSubmit={run}>
            {adaptive && <p>Dialogue slows the whole world to ¼ speed. Combat runs at normal speed. Quiet time uses the speed below.</p>}
            <div className="campaign-fields">
              <label>Conversation pacing<select value={adaptive ? "adaptive" : "fixed"} onChange={event => setAdaptive(event.target.value === "adaptive")}>
                <option value="adaptive">Adaptive</option>
                <option value="fixed">Fixed speed</option>
              </select></label>
              <label>Simulated seconds per tick<input type="number" min="1" max={stop === "arrival" ? 60 : 3600} step="1" required value={speed} onChange={event => setSpeed(event.target.value)} /></label>
              <label>When the worker is offline<select value={policy} onChange={event => setPolicy(event.target.value === "CATCH_UP" ? "CATCH_UP" : "FREEZE")}><option value="FREEZE">Freeze time</option><option value="CATCH_UP">Catch up when it returns</option></select></label>
              <label>Run until<select value={stop} onChange={event => setStop(event.target.value === "time" ? "time" : event.target.value === "arrival" ? "arrival" : "none")}><option value="none">Manually paused</option><option value="time">A simulated time</option><option value="arrival">A character arrives</option></select></label>
              {stop === "time" ? <label>Stop at simulated second<input type="number" min={(clock?.seconds ?? 0) + 1} step="1" required value={untilSeconds} onChange={event => setUntilSeconds(event.target.value)} /></label> : null}
              {stop === "arrival" ? <>
                <label>Arriving character<select required value={entity} onChange={event => setEntity(event.target.value)}><option value="">Choose a character</option>{inspection.entities.filter(item => !item.dead && item.type !== "LANDMARK").map(item => <option key={item.entity_id} value={item.entity_id}>{item.name}</option>)}</select></label>
                <label>Destination zone<select required value={zone} onChange={event => setZone(event.target.value)}><option value="">Choose a destination</option>{Object.entries(inspection.zones).map(([id, value]) => <option key={id} value={id}>{value.name}</option>)}</select></label>
              </> : null}
            </div>
            <div className="campaign-actions">
              <button ref={runButton} type="submit" className="button primary" disabled={busy}><Play size={15} />{clock && !clock.paused ? "Apply clock settings" : "Run world"}</button>
              {clock && !clock.paused ? <button type="button" className="button" disabled={busy} onClick={event => {
                restoreFocus.current = document.activeElement === event.currentTarget;
                void save({
                paused: true, seconds_per_tick: clock.seconds_per_tick, offline_policy: clock.offline_policy,
                adaptive: Boolean(clock.adaptive),
                max_catch_up_ticks: clock.max_catch_up_ticks, until_seconds: clock.until_seconds, until_arrival: clock.until_arrival,
                });
              }}><Pause size={15} />Pause world</button> : null}
            </div>
          </form>}
      {error ? <p role="alert" className="field-error">{error}</p> : null}
      {updated ? <p role="status">{updated}</p> : null}
    </div>
  </Panel>;
}

export function ActivityPanel({ snapshot }: { snapshot: CampaignSnapshot }) {
  const names = new Map(snapshot.inspection.entities.map(entity => [entity.entity_id, entity.name]));
  const rows = Object.entries(snapshot.current.activities).filter(([id]) => names.has(id));
  rows.sort(([left], [right]) => (names.get(left) ?? "").localeCompare(names.get(right) ?? ""));
  return <Panel title="World activity">
    {rows.length ? <ul className="campaign-activity">{rows.map(([id, activity]) => <li key={id}><div><strong>{names.get(id)}</strong><span>{activity.kind.toLowerCase().replaceAll("_", " ")}</span></div><Status value={activity.status} /></li>)}</ul>
      : <EmptyState title="No recorded activity" detail="Resident work and routines appear once the world records them." />}
  </Panel>;
}
