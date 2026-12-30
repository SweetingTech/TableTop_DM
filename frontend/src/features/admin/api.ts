import { apiRequest, unpackItems } from "../../core/api/client";
import type { CurrentUser, UserProfile } from "../auth/types";

export type ProviderKind = "OLLAMA" | "LM_STUDIO" | "OPENROUTER" | "CUSTOM";
export type ProviderRole = "operator" | "creation" | "dialogue" | "deliberation";
export type ProviderDetails = {
  name: string;
  kind: ProviderKind;
  base_url: string;
  model: string;
  roles: ProviderRole[];
};
export type ProviderProfile = ProviderDetails & { id: string; has_key: boolean };
export type ProviderSettingsData = {
  enabled: boolean;
  presets: Record<Exclude<ProviderKind, "CUSTOM">, string>;
  items: ProviderProfile[];
};

const providers = "/admin/ai-providers";
export type LanternAction = "new" | "prepare" | "start" | "hour" | "shipment" | "escort" | "pause" | "rally" | "retire" | "continue" | "restore" | "routes";
export type Traveller = { name: string; hp: number; x: number; y: number };
export type Receipt = {id: number; at: string; name: string; text: string; kind: string; heardBy?: string[];
  position?: {x:number; y:number}};
export type LedgerLine = Receipt & {n:number; phase:string};
export type Replay = {id:string; sites:Record<string, number[]>; total:number; opening:Traveller[];
  events:(LedgerLine & {roster: Traveller[]})[]};
export type LedgerPage = {items:LedgerLine[]; more:boolean};
export type LanternState = {
  enabled: boolean;
  environment?: {router: boolean; dm: string; player: string; local: string; studio?: string};
  audit?: Record<string,{model: string; runtime: "HOSTED_LLM" | "LOCAL_LLM"; fallback?: boolean}>;
  pause_at?: string;
  shipment_started?: boolean;
  speech_turns?: boolean;
  running: boolean;
  pending: string[];
  id?: string;
  session?: string;
  chapter?: number;
  previous_sheet?: string;
  phase?: string;
  status?: string;
  seconds?: number;
  models?: Record<string, string>;
  secondary?: Record<string, string>;
  local_only?: string[];
  model_health?: Record<string,Record<string,{
    model:string; attempts:number; failures:number; reasons:Record<string,number>; retry_at:number;
  }>>;
  errors?: Record<string, string>;
  roster?: Traveller[];
  feed?: Receipt[];
  sites?: Record<string,number[]>;
  entries?:number;
  archives?:{id:string; created:string; entries:number; phase:string; saved?:boolean}[];
  memory?:{recent:number; notes:{first:number; last:number; phase:string; counts:string; highlights:string[]}[]};
  sheet?: string;
};
const lantern = "/admin/lantern";

export function replayLantern(replay:string, cursor:number, signal:AbortSignal) {
  return apiRequest<Replay>(lantern + "?" + new URLSearchParams({replay,cursor:String(cursor)}),
    {cache:"no-store",signal});
}

export function searchLantern(replay:string, q:string, before:number, signal:AbortSignal) {
  return apiRequest<LedgerPage>(lantern + "/search",
    {method:"POST", body:JSON.stringify({table:replay,query:q,before}),cache:"no-store",signal});
}

export function getLantern(signal: AbortSignal) {
  return apiRequest<LanternState>(lantern, { cache: "no-store", signal });
}

export function controlLantern(action: LanternAction, table = "", models?: Record<string,string>, free?: boolean,
  session?: string, target?: string, secondary?: Record<string,string>) {
  return apiRequest<LanternState>(lantern, {
    method: "POST", cache: "no-store", body: JSON.stringify({action, table, models, free, session, target, secondary}),
  });
}

export function collectKey(table: string, seat: string) {
  return apiRequest<{ token: string }>(lantern, {
    method: "POST", cache: "no-store", body: JSON.stringify({action: "claim", table, seat}),
  });
}
const providerPath = (id: string) => `${providers}/${encodeURIComponent(id)}`;

export function loadProviders() {
  return apiRequest<ProviderSettingsData>(providers, { cache: "no-store" });
}

export function saveProvider(input: ProviderDetails & { api_key?: string }, id?: string) {
  return apiRequest<ProviderProfile>(id ? providerPath(id) : providers, {
    method: id ? "PUT" : "POST", cache: "no-store", body: JSON.stringify(input),
  });
}

export function deleteProvider(id: string) {
  return apiRequest<void>(providerPath(id), { method: "DELETE", cache: "no-store" });
}

export function testProvider(id: string) {
  return apiRequest<{ ok: boolean }>(`${providerPath(id)}/test`, {
    method: "POST", cache: "no-store", body: "{}",
  });
}

export type AuditEntry = {
  actor_user_id: string | null;
  target_user_id: string | null;
  event_type: string;
  occurred_at: string;
};

export async function auditHistory(): Promise<AuditEntry[]> {
  return unpackItems(await apiRequest<{ items: AuditEntry[] }>("/admin/audit"));
}

export async function listUsers(): Promise<CurrentUser[]> {
  return unpackItems(await apiRequest<CurrentUser[] | { items?: CurrentUser[] }>("/admin/users"));
}

export async function createUser(input: {
  username: string;
  temporary_password: string;
  profile: UserProfile;
}): Promise<CurrentUser> {
  return (
    await apiRequest<{ user: CurrentUser }>("/admin/users", {
      method: "POST",
      body: JSON.stringify(input),
    })
  ).user;
}

export async function updateUser(
  userId: string,
  input: { username?: string; is_active?: boolean; profile?: UserProfile },
): Promise<CurrentUser> {
  return (
    await apiRequest<{ user: CurrentUser }>(`/admin/users/${userId}`, {
      method: "PATCH",
      body: JSON.stringify(input),
    })
  ).user;
}

export async function setGlobalRoles(userId: string, roles: string[]): Promise<CurrentUser> {
  return (
    await apiRequest<{ user: CurrentUser }>(`/admin/users/${userId}/roles`, {
      method: "PUT",
      body: JSON.stringify({ roles }),
    })
  ).user;
}

export async function setWorldRoles(
  userId: string,
  worldId: string,
  roles: string[],
): Promise<CurrentUser> {
  return (
    await apiRequest<{ user: CurrentUser }>(`/admin/users/${userId}/worlds/${worldId}/roles`, {
      method: "PUT",
      body: JSON.stringify({ roles }),
    })
  ).user;
}

export async function resetPassword(userId: string, temporaryPassword: string): Promise<void> {
  await apiRequest<void>(`/admin/users/${userId}/password`, {
    method: "PUT",
    body: JSON.stringify({ temporary_password: temporaryPassword }),
  });
}

export async function deleteUser(userId: string): Promise<void> {
  await apiRequest<void>(`/admin/users/${userId}`, { method: "DELETE" });
}
