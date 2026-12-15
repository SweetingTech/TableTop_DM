import { apiRequest, unpackItems } from "../../core/api/client";
import type { WorldRoleGrant } from "../auth/types";
import type { HostedGame } from "../player/api";

export type HostedSession = {
  session_id: string;
  game_id: string;
  title: string;
  scheduled_for?: string | null;
  status: string;
  public_notes: string;
  dm_notes?: string | null;
  started_at?: string | null;
  ended_at?: string | null;
};

export async function listGames(): Promise<HostedGame[]> {
  return unpackItems(await apiRequest<HostedGame[] | { items?: HostedGame[] }>("/games?view=dm"));
}

export async function createGame(input: Record<string, unknown>): Promise<HostedGame> {
  return apiRequest<HostedGame>("/dm/games", { method: "POST", body: JSON.stringify(input) });
}

export async function updateGame(gameId: string, input: Record<string, unknown>): Promise<HostedGame> {
  return apiRequest<HostedGame>(`/dm/games/${gameId}`, { method: "PATCH", body: JSON.stringify(input) });
}

export type RosterUser = {
  user_id: string;
  profile: { display_name: string };
  world_roles: WorldRoleGrant[];
};

export async function eligibleUsers(worldId: string): Promise<RosterUser[]> {
  return unpackItems(await apiRequest<{ items: RosterUser[] }>(`/dm/worlds/${worldId}/eligible-users`));
}

export type MembershipRole = "PLAYER" | "CO_DM";
export type MemberInput = {
  user_id: string;
  membership_role: MembershipRole;
  character_id?: string | null;
  status: string;
};

export type AssignableCharacter = {
  character_id: string;
  name: string;
  class_name: string;
  level: number;
  status: string;
};

export async function assignableCharacters(gameId: string, userId: string): Promise<AssignableCharacter[]> {
  return unpackItems(await apiRequest<{ items: AssignableCharacter[] }>(
    `/dm/games/${encodeURIComponent(gameId)}/users/${encodeURIComponent(userId)}/characters`,
  ));
}

export async function setMember(gameId: string, input: MemberInput): Promise<HostedGame> {
  return apiRequest<HostedGame>(`/dm/games/${gameId}/members`, { method: "PUT", body: JSON.stringify(input) });
}

export async function removeMember(gameId: string, userId: string): Promise<void> {
  await apiRequest<void>(`/dm/games/${gameId}/members/${userId}`, { method: "DELETE" });
}

export type AgentRequest = {
  request_id: string;
  display_name: string;
  provider: "A2A" | "LOCAL" | "HOSTED";
};

export type AgentSeat = AgentRequest & {
  user_id: string;
  model: string;
  status: "WAITING" | "READY" | "PAUSED";
  character: null | {
    name: string;
    species: string;
    class_name: string;
    background: string;
    level: number;
    ability_scores: Record<string, number>;
    maximum_hit_points: number;
    armor_class: number;
    backstory: string;
    motive: string;
    bond: string;
    rolls: { hp_die: number; armor_die: number };
  };
};

export type AgentRoster = { origin: string; local_model: string; hosted_model?: string; items: AgentSeat[] };

export function listAgentSeats(gameId: string) {
  return apiRequest<AgentRoster>(`/dm/games/${encodeURIComponent(gameId)}/ai-players`, { cache: "no-store" });
}

export function addAgentSeat(gameId: string, input: AgentRequest) {
  return apiRequest<{ origin: string; token?: string; seat: AgentSeat }>(
    `/dm/games/${encodeURIComponent(gameId)}/ai-players`,
    { method: "POST", cache: "no-store", body: JSON.stringify(input) },
  );
}

export async function listSessions(gameId: string, view: "player" | "dm" = "dm"): Promise<HostedSession[]> {
  return unpackItems(await apiRequest<HostedSession[] | { items?: HostedSession[] }>(`/games/${gameId}/sessions?view=${view}`));
}

export async function createSession(gameId: string, input: Record<string, unknown>): Promise<HostedSession> {
  return apiRequest<HostedSession>(`/dm/games/${gameId}/sessions`, { method: "POST", body: JSON.stringify(input) });
}

export async function updateSession(gameId: string, sessionId: string, input: Record<string, unknown>): Promise<HostedSession> {
  return apiRequest<HostedSession>(`/dm/games/${gameId}/sessions/${sessionId}`, { method: "PATCH", body: JSON.stringify(input) });
}

export async function finishSession(gameId: string, sessionId: string): Promise<HostedSession> {
  return apiRequest<HostedSession>(`/dm/games/${gameId}/sessions/${sessionId}/finish`, {
    method: "POST", body: "{}",
  });
}

export async function continueSession(gameId: string, sessionId: string): Promise<HostedSession> {
  return apiRequest<HostedSession>(`/dm/games/${gameId}/sessions/${sessionId}/continue`, {
    method: "POST", body: "{}",
  });
}
