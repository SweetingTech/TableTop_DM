import { useCallback, useState, type FormEvent } from "react";
import { RefreshCw } from "lucide-react";
import { Link } from "react-router-dom";
import { useAppContext } from "../../app/AppContext";
import { PageHeader, Panel, Status } from "../../components/ui/Primitives";
import { EmptyState, ErrorState, LoadingState } from "../../components/ui/States";
import { useAuth } from "../auth/AuthContext";
import { loadCampaign, loadSpectatorStory, setOperatorGrant, type CampaignSnapshot } from "./api";
import { CampaignAuditPanel } from "./CampaignAuditPanel";
import { ActivityPanel, ClockPanel } from "./ClockPanel";
import { CampaignSetupPanel } from "./CampaignSetupPanel";
import { CampaignTimelinePanel } from "./CampaignTimelinePanel";
import { OperatorTasksPanel } from "./OperatorTasksPanel";
import { ReferenceLibraryPanel } from "./ReferenceLibraryPanel";
import { useCampaignRead } from "./useCampaignRead";
import "./campaign.css";

const sections = ["Clock & activity", "Setup", "AI DM", "Library", "Timeline", "Story"] as const;
type Section = typeof sections[number];

export default function CampaignOperatorPage() {
  const { worlds, activeWorldId, setActiveWorldId, loading, error, source, refresh } = useAppContext();
  const { user } = useAuth();
  const managed = worlds.filter(world => user?.is_admin || user?.world_roles.some(grant => grant.world_id === world.world_id && grant.roles.includes("DM")));
  const world = managed.find(row => row.world_id === activeWorldId) ?? managed[0];

  if (loading) return <LoadingState label="Loading campaign worlds" />;
  if (error || source !== "live") return <ErrorState message={error || "The live campaign service is unavailable."} retry={refresh} />;
  return <div className="page campaign-page">
    <PageHeader title="Campaign console" description="Run a living world and review the AI DM’s verified work." actions={<Link className="button" to="/dm">Hosted games</Link>} />
    {world ? <>
      <div className="campaign-world-selector"><label>Campaign world<select value={world.world_id} onChange={event => setActiveWorldId(event.target.value)}>
        {managed.map(row => <option key={row.world_id} value={row.world_id}>{row.name}</option>)}
      </select></label></div>
      <CampaignWorkspace key={world.world_id} worldId={world.world_id} viewerId={user?.user_id ?? ""} canGrant={Boolean(user?.is_admin)} />
    </> : <EmptyState title="No managed worlds" detail="This account needs a Dungeon Master grant for a world." />}
  </div>;
}

function CampaignWorkspace({ worldId, viewerId, canGrant }: { worldId: string; viewerId: string; canGrant: boolean }) {
  const [section, setSection] = useState<Section>(sections[0]);
  const load = useCallback((signal: AbortSignal) => loadCampaign(worldId, signal), [worldId]);
  const resource = useCampaignRead(load);
  if (resource.loading) return <LoadingState label="Loading active campaign timeline" />;
  if (resource.error) return <ErrorState message={resource.error} retry={resource.reload} />;
  if (!resource.data) return <EmptyState title="No active campaign" detail="Select a live world to manage it." />;
  const snapshot = resource.data;
  const scopeKey = `${snapshot.scope.branchId}:${snapshot.scope.runId}:${snapshot.timeline.continuation_epoch}`;
  return <>
    <div className="campaign-toolbar">
      <nav aria-label="Campaign controls">{sections.map(value => <button type="button" className="button" key={value} aria-pressed={section === value} onClick={() => setSection(value)}>{value}</button>)}</nav>
      <button type="button" className="button" onClick={resource.reload}><RefreshCw size={15} />Refresh</button>
    </div>
    <div className="campaign-context" aria-live="polite">
      <span>{snapshot.timeline.continuation_epoch ? "Restored timeline" : "Active timeline"}</span>
      <code>{snapshot.scope.branchId}</code>
      {snapshot.timeline.run ? <Status value={snapshot.timeline.run.status} /> : <span>No live run</span>}
    </div>
    {section === "Clock & activity" ? <div className="campaign-columns" key={scopeKey}>
      <ClockPanel snapshot={snapshot} reload={resource.reload} />
      <ActivityPanel snapshot={snapshot} />
    </div> : null}
    {section === "Setup" ? <div className="campaign-columns" key={scopeKey}>
      <CampaignSetupPanel snapshot={snapshot} reload={resource.reload} />
    </div> : null}
    {section === "AI DM" ? <div className="campaign-columns" key={scopeKey}>
      <OperatorTasksPanel scope={snapshot.scope} grant={snapshot.grant} />
      <GrantPanel snapshot={snapshot} canEdit={canGrant} reload={resource.reload} />
      <CampaignAuditPanel snapshot={snapshot} />
    </div> : null}
    {section === "Library" ? <ReferenceLibraryPanel worldId={worldId} /> : null}
    {section === "Timeline" ? <div className="campaign-columns" key={scopeKey}>
      <CampaignTimelinePanel snapshot={snapshot} viewerId={viewerId} reload={resource.reload} />
    </div> : null}
    {section === "Story" ? <div className="campaign-columns" key={scopeKey}>
      <SpectatorPanel snapshot={snapshot} />
      <Panel title="Story milestones">{snapshot.inspection.story_outline.length ? <ul className="campaign-activity">{snapshot.inspection.story_outline.map(scene => <li key={scene.scene_id}><div><strong>{scene.title}</strong><span>Opens at {scene.opens_seconds}s · Deadline {scene.deadline_seconds}s</span></div><Status value={snapshot.inspection.story_progress.scenes?.[scene.scene_id]?.stage ?? "PENDING"} /></li>)}</ul> : <EmptyState title="No authored milestones" detail="Add story milestones during campaign setup." />}</Panel>
    </div> : null}
  </>;
}

function GrantPanel({ snapshot, canEdit, reload }: { snapshot: CampaignSnapshot; canEdit: boolean; reload: () => void }) {
  const [enabled, setEnabled] = useState(snapshot.grant.enabled);
  const [timeline, setTimeline] = useState(snapshot.grant.allow_revision);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function save(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try { await setOperatorGrant(snapshot.scope.worldId, enabled, enabled && timeline); reload(); }
    catch (reason) { setError(reason instanceof Error ? reason.message : "Unable to update AI DM permissions."); }
    finally { setBusy(false); }
  }
  return <Panel title="AI DM permissions" meta={<Status value={snapshot.grant.enabled ? "ENABLED" : "DISABLED"} />}>
    <div className="campaign-panel-body">
      <p>Timeline operations {snapshot.grant.allow_revision ? "allowed" : "require a separate grant"}.</p>
      {canEdit ? <form className="campaign-form" onSubmit={event => void save(event)}>
        <label className="campaign-check"><input type="checkbox" checked={enabled} onChange={event => setEnabled(event.target.checked)} />Enable the AI DM in this world</label>
        <label className="campaign-check"><input type="checkbox" checked={enabled && timeline} disabled={!enabled} onChange={event => setTimeline(event.target.checked)} />Allow timeline operations</label>
        <button type="submit" className="button primary" disabled={busy || (enabled === snapshot.grant.enabled && (enabled && timeline) === snapshot.grant.allow_revision)}>Save permissions</button>
      </form> : null}
      {error ? <p role="alert" className="field-error">{error}</p> : null}
    </div>
  </Panel>;
}

function SpectatorPanel({ snapshot }: { snapshot: CampaignSnapshot }) {
  const { scope, viewpoints } = snapshot;
  const [observer, choose] = useState("");
  const selected = viewpoints.some(row => row.entity_id === observer) ? observer : viewpoints[0]?.entity_id ?? "";
  return <Panel title="Spectator story">
    <div className="campaign-panel-body">
      {scope.runId && selected ? <>
        <label>View from<select value={selected} onChange={event => choose(event.target.value)}>{viewpoints.map(row => <option key={row.entity_id} value={row.entity_id}>{row.name}</option>)}</select></label>
        <StoryEntries key={selected} scope={scope} observer={selected} />
      </> : <EmptyState title="No story viewpoint" detail="Start a live run with a visible viewpoint to follow the story." />}
    </div>
  </Panel>;
}

function StoryEntries({ scope, observer }: { scope: CampaignSnapshot["scope"]; observer: string }) {
  const { worldId, branchId, runId } = scope;
  const load = useCallback((signal: AbortSignal) => loadSpectatorStory({ worldId, branchId, runId }, observer, signal), [worldId, branchId, runId, observer]);
  const resource = useCampaignRead(load);
  if (resource.loading) return <LoadingState label="Loading the spectator story" />;
  if (resource.error) return <ErrorState message={resource.error} retry={resource.reload} />;
  const entries = resource.data?.entries ?? [];
  return entries.length ? <ol className="campaign-story">{entries.map(entry => <li key={entry.narration_id}>{entry.text}</li>)}</ol>
    : <EmptyState title="No visible story yet" detail="Narration appears as events become visible from this viewpoint." />;
}
