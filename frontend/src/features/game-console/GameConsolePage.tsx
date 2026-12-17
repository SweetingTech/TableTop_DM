import { useCallback, useLayoutEffect, useMemo, useRef, useState } from "react";
import { Crosshair, Map, MessageSquare, RefreshCw, Send, Swords } from "lucide-react";
import { useAppContext } from "../../app/AppContext";
import { DefinitionList, PageHeader, Panel, Status } from "../../components/ui/Primitives";
import { EmptyState, ErrorState, LoadingState, SourceNotice } from "../../components/ui/States";
import type { EntitySummary, QuestSummary } from "../../core/api/types";
import { proposeCommand, type CheckRequest, type CommandAcknowledgement, type ControlMode } from "./api";
import ControlPanel from "./ControlPanel";
import { entityMapPosition, mapLayout } from "./mapPosition";
import { uniqueObservations } from "./sceneRefresh";
import { useConsoleScene } from "./useConsoleScene";

export default function GameConsolePage() {
  const { activeWorldId } = useAppContext();
  return <WorldConsole key={activeWorldId} activeWorldId={activeWorldId} />;
}

function WorldConsole({ activeWorldId }: { activeWorldId: string }) {
  const [selectedEntityId, setSelectedEntityId] = useState("");
  const [selectionEpoch, setSelectionEpoch] = useState(0);
  function choose(entityId: string) { setSelectedEntityId(entityId); setSelectionEpoch(value => value + 1); }
  return <SceneConsole key={`${selectedEntityId}:${selectionEpoch}`} activeWorldId={activeWorldId}
    selectedEntityId={selectedEntityId} onViewpointChange={choose} />;
}

function QuestObjectives({ quest, showProgress }: { quest: QuestSummary; showProgress: boolean }) {
  const alternatives = quest.alternate_approaches ?? [];
  const approaches = [{ title: "Main approach", objectives: quest.objectives }, ...alternatives];
  const requirements = Object.entries(quest.required_items ?? {});

  return <>
    {requirements.length ? <>
      <p>Required items to accept</p>
      <ul aria-label="Required items">{requirements.map(([item, count]) =>
        <li key={item}>{count} {item}</li>,
      )}</ul>
    </> : null}
    {alternatives.length ? <p>Complete one approach.</p> : null}
    {approaches.map((approach, index) => <div key={`${approach.title}:${index}`}>
      {alternatives.length ? <h5>{approach.title}</h5> : null}
      <ul aria-label={`${approach.title} objectives`}>{approach.objectives.map((objective, objectiveIndex) =>
        <li key={objectiveIndex}>{objective.description} · {showProgress || objective.progress
          ? `${objective.progress} / ${objective.target}` : `${objective.target} needed`}</li>,
      )}</ul>
    </div>)}
  </>;
}

function SceneConsole({ activeWorldId, selectedEntityId, onViewpointChange }: {
  activeWorldId: string; selectedEntityId: string; onViewpointChange: (entityId: string) => void;
}) {
  const [lastAction, setLastAction] = useState<{ timeline: string; receipt: CommandAcknowledgement } | null>(null);
  const resource = useConsoleScene(activeWorldId, selectedEntityId, lastAction?.receipt ?? null);
  const { timeline } = resource;
  if (resource.data && lastAction && lastAction.timeline !== timeline) setLastAction(null);
  return <TimelineConsole key={timeline + ":" + selectedEntityId} activeWorldId={activeWorldId} selectedEntityId={selectedEntityId}
    onViewpointChange={onViewpointChange} resource={resource}
    accepted={lastAction?.timeline === timeline ? lastAction.receipt : null}
    onAccepted={receipt => setLastAction({ timeline, receipt })} />;
}

function TimelineConsole({ activeWorldId, selectedEntityId, onViewpointChange, resource, accepted, onAccepted }: {
  activeWorldId: string;
  selectedEntityId: string;
  onViewpointChange: (entityId: string) => void;
  resource: ReturnType<typeof useConsoleScene>;
  accepted: CommandAcknowledgement | null;
  onAccepted: (receipt: CommandAcknowledgement) => void;
}) {
  const scopeEpoch = useRef(0);
  const commandInput = useRef<HTMLTextAreaElement | null>(null);
  const refreshButton = useRef<HTMLButtonElement | null>(null);
  const restoreFocus = useRef<"command" | "refresh" | null>(null);
  useLayoutEffect(() => () => {
    scopeEpoch.current += 1;
  }, []);
  useLayoutEffect(() => {
    if (resource.loading || resource.error || !restoreFocus.current) return;
    const target = restoreFocus.current === "command" ? commandInput.current : refreshButton.current;
    target?.focus();
    restoreFocus.current = null;
  }, [resource.loading, resource.error, resource.data]);
  const [focusedEntityId, setFocusedEntityId] = useState("");
  const [mapZone, setMapZone] = useState("");
  const [command, setCommand] = useState("");
  const [goal, setGoal] = useState("");
  const [method, setMethod] = useState("");
  const [target, setTarget] = useState("");
  const [sending, setSending] = useState(false);
  const [commandError, setCommandError] = useState("");
  const [controlMode, setControlMode] = useState<ControlMode | "UNAVAILABLE">("HUMAN");
  const [controlEpoch, setControlEpoch] = useState<number | undefined>();
  const previousStep = useRef<number | null>(null);
  const updateController = useCallback((mode: ControlMode | "UNAVAILABLE", epoch?: number) => {
    setControlMode(mode); setControlEpoch(epoch);
  }, []);
  const reloadScene = resource.reload;
  const refreshProgress = useCallback((step: number) => {
    const advanced = previousStep.current !== null && step > previousStep.current;
    previousStep.current = step;
    if (advanced) reloadScene();
  }, [reloadScene]);
  const game = resource.data?.data;
  const selectedViewpointId = selectedEntityId || game?.observer_entity_id || "";
  const selectedViewpoint = game?.viewpoints?.find((item) => item.entity_id === selectedViewpointId);
  const personalQuests = game?.entities.find((entity) => entity.entity_id === selectedViewpointId)?.quests ?? [];
  const ownedViewpoint = Boolean(selectedViewpoint) && selectedViewpoint?.can_act !== false && resource.data?.source === "live";
  const canAct = ownedViewpoint && Boolean(game?.run) && controlMode === "HUMAN" && !resource.syncError && game?.experience_ready !== false;
  const selected = game?.entities.find((entity) => entity.entity_id === focusedEntityId)
    ?? game?.entities.find((entity) => entity.entity_id === selectedViewpointId)
    ?? game?.entities[0]
    ?? null;
  const events = useMemo(() => uniqueObservations(game?.events ?? []), [game?.events]);
  const zones = Array.from(new Set((game?.entities ?? []).flatMap(entity =>
    entity.public_state ? [String(entity.public_state.zone_id ?? "world")] : []))).sort();
  const ownZone = String(game?.entities.find(entity => entity.entity_id === selectedViewpointId)?.public_state?.zone_id ?? "world");
  const zone = zones.includes(mapZone) ? mapZone : zones.includes(ownZone) ? ownZone : zones[0] ?? "world";
  const mapEntities = (game?.entities ?? []).filter(entity => entity.public_state && String(entity.public_state.zone_id ?? "world") === zone);
  const presentation = game?.map_presentations?.find(item => item.zone_id === zone);
  const layout = mapLayout(mapEntities, presentation);

  async function submitCommand(event: React.FormEvent) {
    event.preventDefault();
    await send(command.trim());
  }

  async function send(text: string | CheckRequest) {
    if (!text || !game || !canAct || sending) return;
    const submittedScope = scopeEpoch.current;
    setSending(true);
    setCommandError("");
    try {
      const result = await proposeCommand(activeWorldId, text, game, selectedViewpointId || undefined, controlEpoch);
      if (submittedScope !== scopeEpoch.current) return;
      onAccepted(result.data);
      if (typeof text === "string") {
        setCommand("");
        restoreFocus.current = "command";
      } else {
        restoreFocus.current = "refresh";
      }
      resource.reload();
    } catch (error) {
      if (submittedScope !== scopeEpoch.current) return;
      setCommandError(error instanceof Error ? error.message : "Command proposal failed");
    } finally {
      if (submittedScope === scopeEpoch.current) setSending(false);
    }
  }

  if (resource.loading) return <LoadingState label={accepted ? "Action accepted. Updating your scene…" : "Loading live world"} />;
  if (resource.error) return <div><ErrorState message={accepted ? `Action was accepted. ${resource.error} Retry the scene refresh; do not resend the action.` : resource.error} retry={resource.reload} /><button className="button" type="button" onClick={() => onViewpointChange("")}>Choose assigned character</button></div>;
  if (!game) return <EmptyState title="No world state" detail="Create a world and start a live run in Control Plane." />;

  return (
    <div className="page game-page">
      <SourceNotice source={resource.data?.source ?? "live"} reason={resource.data?.reason} />
      {resource.syncError ? <div role="status" className="field-error">{resource.syncError} <button className="button" type="button" onClick={() => onViewpointChange("")}>Choose assigned character</button></div> : null}
      <PageHeader
        title="Game Console"
        description="See and hear only what the selected embodied character can perceive, then submit typed proposals."
        actions={<><Status value={game.interaction_status} /><button ref={refreshButton} className="button" type="button" onClick={() => { restoreFocus.current = "refresh"; resource.reload(); }}><RefreshCw size={15} />Refresh</button></>}
      />
      {ownedViewpoint && game.branch && game.run ? <ControlPanel
        key={`${game.branch.branch_id}:${game.run.run_id}:${selectedViewpointId}`}
        scope={{ world: activeWorldId, branch: game.branch.branch_id, run: game.run.run_id, entity: selectedViewpointId }}
        onModeChange={updateController} onProgress={refreshProgress} /> : null}
      <div className="game-grid">
        <Panel title={`Perceived ${presentation?.name ?? zone}`} meta={<span>Projection {game.projection_version ?? "—"}</span>} className="map-panel">
          {zones.length > 1 ? <label className="map-zone">Map zone<select value={zone} onChange={event => setMapZone(event.target.value)}>{zones.map(item => <option key={item} value={item}>{game.map_presentations?.find(map => map.zone_id === item)?.name ?? item}</option>)}</select></label> : null}
          <div className={`map-stage ${layout.imagePath ? "" : "coordinate-grid"}`} style={layout.imagePath ? undefined : { backgroundSize: `${100 / (layout.bounds.max_x - layout.bounds.min_x + 1)}% ${100 / (layout.bounds.max_y - layout.bounds.min_y + 1)}%` }} aria-label={`Perception-scoped tactical map of ${presentation?.name ?? zone}`}>
            {layout.imagePath ? <img src={layout.imagePath} alt={`Map of ${presentation?.name ?? zone}`} /> : null}
            {mapEntities.map((entity) => {
              const position = entityMapPosition(entity, layout.bounds);
              return position ? (
              <button
                className={`map-token ${entity.entity_id === selected?.entity_id ? "selected" : ""} ${entity.detail_level?.toLowerCase() ?? ""}`}
                key={entity.entity_id}
                style={position}
                type="button"
                aria-label={`Inspect ${entity.name} on map`}
                onClick={() => setFocusedEntityId(entity.entity_id)}
              >{entity.name.slice(0, 1)}</button>
              ) : null;
            })}
            <span className="map-coordinates">Grid x {layout.bounds.min_x}…{layout.bounds.max_x}, y {layout.bounds.min_y}…{layout.bounds.max_y}{layout.autoScaled ? " · visible positions" : ""}</span>
          </div>
        </Panel>
        <Panel title="Perceived entities" meta={<span>{game.entities.length} perceived</span>} className="entity-panel">
          <div className="selection-list compact" role="listbox" aria-label="Perceived entities">
            {game.entities.map((entity) => <EntityRow key={entity.entity_id} entity={entity} selected={entity.entity_id === selected?.entity_id} onSelect={() => setFocusedEntityId(entity.entity_id)} />)}
          </div>
          {selected ? <div className="entity-detail"><DefinitionList items={[["Type", selected.entity_type], ["Location", selected.location ?? "Unknown"], ["Status", <Status value={selected.status ?? "UNKNOWN"} />], ["Health", selected.health === undefined ? "—" : `${selected.health} / ${selected.max_health ?? "—"}`]]} /></div> : null}
          {selected?.quest_offers?.length ? <section aria-label="Offered quests">
            <h3>Offered quests</h3>
            {selected.quest_offers.map((quest) => <article key={quest.quest_id}>
              <h4>{quest.title}</h4><p>{quest.description}</p>
              <QuestObjectives quest={quest} showProgress={false} />
              <p>Reward: {quest.reward_gold} gold{Object.entries(quest.reward_items).map(([item, count]) => ` · ${count} ${item}`).join("")}</p>
              <button type="button" className="button secondary" disabled={!canAct || sending} onClick={() => {
                setCommand(`/quest accept ${quest.quest_id}`); commandInput.current?.focus();
              }}>Accept {quest.title}</button>
            </article>)}
          </section> : null}
          {personalQuests.length ? <section aria-label="Personal quest journal">
            <h3>Your quests</h3>
            {personalQuests.map((quest) => <article key={quest.quest_id}>
              <h4>{quest.title}</h4><p>{({ ACTIVE: "In progress", READY: "Ready for reward", CLAIMED: "Reward received", CANCELLED: "Withdrawn", OFFERED: "Offered" })[quest.status]}</p>
              <QuestObjectives quest={quest} showProgress />
              {quest.status === "READY" ? <button type="button" className="button secondary" disabled={!canAct || sending} onClick={() => {
                setCommand(`/quest claim ${quest.quest_id}`); commandInput.current?.focus();
              }}>Claim reward for {quest.title}</button> : null}
            </article>)}
          </section> : null}
          {selected?.trade_offers?.length ? <section aria-label="Trade offers">
            <h3>Trade offers</h3>
            <p>Choose an offer to prepare a command, then send it below.</p>
            {selected.trade_offers.map((offer) => <div key={offer.offer_id}>
              <p>{offer.quantity} {offer.item} available · {offer.unit_price} gold each</p>
              <button type="button" className="button secondary" disabled={!canAct || sending} onClick={() => {
                setCommand(selected.entity_id === selectedViewpointId ? `/withdraw ${offer.offer_id}` : `/trade ${offer.offer_id} 1`);
                commandInput.current?.focus();
              }}>{selected.entity_id === selectedViewpointId ? `Withdraw ${offer.item} offer` : `${offer.side === "SELL" ? "Buy" : "Sell"} ${offer.item} for ${offer.unit_price} gold`}</button>
            </div>)}
          </section> : null}
        </Panel>
        <Panel title="Observation feed" meta={<span>{events.length} perceived events</span>} className="event-panel">
          {events.length ? <div className="event-feed">{events.map((item) => <article className="event-row" key={item.event_id}><time>{new Date(item.created_at).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}</time><span className="event-icon">{item.event_type.includes("dialogue") ? <MessageSquare size={14} /> : item.event_type.includes("movement") ? <Map size={14} /> : <Swords size={14} />}</span><div><strong>{item.actor_name ?? item.event_type}</strong><p>{item.summary}</p></div></article>)}</div> : <EmptyState title="No visible events" detail="Visible ledger events will appear here." />}
        </Panel>
        <Panel title="Command composer" meta={<span>Embodied proposal</span>} className="command-panel">
          <form className="command-form" onSubmit={submitCommand}>
            <label>Embodied viewpoint<select value={selectedViewpointId} onChange={(event) => onViewpointChange(event.target.value)}>{(game.viewpoints ?? []).map((entity) => <option key={entity.entity_id} value={entity.entity_id}>{entity.name}{entity.can_act === false ? " · inspect only" : ""}</option>)}</select></label>
            <label>Command or dialogue<textarea aria-label="Command or dialogue" ref={commandInput} value={command} onChange={(event) => setCommand(event.target.value)} placeholder="/move north, /attack Dockmaster Vale, /cast MEND Aster Vale, or speak naturally" rows={4} /></label>
            {!canAct ? <p className="field-error" role="status">{resource.syncError ? "Wait for scene synchronization before acting." : game.experience_ready === false ? "Your character's observations are updating. Wait for synchronization before acting." : !selectedViewpoint ? "No assigned character is available. Ask your DM to assign a body." : !game.run ? "Start an unfinished live run before acting." : controlMode !== "HUMAN" ? "Take control before submitting a command." : "This viewpoint is available for inspection only. Select a body assigned to you to act."}</p> : null}
            {commandError ? <p className="field-error" role="alert">{commandError}</p> : null}
            <button className="button primary" type="submit" disabled={sending || !command.trim() || !canAct}><Send size={15} />{sending ? "Proposing…" : "Send proposal"}</button>
          </form>
          {ownedViewpoint && game.run ? <section aria-label="DM ruling">
            <h3>Try a different approach</h3>
            {game.last_check && <div role="status" aria-live="polite">
              <strong>{game.last_check.outcome.replaceAll("_", " ")}</strong>
              {game.last_check.roll && <p>{game.last_check.roll.skill || game.last_check.roll.ability} · d20 [{game.last_check.roll.dice.join(", ")}] · Total {game.last_check.roll.total}</p>}
              <p>{game.last_check.message}</p>
            </div>}
            {game.last_check?.outcome === "PENDING" ?
              <button type="button" className="button secondary" disabled={!canAct || sending}
                onClick={() => { if (game.last_check) void send({ withdraw: game.last_check.attempt_id }); }}>Withdraw attempt</button>
              : <form className="command-form" onSubmit={event => {
                event.preventDefault();
                if (goal.trim() && method.trim()) void send({ goal: goal.trim(), method: method.trim(), target_id: target || undefined });
              }}>
                <p>Type or dictate what you want to try. Only your character’s attempt goes to the DM.</p>
                <label>Goal<textarea required maxLength={300} rows={2} value={goal} onChange={event => setGoal(event.target.value)} placeholder="Find out whether the seal was broken" /></label>
                <label>Method<textarea required maxLength={300} rows={2} value={method} onChange={event => setMethod(event.target.value)} placeholder="Examine the wax under a candle" /></label>
                <label>Nearby target (optional)<select value={target} onChange={event => setTarget(event.target.value)}>
                  <option value="">No character targeted</option>
                  {game.entities.filter(item => item.entity_id !== selectedViewpointId && item.knowledge_state === "VISIBLE" && item.public_state?.zone_id === ownZone).map(item =>
                    <option key={item.entity_id} value={item.entity_id}>{item.name}</option>)}
                </select></label>
                {!game.dm_authorized && <p>The AI DM is off for this world. A table DM can resolve your request manually.</p>}
                <button type="submit" className="button primary" disabled={!canAct || sending || !goal.trim() || !method.trim() || (!!target && !game.entities.some(item => item.entity_id === target && item.knowledge_state === "VISIBLE"))}>Ask for a ruling</button>
              </form>}
          </section> : null}
          <p className="constitutional-note"><Crosshair size={15} />The model or operator proposes. The kernel validates and commits.</p>
        </Panel>
      </div>
    </div>
  );
}

function EntityRow({ entity, selected, onSelect }: { entity: EntitySummary; selected: boolean; onSelect: () => void }) {
  const health = entity.health === undefined || !entity.max_health ? 0 : Math.round(entity.health / entity.max_health * 100);
  const activityNames = { WEED: "Weeding", REST: "Resting", EAT: "Eating", TRAVEL: "Traveling", SLEEP: "Sleeping", SOCIAL: "Socializing" };
  const measurable = entity.activity && ["WEED", "REST", "EAT"].includes(entity.activity.kind);
  return (
    <button className={`selection-row ${selected ? "selected" : ""}`} type="button" role="option" aria-selected={selected} onClick={onSelect}>
      <span className="entity-sigil">{entity.detail_level === "PRESENCE" ? "•" : entity.name.slice(0, 1)}</span><span><strong>{entity.name}</strong><small>{entity.entity_type} · {entity.location ?? "Unknown"} · {entity.detail_level ?? "VISIBLE"}</small>{entity.activity ? <small>{entity.activity.kind === "SOCIAL" && entity.activity.status === "WAITING" ? "Waiting" : activityNames[entity.activity.kind]} · {measurable ? `${entity.activity.progress_percent}% · ` : ""}{entity.activity.status.toLowerCase()} · work {entity.activity.weeded_units}</small> : null}{entity.health === undefined ? null : <i className="health-track"><b style={{ width: `${health}%` }} /></i>}</span>
    </button>
  );
}
