import { useCallback, useState } from "react";
import { Panel } from "../../components/ui/Primitives";
import { EmptyState, ErrorState, LoadingState } from "../../components/ui/States";
import { loadCampaignAudit, loadDecisionExplanation, type CampaignScope, type CampaignSnapshot } from "./api";
import { useCampaignRead } from "./useCampaignRead";

export function CampaignAuditPanel({ snapshot }: { snapshot: CampaignSnapshot }) {
  const { worldId, branchId } = snapshot.scope;
  const [selectedEvent, selectEvent] = useState("");
  const load = useCallback((signal: AbortSignal) => loadCampaignAudit({ worldId, branchId, runId: null }, signal), [worldId, branchId]);
  const resource = useCampaignRead(load);
  const names = new Map(snapshot.inspection.entities.map(entity => [entity.entity_id, entity.name]));
  const audit = resource.data;
  return <Panel title="Campaign audit">
    <div className="campaign-panel-body">
      {resource.loading ? <LoadingState label="Reading campaign audit" /> : null}
      {resource.error ? <ErrorState message={resource.error} retry={resource.reload} /> : null}
      {audit ? <>
        <h3>Protection interventions</h3>
        {audit.interventions.length ? <ul className="campaign-activity">{audit.interventions.map(row =>
          <li key={`${row.event_id}:${row.entity_id}`}><div><strong>{names.get(row.entity_id) ?? row.entity_id}</strong>
            <span>{row.behavior === "PAUSE" ? "Campaign paused" : "Fatal damage limited"} · {row.source} · World time {row.seconds}s</span>
            <span>Damage applied {row.applied_damage} of {row.proposed_damage}</span></div></li>)}</ul> :
          <EmptyState title="No recorded interventions" detail="Protection activity appears here when a rule changes an outcome." />}
        <h3>Why a character acted</h3>
        {audit.decisions.length ? <label>Recorded action<select value={audit.decisions.some(row => row.event_id === selectedEvent) ? selectedEvent : ""} onChange={event => selectEvent(event.target.value)}>
          <option value="">Select an action</option>
          {audit.decisions.map(row => <option key={row.event_id} value={row.event_id}>{names.get(row.entity_id) ?? row.entity_id} · {row.event_type} · {new Date(row.created_at).toLocaleString()}</option>)}
        </select></label> : <EmptyState title="No recorded decisions" detail="Autonomous actions with a recorded rationale appear here." />}
        {audit.decisions.some(row => row.event_id === selectedEvent) ? <DecisionDetails key={selectedEvent} scope={snapshot.scope} eventId={selectedEvent} /> : null}
      </> : null}
    </div>
  </Panel>;
}

function DecisionDetails({ scope, eventId }: { scope: CampaignScope; eventId: string }) {
  const { worldId, branchId } = scope;
  const load = useCallback((signal: AbortSignal) => loadDecisionExplanation({ worldId, branchId, runId: null }, eventId, signal), [worldId, branchId, eventId]);
  const { loading, error, data, reload } = useCampaignRead(load);
  if (loading) return <LoadingState label="Reading decision explanation" />;
  if (error) return <ErrorState message={error} retry={reload} />;
  if (!data?.available) return <p>The explanation for this action is unavailable.</p>;
  return <div aria-label="Decision explanation">
    <p><strong>{data.chosen_action}</strong>{data.decision_tier ? ` · ${data.decision_tier}` : ""}</p>
    <p>{data.rationale || "This action has no recorded rationale."}</p>
    {data.fallback_reason ? <p>Fallback reason {data.fallback_reason}</p> : null}
  </div>;
}
