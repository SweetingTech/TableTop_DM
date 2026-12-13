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
