import { ApiError, apiRequest } from "../../core/api/client";
import type { ViewpointSummary } from "../../core/api/types";
import { loadViewpoints, type ViewpointTimeline } from "../game-console/api";

export type CampaignScope = { worldId: string; branchId: string; runId: string | null };
export type LibrarySection = "DM_BOOKS" | "LORE";
export type ReferenceDocument = {
  id: string;
  section: LibrarySection;
  title: string;
  edition: string;
  status: "QUEUED" | "READY" | "NEEDS_OCR" | "FAILED";
  page_count: number | null;
  failure: string | null;
};
export type ReferenceHit = {
  citation: { document_id: string; title: string; edition: string; page: number; ordinal: number;
    printed_page: string | null; source_url: string };
  excerpt: string;
};

export function loadReferenceDocuments(worldId: string, signal: AbortSignal) {
  return apiRequest<{ items: ReferenceDocument[] }>(
    "/worlds/" + worldId + "/library/documents", { signal },
  );
}

export function uploadReference(worldId: string, form: FormData) {
  return apiRequest<ReferenceDocument>(
    "/worlds/" + worldId + "/library/documents", { method: "POST", body: form },
  );
}

export function searchReferences(worldId: string, section: LibrarySection, query: string) {
  return apiRequest<{ items: ReferenceHit[] }>("/worlds/" + worldId + "/library/search", {
    method: "POST", body: JSON.stringify({ section, query }),
  });
}
export type ArrivalTarget = { entity_id: string; zone_id: string; point?: { x: number; y: number; z?: number } };
export type ClockConfiguration = {
  adaptive?: boolean;
  paused: boolean;
  seconds_per_tick: number;
  offline_policy: "FREEZE" | "CATCH_UP";
  max_catch_up_ticks: number;
  until_seconds?: number | null;
  until_arrival?: ArrivalTarget | null;
};
export type CampaignClock = ClockConfiguration & {
  epoch: number;
  executor_actor_id: string;
  seconds: number;
  arrived_at?: number;
};
export type CampaignActivity = {
  kind: string;
  status: string;
  progress_seconds?: number;
  duration_seconds?: number;
};
export type OperatorGrant = { enabled: boolean; allow_revision: boolean; actor_id: string };
export type CampaignEntity = { entity_id: string; name: string; type: string; dead?: boolean };
export type FactionSettings = {
  faction_id: string; name: string; members: string[]; leader_id: string | null; territory: string[]; goals: string[];
};
export type ProtectionSettings = {
  revision: number; enabled: boolean; scope?: "ANY_DAMAGE" | "MELEE" | "SPELL";
  behavior?: "NONLETHAL" | "PAUSE"; expires_seconds?: number; until_scene_id?: string | null;
};
export type OperatorTool = { name: string; available: boolean };
export type CampaignCheckpoint = {
  label: string;
  manifest: { checkpoint_id: string; boundary: { simulated_seconds: number } };
};
export type CampaignAudit = {
  interventions: {
    event_id: string; entity_id: string; seconds: number; source: string;
    behavior: "NONLETHAL" | "PAUSE"; proposed_damage: number; applied_damage: number;
  }[];
  decisions: { event_id: string; entity_id: string; event_type: string; created_at: string }[];
};
export type DecisionExplanation = {
  event_id: string; available: boolean; chosen_action: string | null;
  rationale: string | null; decision_tier: string | null; fallback_reason: string | null;
};
type TimelineCorrection =
  | { entity_id: string; fact: "HIT_POINTS"; hit_points: number }
  | { entity_id: string; fact: "POSITION"; x: number; y: number };
export type RevisionPlan = {
  expected_epoch: number; request_id: string; successor_branch_id: string; successor_run_id: string;
  candidate_state_hash: string; cancelled_at?: string | null;
  provenance: { planned_correction?: { resulting_state_hash: string; request: { corrections: TimelineCorrection[] } } | null };
};
export type CampaignInspection = {
  name: string;
  canonical_branch_id: string;
  continuation_epoch: number;
  campaign_configured: boolean;
  continuations: { branch_id: string; active: boolean }[];
  entities: CampaignEntity[];
  zones: Record<string, { name: string }>;
  factions: { singleton: Record<string, { revision: number; faction: FactionSettings }> };
  gods: { singleton?: Record<string, { revision: number; rules: Value[]; power: number }> };
  deity_definitions: { deity_id: string; name: string; domains: string[]; motives: string[] }[];
  story_outline: { scene_id: string; title: string; opens_seconds: number; deadline_seconds: number }[];
  story_progress: { scenes?: Record<string, { stage: string }> };
  protections: Record<string, ProtectionSettings>;
};
export type CampaignSnapshot = {
  scope: CampaignScope;
  timeline: ViewpointTimeline;
  viewpoints: ViewpointSummary[];
  inspection: CampaignInspection;
  current: { clock: CampaignClock | null; activities: Record<string, CampaignActivity> };
  grant: OperatorGrant;
};

type Value = string | number | boolean | null | Value[] | { [key: string]: Value };
export type WorldOutcome = { conditions: { kind: string; [key: string]: Value }[]; wait_until_seconds?: number };
export type ToolReceipt<T = Record<string, unknown>> = {
  tool: string;
  branch_id: string;
  run_id: string | null;
  event_id: string | null;
  status: "DONE" | "PENDING" | "REJECTED";
  output: T;
};
export type OperatorTask = {
  task_id: string;
  status: "QUEUED" | "RUNNING" | "COMPLETED" | "FAILED" | "BLOCKED" | "CANCELLED";
  revision: number;
  request: { instruction: string };
  progress: {
    active_branch_id: string;
    active_run_id: string;
    receipts: { number: number; receipt: ToolReceipt; verification: string }[];
    failure: string | null;
    failed_step: number | null;
    last_receipt: ToolReceipt | null;
    question: string | null;
    plan: { steps: { tool: string }[]; outcome?: WorldOutcome | null } | null;
  };
};

const worldPath = (worldId: string) => `/worlds/${encodeURIComponent(worldId)}`;
const branchPath = (scope: CampaignScope) => `${worldPath(scope.worldId)}/branches/${encodeURIComponent(scope.branchId)}`;
const tasksPath = (worldId: string) => `${worldPath(worldId)}/operator/tasks`;

export function loadCampaignAudit(scope: CampaignScope, signal: AbortSignal) {
  return apiRequest<CampaignAudit>(`${branchPath(scope)}/operator/audit`, { signal, cache: "no-store" });
}

export function loadDecisionExplanation(scope: CampaignScope, eventId: string, signal: AbortSignal) {
  return apiRequest<DecisionExplanation>(`${branchPath(scope)}/operator/audit/events/${encodeURIComponent(eventId)}`, { signal, cache: "no-store" });
}

export function callTool<T>(
  scope: CampaignScope, tool: string, parameters: Record<string, unknown>,
  options: { command?: boolean; signal?: AbortSignal } = {},
): Promise<ToolReceipt<T>> {
  return apiRequest(`${branchPath(scope)}/operator/tools/${encodeURIComponent(tool)}`, {
    method: "POST",
    cache: "no-store",
    signal: options.signal,
    body: JSON.stringify({
      idempotency_key: `campaign:${tool}:${crypto.randomUUID()}`,
      ...(options.command ? { run_id: scope.runId } : {}),
      parameters,
    }),
  });
}

export async function loadCampaign(worldId: string, signal: AbortSignal): Promise<CampaignSnapshot> {
  const { items: viewpoints, timeline } = await loadViewpoints(worldId, signal);
  const scope = { worldId, branchId: timeline.branch_id, runId: timeline.run?.run_id ?? null };
  const [inspect, current, grant] = await Promise.all([
    callTool<CampaignInspection>(scope, "world.inspect", {}, { signal }),
    apiRequest<CampaignSnapshot["current"]>(`${branchPath(scope)}/clock`, { signal, cache: "no-store" }),
    apiRequest<OperatorGrant>(`${worldPath(worldId)}/operator/principal`, { signal, cache: "no-store" }),
  ]);
  if (inspect.output.canonical_branch_id !== scope.branchId
      || inspect.output.continuation_epoch !== timeline.continuation_epoch) {
    throw new Error("The timeline changed while the campaign was loading. Refresh to open the current timeline.");
  }
  return { scope, timeline, viewpoints, inspection: inspect.output, current, grant };
}

export function setOperatorGrant(worldId: string, enabled: boolean, allowRevision: boolean) {
  return apiRequest<OperatorGrant>(`${worldPath(worldId)}/operator/principal`, {
    method: "PUT", body: JSON.stringify({ enabled, allow_revision: allowRevision }),
  });
}

export async function configureClock(snapshot: CampaignSnapshot, configuration: ClockConfiguration) {
  const previous = snapshot.current.clock;
  const actor = previous?.executor_actor_id ?? (snapshot.grant.enabled ? snapshot.grant.actor_id : null);
  if (!actor || !snapshot.scope.runId) throw new Error("Start a live run and assign a world clock executor first.");
  return callTool(snapshot.scope, "tabletop.clock.configure", {
    ...configuration, expected_epoch: previous?.epoch ?? 0,
    executor_actor_id: actor, wall_time: new Date().toISOString(),
  }, { command: true });
}

export async function listOperatorTasks(worldId: string, signal?: AbortSignal): Promise<OperatorTask[]> {
  try {
    return (await apiRequest<{ tasks: OperatorTask[] }>(tasksPath(worldId), { signal, cache: "no-store" })).tasks;
  } catch (error) {
    if (error instanceof ApiError && error.status === 404 && error.message === "not_found") {
      throw new Error("AI DM task history requires a durable campaign server.", { cause: error });
    }
    throw error;
  }
}

export function createOperatorTask(scope: CampaignScope, instruction: string, outcome: WorldOutcome | undefined, key: string) {
  if (!scope.runId) throw new Error("Start a live run before giving the AI DM an instruction.");
  return apiRequest<OperatorTask>(tasksPath(scope.worldId), {
    method: "POST",
    body: JSON.stringify({ instruction, outcome, idempotency_key: key, branch_id: scope.branchId, run_id: scope.runId }),
  });
}

export function changeOperatorTask(worldId: string, task: OperatorTask, action: "retry" | "cancel" | "clarification", answer?: { answer: string; outcome?: WorldOutcome }) {
  return apiRequest<OperatorTask>(`${tasksPath(worldId)}/${encodeURIComponent(task.task_id)}/${action}`, {
    method: "POST", ...(answer ? { body: JSON.stringify({ ...answer, expected_revision: task.revision }) } : {}),
  });
}

export function loadSpectatorStory(scope: CampaignScope, observer: string, signal?: AbortSignal) {
  return apiRequest<{ entries: { narration_id: string; text: string }[] }>(`${branchPath(scope)}/narration`, {
    method: "POST", cache: "no-store", signal,
    body: JSON.stringify({ run_id: scope.runId, audience: "SPECTATOR", observer_entity_id: observer, limit: 25 }),
  });
}

export async function loadOperatorInventory(scope: CampaignScope, signal: AbortSignal): Promise<OperatorTool[]> {
  return (await apiRequest<{ tools: OperatorTool[] }>(`${branchPath(scope)}/operator/tools`, { signal, cache: "no-store" })).tools;
}
