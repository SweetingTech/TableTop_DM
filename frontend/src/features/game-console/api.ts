import { ApiError, apiRequest } from "../../core/api/client";
import type { BranchSummary, EntitySummary, EventRecord, GameState, PerceivedScene, RunSummary, Sourced, ViewpointSummary } from "../../core/api/types";
import { DEMO_BRANCH_ID, DEMO_RUN_ID, demoGameState } from "../../core/demo/fixtures";
import { waitForScene, type SceneRefreshCursor } from "./sceneRefresh";

export type ControlMode = "HUMAN" | "AUTONOMOUS" | "PAUSED";
export type ControllerState = {
  epoch: number; mode: ControlMode; step: number; max_steps: number;
  last_error: string | null; next_due: string;
  disconnect_after_seconds?: number;
  presence_deadline_at?: string;
  handoff_reason?: "DISCONNECT_TIMEOUT";
  driver?: "A2A";
};
export type ControllerScope = { world: string; branch: string; run: string; entity: string };
export type ViewpointTimeline = {
  branch_id: string;
  continuation_epoch: number;
  run: { run_id: string; status: string } | null;
};

export async function loadViewpoints(worldId: string, signal?: AbortSignal) {
  const response = await apiRequest<{ items: ViewpointSummary[]; timeline: ViewpointTimeline }>(
    `/worlds/${encodeURIComponent(worldId)}/viewpoints`, { signal, cache: "no-store" },
  );
  if (!response?.timeline?.branch_id || !Number.isInteger(response.timeline.continuation_epoch)
      || !Array.isArray(response.items)) {
    throw new Error("The server did not provide the active timeline.");
  }
  return response;
}

export type CharacterRecap = {
  available: boolean;
  entries: { narration_id: string; text: string }[];
};
export type StandInProfile = { comparable_count: number; confidence: number; conflicts: string[] };

function characterPath(scope: ControllerScope): string {
  return `/worlds/${encodeURIComponent(scope.world)}/branches/${encodeURIComponent(scope.branch)}/entities/${encodeURIComponent(scope.entity)}`;
}
const controlPath = (scope: ControllerScope) => characterPath(scope) + "/control";

export function loadStandInProfile(scope: ControllerScope, signal?: AbortSignal) {
  return apiRequest<StandInProfile>(
    characterPath(scope) + `/behavior-profile?run_id=${encodeURIComponent(scope.run)}`, { signal, cache: "no-store" },
  );
}
export async function loadController(scope: ControllerScope, signal?: AbortSignal) {
  return apiRequest<{ control: ControllerState | null; disconnect_policy: string; a2a_origin?: string }>(
    controlPath(scope) + `?run_id=${encodeURIComponent(scope.run)}`, { signal, cache: "no-store" });
}
export function connectAgent(scope: ControllerScope, gameId: string, epoch: number, maxSteps: number) {
  return apiRequest<{ token: string; origin: string; epoch: number }>(controlPath(scope) + "/a2a", {
    method: "POST", cache: "no-store",
    body: JSON.stringify({ game_id: gameId, run_id: scope.run, expected_epoch: epoch, max_steps: maxSteps }),
  });
}
export async function handoffController(scope: ControllerScope, mode: ControlMode, epoch: number,
                                      maxSteps: number, idempotencyKey: string,
                                      disconnectAfterSeconds?: number | null) {
  return apiRequest<{ state: ControllerState }>(controlPath(scope), { method: "POST",
    body: JSON.stringify({ run_id: scope.run, mode, expected_epoch: epoch,
      max_steps: maxSteps, interval_ms: 1000, idempotency_key: idempotencyKey,
      disconnect_after_seconds: disconnectAfterSeconds }) });
}
export async function renewControllerPresence(scope: ControllerScope, epoch: number,
                                             signal?: AbortSignal) {
  return apiRequest<{ state: ControllerState }>(controlPath(scope) + "/presence", {
    method: "POST", signal, body: JSON.stringify({ run_id: scope.run, expected_epoch: epoch }),
  });
}
export async function loadCharacterRecap(scope: ControllerScope, signal?: AbortSignal) {
  try {
    return await apiRequest<CharacterRecap>(
      controlPath(scope) + `/recap?run_id=${encodeURIComponent(scope.run)}`, { signal, cache: "no-store" });
  } catch (error) {
    if (error instanceof ApiError && error.status === 409 && error.message === "character_context_pending") {
      throw new Error("Your character's recap is still updating. Try again in a moment.", { cause: error });
    }
    throw error;
  }
}

function normalizeEvent(raw: Record<string, unknown>): EventRecord {
  const payload = raw.payload && typeof raw.payload === "object" ? raw.payload as Record<string, unknown> : {};
  return {
    event_id: String(raw.event_id ?? raw.id ?? "event-unidentified"),
    source_event_id: raw.source_event_id ? String(raw.source_event_id) : undefined,
    event_type: String(raw.event_type ?? raw.type ?? "kernel.event"),
    actor_name: raw.actor_name ? String(raw.actor_name) : undefined,
    summary: String(raw.summary ?? payload.summary ?? payload.message ?? raw.event_type ?? "Event recorded"),
    created_at: String(raw.created_at ?? new Date(0).toISOString()),
    sequence: typeof raw.sequence === "number" ? raw.sequence : undefined,
    domain_tags: Array.isArray(raw.domain_tags) ? raw.domain_tags.map(String) : [],
    correlation_id: raw.correlation_id ? String(raw.correlation_id) : undefined,
    causation_id: raw.causation_id ? String(raw.causation_id) : null,
  };
}

export async function loadGameState(worldId: string, requestedViewpoint = "", cursor?: SceneRefreshCursor, signal?: AbortSignal): Promise<Sourced<GameState>> {
  if (!worldId) return { data: demoGameState, source: "demo", reason: "No live world is selected; deterministic demo data is shown." };
  const load = async (): Promise<GameState> => {
      const { items: viewpoints, timeline } = await loadViewpoints(worldId, signal);
      const branch: BranchSummary = {
        branch_id: timeline.branch_id, world_id: worldId, kind: "CANONICAL", name: "Canonical", status: "ACTIVE",
      };
      const run: RunSummary | null = timeline.run ? {
        ...timeline.run, world_id: worldId, branch_id: branch.branch_id, kind: "LIVE", name: "Live run",
      } : null;
      if (requestedViewpoint && !viewpoints.some((item) => item.entity_id === requestedViewpoint)) {
        throw new Error("This character is no longer available. Refresh or ask your DM to restore its assignment.");
      }
      const observer = viewpoints.find((item) => item.entity_id === requestedViewpoint) ?? viewpoints[0];
      if (!observer) {
        if (cursor) throw new Error("The assigned character is no longer available.");
        return {
          run,
          branch,
          continuation_epoch: timeline.continuation_epoch,
          entities: [],
          events: [],
          viewpoints,
          turn: 0,
          interaction_status: "ACTIVE",
        };
      }
      if (cursor && (cursor.world_id !== worldId || cursor.observer_entity_id !== observer.entity_id)) {
        throw new Error("The assigned world or character changed while refreshing.");
      }
      const activeCursor = cursor?.branch_id === branch.branch_id && (!cursor.run_id || cursor.run_id === run?.run_id)
        ? cursor : undefined;
      const path = `/worlds/${encodeURIComponent(worldId)}/branches/${encodeURIComponent(branch.branch_id)}/entities/${encodeURIComponent(observer.entity_id)}/scene`;
      const read = (readSignal?: AbortSignal) => apiRequest<PerceivedScene>(
        path + (activeCursor ? `?after_event_id=${encodeURIComponent(activeCursor.event_id)}` : "")
          + (run ? `${activeCursor ? "&" : "?"}run_id=${encodeURIComponent(run.run_id)}` : ""), { signal: readSignal, cache: "no-store" },
      );
      const scene = activeCursor ? await waitForScene(read, activeCursor, signal) : await read(signal);
      if (scene.world_id !== worldId || scene.branch_id !== branch.branch_id || scene.observer_entity_id !== observer.entity_id) {
        throw new Error("The server returned a scene for a different timeline or character.");
      }
      const entities: EntitySummary[] = scene.perceived_entities.map((entity) => ({
        entity_id: entity.entity_id,
        world_id: worldId,
        branch_id: branch.branch_id,
        name: entity.name ?? (entity.detail_level === "PRESENCE" ? "Distant figure" : "Unknown person"),
        entity_type: entity.apparent_type ?? "UNKNOWN",
        location: entity.position ? `(${entity.position.x}, ${entity.position.y}) · ${entity.position.zone_id}` : "Uncertain",
        health: entity.health ?? undefined,
        max_health: entity.max_health ?? undefined,
        status: entity.status ?? undefined,
        activity: entity.activity,
        trade_offers: entity.trade_offers,
        quest_offers: entity.quest_offers,
        quests: entity.quests,
        public_state: entity.position ?? undefined,
        knowledge_state: entity.knowledge_state,
        detail_level: entity.detail_level,
        position_confidence: entity.position_confidence,
      }));
      return {
        run,
        branch,
        continuation_epoch: timeline.continuation_epoch,
        entities,
        events: scene.recent_observations.map((observation) => normalizeEvent({
          event_id: observation.observation_id,
          event_type: observation.event_type,
          summary: observation.summary,
          created_at: observation.observed_at,
          source_event_id: observation.source_event_id,
        })),
        viewpoints,
        observer_entity_id: observer.entity_id,
        last_check: scene.last_check?.run_id === run?.run_id ? scene.last_check : undefined,
        dm_authorized: scene.dm_authorized,
        projection_version: scene.projection_version,
        experience_ready: scene.experience_ready,
        map_presentations: scene.map_presentations ?? [],
        turn: 0,
        interaction_status: "ACTIVE",
      };
    };
  return { data: await load(), source: "live" };
}

export type CommandAcknowledgement = { event_id: string; scene_refresh: SceneRefreshCursor | null };

export type CheckRequest = { goal: string; method: string; target_id?: string } | { withdraw: string };

export async function proposeCommand(
  worldId: string,
  command: string | CheckRequest,
  state: GameState,
  embodiedEntityId: string | undefined,
  controlEpoch?: number,
): Promise<Sourced<CommandAcknowledgement>> {
  if (!state.run || !state.branch || !embodiedEntityId) {
    throw new Error("Select an assigned character and start a live run before acting.");
  }
  const parsed: ParsedCommand = typeof command === "string" ? parseCommand(command, state)
    : "withdraw" in command
      ? { commandType: "tabletop.check.withdraw", parameters: { attempt_id: command.withdraw, participant_id: embodiedEntityId } }
      : { commandType: "tabletop.check.attempt", parameters: { goal: command.goal, method: command.method, target_id: command.target_id, ask_dm: true } };
  const result = await apiRequest<{
    result: { accepted: boolean }; event: { event_id: string }; scene_refresh?: SceneRefreshCursor | null;
  }>("/commands", {
        method: "POST",
        body: JSON.stringify({
          command_type: parsed.commandType,
          world_id: worldId,
          branch_id: state.branch?.branch_id ?? DEMO_BRANCH_ID,
          run_id: state.run?.run_id ?? DEMO_RUN_ID,
          embodied_entity_id: embodiedEntityId,
          parameters: parsed.parameters,
          seed: parsed.seed,
          idempotency_key: `console:${crypto.randomUUID()}`,
          control_epoch: controlEpoch,
        }),
      }).catch((error: unknown) => {
        if (error instanceof ApiError && error.payload && typeof error.payload === "object" && "error" in error.payload) {
          const code = String(error.payload.error);
          if (code === "character_context_pending") throw new Error("Your character's observations are updating. Wait for synchronization, then try again.");
          if (code === "BodyActionPending") throw new Error("This character is still finishing an action. Wait for the world clock to advance, then refresh before acting.");
          if (code === "BodyIncapacitated") throw new Error("This character cannot act in its current physical state. Refresh the scene and check its health and conditions.");
          if (code === "WorldClockPaused") throw new Error("The world clock is paused. Ask your DM to resume it before continuing autonomous actions.");
        }
        if (error instanceof ApiError && [403, 409].includes(error.status)) {
          throw new Error("Control or scene access changed. Refresh the scene and take control before trying again; ask your DM if the assignment was removed.");
        }
        if (error instanceof ApiError && error.status === 400) {
          throw new Error("The action was rejected. Refresh and check your character's position, resources and target before trying again.");
        }
        throw error;
      });
  if (!result.result.accepted) throw new Error("The action was not accepted.");
  const sceneRefresh = result.scene_refresh ? { ...result.scene_refresh, run_id: state.run.run_id } : null;
  return { data: { event_id: result.event.event_id, scene_refresh: sceneRefresh }, source: "live" };
}

type ParsedCommand = {
  commandType: string;
  parameters: Record<string, unknown>;
  seed?: number;
};

function resolveEntity(reference: string, state: GameState): string {
  const folded = reference.toLocaleLowerCase();
  const match = state.entities.find(
    (entity) =>
      entity.entity_id === reference || entity.name.toLocaleLowerCase() === folded,
  );
  if (!match) throw new Error(`Unknown target entity: ${reference}`);
  return match.entity_id;
}

function stableSeed(text: string): number {
  let value = 2166136261;
  for (const character of text) {
    value ^= character.charCodeAt(0);
    value = Math.imul(value, 16777619);
  }
  return value >>> 0;
}

export function parseCommand(command: string, state: GameState): ParsedCommand {
  const text = command.trim();
  if (!text.startsWith("/")) {
    return { commandType: "tabletop.dialogue.speak", parameters: { text, volume: "NORMAL", language: "common" } };
  }
  const [verb = "", ...parts] = text.slice(1).trim().split(/\s+/);
  switch (verb.toLocaleLowerCase()) {
    case "move": {
      const directions: Record<string, [number, number]> = {
        north: [0, -1], south: [0, 1], east: [1, 0], west: [-1, 0],
      };
      const direction = directions[(parts[0] ?? "").toLocaleLowerCase()];
      const [dx, dy] = direction ?? [Number(parts[0]), Number(parts[1])];
      if (![dx, dy].every((value) => Number.isInteger(value) && Math.abs(value) <= 1) || (dx === 0 && dy === 0)) {
        throw new Error("Use /move north|south|east|west or /move <dx> <dy> with -1..1");
      }
      return { commandType: "tabletop.spatial.move", parameters: { dx, dy } };
    }
    case "attack": {
      if (!parts[0]) throw new Error("Use /attack <entity name or id>");
      return {
        commandType: "tabletop.combat.attack",
        parameters: { target_id: resolveEntity(parts.join(" "), state) },
        seed: stableSeed(`${state.run?.run_id ?? "run"}:${text}`),
      };
    }
    case "guard": {
      if (parts.length) throw new Error("Use /guard with no parameters");
      return { commandType: "tabletop.combat.guard", parameters: {} };
    }
    case "stabilize": {
      if (!parts.length) throw new Error("Use /stabilize <perceived target name or id>");
      return { commandType: "tabletop.combat.stabilize", parameters: {
        target_id: resolveEntity(parts.join(" "), state) } };
    }
    case "rest": {
      const kind = (parts[0] ?? "").toUpperCase();
      if (parts.length !== 1 || !["SHORT", "LONG"].includes(kind)) {
        throw new Error("Use /rest short|long");
      }
      return { commandType: "tabletop.rest.start", parameters: { kind } };
    }
    case "equip": {
      const weaponId = (parts[0] ?? "").toUpperCase();
      if (parts.length !== 1 || !["UNARMED", "SHORTSWORD", "SPEAR"].includes(weaponId)) {
        throw new Error("Use /equip UNARMED|SHORTSWORD|SPEAR");
      }
      return { commandType: "tabletop.equipment.equip", parameters: { weapon_id: weaponId } };
    }
    case "quest": {
      const [action, questId = ""] = parts;
      const operation = (action ?? "").toLocaleLowerCase();
      if (parts.length !== 2 || !["accept", "status", "claim"].includes(operation)
        || !/^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i.test(questId)) {
        throw new Error("Use /quest accept|status|claim <quest id>");
      }
      return { commandType: `tabletop.quest.${operation === "status" ? "advance" : operation}`,
        parameters: { quest_id: questId } };
    }
    case "trade":
    case "withdraw": {
      const offerId = parts[0] ?? "";
      const quantity = parts[1] === undefined ? 1 : Number(parts[1]);
      const trade = verb.toLocaleLowerCase() === "trade";
      if (!/^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i.test(offerId)
        || parts.length < 1 || parts.length > (trade ? 2 : 1)
        || !Number.isInteger(quantity) || quantity < 1 || quantity > 100000) {
        throw new Error(trade ? "Use /trade <offer id> [quantity]" : "Use /withdraw <offer id>");
      }
      return { commandType: trade ? "tabletop.economy.trade" : "tabletop.economy.withdraw_offer",
        parameters: trade ? { offer_id: offerId, quantity } : { offer_id: offerId } };
    }
    case "offer": {
      const side = (parts.shift() ?? "").toUpperCase();
      const priceText = parts.pop() ?? "";
      const quantityText = parts.pop() ?? "";
      const item = parts.join(" ");
      const quantity = Number(quantityText), unitPrice = Number(priceText);
      if (!["BUY", "SELL"].includes(side) || !/^[A-Za-z0-9][A-Za-z0-9 _-]{0,119}$/.test(item)
        || !/^\d+$/.test(priceText) || !/^\d+$/.test(quantityText)
        || !Number.isInteger(quantity) || quantity < 1 || quantity > 100000
        || !Number.isInteger(unitPrice) || unitPrice < 0 || unitPrice > 1000000) {
        throw new Error("Use /offer buy|sell <item> <quantity> <unit price>");
      }
      return { commandType: "tabletop.economy.offer", parameters: { side, item, quantity, unit_price: unitPrice } };
    }
    case "invoke": {
      const spellId = (parts.shift() ?? "").toUpperCase();
      if (!["ARCANE_BOLT", "MEND"].includes(spellId) || !parts.length) {
        throw new Error("Use /invoke ARCANE_BOLT|MEND <perceived target name or id>");
      }
      return { commandType: "tabletop.magic.invoke", parameters: {
        spell_id: spellId, target_id: resolveEntity(parts.join(" "), state) } };
    }
    case "cast": {
      const spellId = (parts.shift() ?? "").toUpperCase();
      if (!["ARCANE_BOLT", "MEND"].includes(spellId) || !parts.length) {
        throw new Error("Use /cast ARCANE_BOLT|MEND <perceived target name or id>");
      }
      return { commandType: "tabletop.magic.cast", parameters: {
        spell_id: spellId, target_id: resolveEntity(parts.join(" "), state) } };
    }
    default:
      throw new Error("Unsupported command. Use /move, /attack, /guard, /stabilize, /rest, /equip, /trade, /offer, /withdraw, /quest, /cast, /invoke, or type dialogue.");
  }
}
