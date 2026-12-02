import { useCallback, useState, type FormEvent, type ReactNode } from "react";
import { DefinitionList, Panel, Status } from "../../components/ui/Primitives";
import { EmptyState, ErrorState, LoadingState } from "../../components/ui/States";
import { callTool, loadOperatorInventory, type CampaignCheckpoint, type CampaignScope, type CampaignSnapshot, type ProtectionSettings, type RevisionPlan } from "./api";
import { useCampaignRead } from "./useCampaignRead";

type SavedRevision = { sourceBranchId: string; requestId: string; resumeId: string };
type CheckpointHold = { status: "DRAINING" | "READY" | "RELEASED"; pending_events: number };

function readRevision(key: string): SavedRevision | null {
  try {
    const value = JSON.parse(sessionStorage.getItem(key) ?? "null") as Partial<SavedRevision> | null;
    return value && typeof value.sourceBranchId === "string" && typeof value.requestId === "string"
      && typeof value.resumeId === "string" ? value as SavedRevision : null;
  } catch { return null; }
}

function useTimelineAction() {
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  const [message, setMessage] = useState("");
  async function run(work: () => Promise<string>) {
    setBusy(true);
    setProblem("");
    setMessage("");
    try { setMessage(await work()); }
    catch (reason) { setProblem(reason instanceof Error ? reason.message : "Unable to update this timeline."); }
    finally { setBusy(false); }
  }
  return { busy, problem, message, run };
}

function TimelineFeedback({ state }: { state: ReturnType<typeof useTimelineAction> }) {
  return <>{state.problem ? <p className="field-error" role="alert">{state.problem}</p> : null}
    {state.message ? <p role="status">{state.message}</p> : null}</>;
}

export function CampaignTimelinePanel({ snapshot, viewerId, reload }: {
  snapshot: CampaignSnapshot; viewerId: string; reload: () => void;
}) {
  const { worldId, branchId, runId } = snapshot.scope;
  const load = useCallback((signal: AbortSignal) => loadOperatorInventory({ worldId, branchId, runId }, signal), [worldId, branchId, runId]);
  const tools = useCampaignRead(load);
  const [selected, setSelected] = useState("");
  const [bodyId, setBodyId] = useState("");
  const key = `ttdm.campaign.revision:${viewerId}:${worldId}`;
  const [revision, setRevision] = useState(() => readRevision(key));
  const active = snapshot.scope.branchId;
  const history = snapshot.inspection.continuations;
  const branch = history.some(item => item.branch_id === selected) ? selected : active;
  const eligible = snapshot.inspection.entities.filter(entity => !entity.dead && entity.type !== "LANDMARK");
  const body = eligible.find(entity => entity.entity_id === bodyId) ?? eligible[0];
  const protection = body ? snapshot.inspection.protections[body.entity_id] : undefined;
  const available = (tool: string) => Boolean(tools.data?.some(item => item.name === tool && item.available));

  function keep(value: SavedRevision | null) {
    if (value) sessionStorage.setItem(key, JSON.stringify(value));
    else sessionStorage.removeItem(key);
    setRevision(value);
  }

  if (tools.loading) return <LoadingState label="Loading timeline permissions" />;
  if (tools.error) return <ErrorState message={tools.error} retry={tools.reload} />;

  return <>
    <Panel title="Timeline history">
      <div className="campaign-panel-body">
        <label>History branch<select value={branch} onChange={event => setSelected(event.target.value)}>{history.map(row => <option key={row.branch_id} value={row.branch_id}>{row.active ? "Active timeline" : "Archived timeline"} · {row.branch_id.slice(0, 8)}</option>)}</select></label>
        {available("checkpoint.list") ? <CheckpointHistory key={branch} snapshot={snapshot} branch={branch} prepare={available("revision.prepare") && !revision} keep={keep} />
          : <EmptyState title="Checkpoint access unavailable" detail="Checkpoint archives require a durable world and timeline authority." />}
        {available("checkpoint.capture") && branch === active ? <CheckpointCapture key={active} scope={snapshot.scope} viewerId={viewerId} reload={reload} /> : null}
        {revision ? <RevisionActions key={revision.requestId} snapshot={snapshot} revision={revision} close={() => keep(null)} reload={reload} /> : null}
      </div>
    </Panel>
    <Panel title="Temporary character protection">
      <div className="campaign-panel-body">
        {available("tabletop.protection.configure") && body && runId && snapshot.current.clock ? <>
          <label>Character<select value={body.entity_id} onChange={event => setBodyId(event.target.value)}>{eligible.map(row => <option key={row.entity_id} value={row.entity_id}>{row.name}</option>)}</select></label>
          <ProtectionForm key={`${body.entity_id}:${protection?.revision ?? 0}`} snapshot={snapshot} body={body.entity_id} previous={protection} reload={reload} />
        </> : <EmptyState title="No protection target available" detail="Protection requires a living character, a configured clock and a live run." />}
      </div>
    </Panel>
  </>;
}

function CheckpointHistory({ snapshot, branch, prepare, keep }: {
  snapshot: CampaignSnapshot; branch: string; prepare: boolean; keep: (revision: SavedRevision) => void;
}) {
  const worldId = snapshot.scope.worldId;
  const load = useCallback(async (signal: AbortSignal) => (await callTool<{ checkpoints: CampaignCheckpoint[] }>(
    { worldId, branchId: branch, runId: null }, "checkpoint.list", { limit: 30 }, { signal },
  )).output.checkpoints, [worldId, branch]);
  const checkpoints = useCampaignRead(load);
  const [selected, setSelected] = useState("");
  const [reason, setReason] = useState("");
  const [corrections, setCorrections] = useState("");
  const action = useTimelineAction();
  const rows = checkpoints.data ?? [];
  const checkpoint = rows.find(item => item.manifest.checkpoint_id === selected) ?? rows[0];

  function preview(event: FormEvent) {
    event.preventDefault();
    if (!checkpoint || branch !== snapshot.scope.branchId) return;
    void action.run(async () => {
      const id = crypto.randomUUID();
      const patch: unknown = corrections.trim() ? JSON.parse(corrections) : undefined;
      if (patch !== undefined && (!Array.isArray(patch) || patch.length < 1 || patch.length > 16)) {
        throw new Error("Enter a correction array with one to sixteen fact changes.");
      }
      const response = await callTool<RevisionPlan>(snapshot.scope, "revision.prepare", {
        request_id: id, expected_epoch: snapshot.timeline.continuation_epoch,
        source_checkpoint_id: checkpoint.manifest.checkpoint_id, source_live_run_id: snapshot.scope.runId,
        reason: reason.trim(), corrections: patch,
      });
      if (response.status !== "DONE") throw new Error("The revision preview has not completed.");
      keep({ sourceBranchId: branch, requestId: response.output.request_id, resumeId: crypto.randomUUID() });
      return "Restore preview prepared.";
    });
  }

  if (checkpoints.loading) return <LoadingState label="Loading retained checkpoints" />;
  if (checkpoints.error) return <ErrorState message={checkpoints.error} retry={checkpoints.reload} />;
  if (!checkpoint) return <EmptyState title="No retained checkpoints" detail="Captured checkpoints for this branch appear here." />;
  return <form className="campaign-form" onSubmit={preview}>
    <label>Checkpoint<select value={checkpoint.manifest.checkpoint_id} onChange={event => setSelected(event.target.value)}>{rows.map(item => <option key={item.manifest.checkpoint_id} value={item.manifest.checkpoint_id}>{item.label} · {item.manifest.boundary.simulated_seconds}s</option>)}</select></label>
    <p className="muted">Captured at simulated second {checkpoint.manifest.boundary.simulated_seconds}.</p>
    {prepare && branch === snapshot.scope.branchId ? <>
      <label>Reason for restoring<textarea value={reason} onChange={event => setReason(event.target.value)} required maxLength={500} rows={2} /></label>
      <details><summary>Include factual corrections</summary><label>Corrections (JSON)<textarea className="campaign-json" value={corrections} onChange={event => setCorrections(event.target.value)} rows={4} /></label></details>
      <button type="submit" className="button" disabled={action.busy || !reason.trim()}>Preview restoration</button>
    </> : null}
    <TimelineFeedback state={action} />
  </form>;
}

function CheckpointCapture({ scope, viewerId, reload }: { scope: CampaignScope; viewerId: string; reload: () => void }) {
  const key = `ttdm.campaign.checkpoint:${viewerId}:${scope.worldId}:${scope.branchId}`;
  const [holdId, setHoldId] = useState(() => sessionStorage.getItem(key) ?? "");
  const [hold, setHold] = useState<CheckpointHold | null>(null);
  const [label, setLabel] = useState("");
  const action = useTimelineAction();
  function clear() { sessionStorage.removeItem(key); setHoldId(""); setHold(null); }

  function beginOrRefresh() {
    const id = holdId || crypto.randomUUID();
    sessionStorage.setItem(key, id);
    setHoldId(id);
    void action.run(async () => {
      const record = await callTool<CheckpointHold>(scope, "checkpoint.begin", { request_id: id });
      if (record.output.status === "RELEASED") { clear(); return "The previous checkpoint hold is released."; }
      setHold(record.output);
      return record.output.status === "READY" ? "Checkpoint boundary is ready." : "Waiting for the event projector.";
    });
  }

  function capture(event: FormEvent) {
    event.preventDefault();
    void action.run(async () => {
      const record = await callTool(scope, "checkpoint.capture", { request_id: holdId, label: label.trim() });
      if (record.status !== "DONE") throw new Error("The checkpoint is still pending.");
      await callTool(scope, "checkpoint.release", { request_id: holdId });
      clear();
      reload();
      return "Checkpoint captured and hold released.";
    });
  }

  return <details className="campaign-capture" open={holdId ? true : undefined}>
    <summary>Capture a checkpoint</summary>
    <div className="campaign-panel-body">
      <div className="campaign-actions">
        <button type="button" className="button" disabled={action.busy} onClick={beginOrRefresh}>{holdId ? "Check checkpoint hold" : "Hold world for capture"}</button>
        {holdId ? <button type="button" className="button" disabled={action.busy} onClick={() => void action.run(async () => {
          await callTool(scope, "checkpoint.release", { request_id: holdId }); clear(); reload(); return "Checkpoint hold released.";
        })}>Release hold</button> : null}
      </div>
      {hold?.status === "READY" ? <form className="campaign-form" onSubmit={capture}>
        <label>Checkpoint label<input required maxLength={160} value={label} onChange={event => setLabel(event.target.value)} /></label>
        <button type="submit" className="button primary" disabled={action.busy || !label.trim()}>Capture and release</button>
      </form> : null}
      <TimelineFeedback state={action} />
    </div>
  </details>;
}

function RevisionActions({ snapshot, revision, close, reload }: { snapshot: CampaignSnapshot; revision: SavedRevision; close: () => void; reload: () => void }) {
  const { worldId, branchId } = snapshot.scope;
  const source = revision.sourceBranchId;
  const requestId = revision.requestId;
  const load = useCallback(async (signal: AbortSignal) => (await callTool<RevisionPlan>(
    { worldId, branchId: source, runId: null }, "revision.inspect", { request_id: requestId }, { signal },
  )).output, [worldId, source, requestId]);
  const resource = useCampaignRead(load);
  const action = useTimelineAction();
  const plan = resource.data;

  if (resource.loading) return <LoadingState label="Loading restoration preview" />;
  if (resource.error) return <ErrorState message={resource.error} retry={resource.reload} />;
  if (!plan) return null;
  const prepared = !plan.cancelled_at && branchId === source && snapshot.timeline.continuation_epoch === plan.expected_epoch;
  const activated = branchId === plan.successor_branch_id && snapshot.timeline.continuation_epoch === plan.expected_epoch + 1;
  const corrections = plan.provenance.planned_correction?.request.corrections ?? [];
  return <section className="campaign-preview" aria-label="Restoration preview">
    <h3>Restoration preview</h3>
    <DefinitionList items={[
      ["Preview state", <code>{plan.candidate_state_hash}</code>],
      ...(plan.provenance.planned_correction ? [["Corrected state", <code>{plan.provenance.planned_correction.resulting_state_hash}</code>] as [string, ReactNode]] : []),
      ["Successor timeline", <code>{plan.successor_branch_id}</code>],
    ]} />
    {corrections.length ? <ul className="campaign-activity" aria-label="Planned corrections">{corrections.map(correction => <li key={`${correction.entity_id}:${correction.fact}`}>
      <div><strong>{snapshot.inspection.entities.find(entity => entity.entity_id === correction.entity_id)?.name ?? correction.entity_id}</strong>
        <span>{correction.fact === "HIT_POINTS" ? `Set hit points to ${correction.hit_points}` : `Set position to (${correction.x}, ${correction.y})`}</span></div>
    </li>)}</ul> : null}
    <div className="campaign-actions">
      {prepared ? <>
        <button type="button" className="button primary" disabled={action.busy} onClick={() => void action.run(async () => {
          const receipt = await callTool({ worldId, branchId: source, runId: null }, "revision.activate", { request_id: requestId });
          if (receipt.status === "REJECTED") throw new Error("The restoration was rejected.");
          reload(); resource.reload();
          return receipt.status === "PENDING" ? "The world is draining events. Activate again when ready." : "Restored timeline activated.";
        })}>Activate restored timeline</button>
        <button type="button" className="button" disabled={action.busy} onClick={() => void action.run(async () => {
          await callTool({ worldId, branchId: source, runId: null }, "revision.cancel", { request_id: requestId }); close(); return "Restore preview cancelled.";
        })}>Cancel preview</button>
      </> : null}
      {activated ? <button type="button" className="button primary" disabled={action.busy} onClick={() => void action.run(async () => {
        const receipt = await callTool({ worldId, branchId: source, runId: null }, "revision.resume", {
          revision_request_id: requestId, request_id: revision.resumeId,
          expected_epoch: snapshot.timeline.continuation_epoch, run_clock: true,
        });
        if (receipt.status !== "DONE") throw new Error("The restored timeline has not resumed.");
        reload(); close(); return "Restored timeline resumed.";
      })}>Resume restored world</button> : null}
      {!prepared && !activated ? <button type="button" className="button" onClick={close}>Close old preview</button> : null}
    </div>
    <TimelineFeedback state={action} />
  </section>;
}

function ProtectionForm({ snapshot, body, previous, reload }: { snapshot: CampaignSnapshot; body: string; previous?: ProtectionSettings; reload: () => void }) {
  const now = snapshot.current.clock?.seconds ?? 0;
  const [expires, setExpires] = useState(String(previous?.expires_seconds ?? ""));
  const [behavior, setBehavior] = useState(previous?.behavior ?? "NONLETHAL");
  const [damageScope, setDamageScope] = useState(previous?.scope ?? "ANY_DAMAGE");
  const [milestone, setMilestone] = useState(previous?.until_scene_id ?? "");
  const [reason, setReason] = useState("");
  const action = useTimelineAction();
  const baseline = { entity_id: body, expected_revision: previous?.revision ?? 0 };
  const available = snapshot.inspection.story_outline.filter(scene => {
    const stage = snapshot.inspection.story_progress.scenes?.[scene.scene_id]?.stage;
    return stage === undefined || stage === "PENDING" || stage === "OFFERED";
  });
  return <form className="campaign-form" onSubmit={event => {
    event.preventDefault();
    void action.run(async () => {
      const receipt = await callTool(snapshot.scope, "tabletop.protection.configure", {
        ...baseline, scope: damageScope, behavior, reason: reason.trim(), expires_seconds: Number(expires), until_scene_id: milestone || null,
      }, { command: true });
      if (receipt.status !== "DONE") throw new Error("Protection has not committed.");
      reload(); return "Protection saved.";
    });
  }}>
    <Status value={previous?.enabled && (previous.expires_seconds ?? 0) > now ? "RULE ENABLED" : "NO CURRENT RULE"} />
    <div className="campaign-fields">
      <label>Damage scope<select value={damageScope} onChange={event => setDamageScope(event.target.value === "MELEE" ? "MELEE" : event.target.value === "SPELL" ? "SPELL" : "ANY_DAMAGE")}><option value="ANY_DAMAGE">Any damage</option><option value="MELEE">Melee</option><option value="SPELL">Spells</option></select></label>
      <label>On a lethal result<select value={behavior} onChange={event => setBehavior(event.target.value === "PAUSE" ? "PAUSE" : "NONLETHAL")}><option value="NONLETHAL">Leave 1 HP</option><option value="PAUSE">Pause before defeat</option></select></label>
      <label>Expires at simulated second<input type="number" required min={now + 1} step="1" value={expires} onChange={event => setExpires(event.target.value)} /></label>
      <label>End earlier at a milestone<select value={milestone} onChange={event => setMilestone(event.target.value)}><option value="">Use time only</option>{available.map(item => <option key={item.scene_id} value={item.scene_id}>{item.title}</option>)}</select></label>
    </div>
    <label>Reason<textarea required maxLength={500} value={reason} onChange={event => setReason(event.target.value)} rows={2} /></label>
    <div className="campaign-actions">
      <button type="submit" className="button primary" disabled={action.busy || !reason.trim()}>Save protection</button>
      {previous?.enabled ? <button type="button" className="button" disabled={action.busy} onClick={() => void action.run(async () => {
        const receipt = await callTool(snapshot.scope, "tabletop.protection.cancel", baseline, { command: true });
        if (receipt.status !== "DONE") throw new Error("Protection cancellation has not committed.");
        reload(); return "Protection ended.";
      })}>End protection</button> : null}
    </div>
    <TimelineFeedback state={action} />
  </form>;
}
