import { useState, type FormEvent } from "react";
import { Panel } from "../../components/ui/Primitives";
import { EmptyState } from "../../components/ui/States";
import { callTool, type CampaignSnapshot, type FactionSettings } from "./api";

function JsonDraftForm({ label, start, button, submit }: {
  label: string; start: unknown; button: string; submit: (value: unknown) => Promise<void>;
}) {
  const [draft, setDraft] = useState(() => JSON.stringify(start, null, 2));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [saved, setSaved] = useState(false);
  async function save(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError("");
    setSaved(false);
    try {
      await submit(JSON.parse(draft) as unknown);
      setSaved(true);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Unable to save this configuration.");
    } finally {
      setBusy(false);
    }
  }
  return <form className="campaign-form" onSubmit={event => void save(event)}>
    <label>{label}<textarea className="campaign-json" required rows={12} value={draft} onChange={event => { setDraft(event.target.value); setSaved(false); }} /></label>
    {!saved ? <button className="button primary" type="submit" disabled={busy}>{button}</button> : <p role="status">Saved.</p>}
    {error ? <p role="alert" className="field-error">{error}</p> : null}
  </form>;
}

const lines = (text: string) => text.split("\n").map(line => line.trim()).filter(Boolean);

function FactionForm({ faction, save }: { faction: FactionSettings; save: (settings: FactionSettings) => Promise<void> }) {
  const [name, setName] = useState(faction.name);
  const [goals, setGoals] = useState(faction.goals.join("\n"));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try { await save({ ...faction, name: name.trim(), goals: lines(goals) }); }
    catch (reason) { setError(reason instanceof Error ? reason.message : "Unable to update the faction."); }
    finally { setBusy(false); }
  }
  return <form className="campaign-form" onSubmit={event => void submit(event)}>
    <label>Faction name<input value={name} onChange={event => setName(event.target.value)} required maxLength={120} /></label>
    <label>Faction goals (one per line)<textarea value={goals} onChange={event => setGoals(event.target.value)} rows={4} /></label>
    <button className="button primary" type="submit" disabled={busy || !name.trim()}>Save faction</button>
    {error ? <p role="alert" className="field-error">{error}</p> : null}
  </form>;
}

export function CampaignSetupPanel({ snapshot, reload }: { snapshot: CampaignSnapshot; reload: () => void }) {
  const { scope, inspection } = snapshot;
  const [factionId, selectFaction] = useState("");
  const [deityId, selectDeity] = useState("");
  const [campaignId] = useState(() => crypto.randomUUID());
  const factions = Object.values(inspection.factions.singleton);
  const faction = factions.find(item => item.faction.faction_id === factionId) ?? factions[0];
  const deity = inspection.deity_definitions.find(item => item.deity_id === deityId) ?? inspection.deity_definitions[0];
  const deityRules = deity ? inspection.gods.singleton?.[deity.deity_id] : undefined;

  async function config(name: string, payload: Record<string, unknown>) {
    const receipt = await callTool(scope, name, payload, { command: true });
    if (receipt.status !== "DONE") throw new Error("The configuration has not committed.");
    reload();
  }

  if (!scope.runId) return <EmptyState title="No live run" detail="Start a live run before installing a campaign." />;
  return <>
    <Panel title="Starting world">
      <div className="campaign-panel-body">
        {inspection.campaign_configured ? <p>The starting world is installed. Use the faction and deity editors for live updates.</p> :
          <JsonDraftForm label="Campaign definition (JSON)" button="Install starting world" start={{
            schema_version: 1, campaign_id: campaignId, title: inspection.name,
            locations: [], residents: [], placements: [], factions: [], deities: [], relationships: [], conflicts: [],
          }} submit={definition => config("tabletop.campaign.setup", { definition })} />}
      </div>
    </Panel>
    <Panel title="Story setup">
      <div className="campaign-panel-body">
        {inspection.story_outline.length ? <p>{inspection.story_outline.length} authored milestones are installed. Follow their progress in Story.</p> :
          <JsonDraftForm label="Story definition (JSON)" button="Install story milestones" start={{ schema_version: 1, set_pieces: [] }} submit={definition => config("tabletop.campaign.configure_story", { definition })} />}
      </div>
    </Panel>
    <Panel title="Live factions">
      <div className="campaign-panel-body">
        {faction ? <>
          <label>Faction<select value={faction.faction.faction_id} onChange={event => selectFaction(event.target.value)}>{factions.map(row => <option key={row.faction.faction_id} value={row.faction.faction_id}>{row.faction.name}</option>)}</select></label>
          <FactionForm key={`${faction.faction.faction_id}:${faction.revision}`} faction={faction.faction} save={value => config("tabletop.faction.configure", {
            expected_revision: faction.revision, faction_id: value.faction_id, name: value.name,
            members: value.members, leader_id: value.leader_id, territory: value.territory, goals: value.goals,
          })} />
        </> : <EmptyState title="No factions" detail="Author factions in the campaign definition." />}
      </div>
    </Panel>
    <Panel title="Divine rules">
      <div className="campaign-panel-body">
        {deity ? <>
          <label>Deity<select value={deity.deity_id} onChange={event => selectDeity(event.target.value)}>{inspection.deity_definitions.map(row => <option key={row.deity_id} value={row.deity_id}>{row.name}</option>)}</select></label>
          <p>Domains · {deity.domains.join(", ")}</p>
          <JsonDraftForm key={`${deity.deity_id}:${deityRules?.revision ?? 0}`} label="Intervention rules (JSON)" button="Save divine rules" start={{
            ...(deityRules ? {} : { starting_power: 0 }), rules: deityRules?.rules ?? [],
          }} submit={value => {
            if (!value || typeof value !== "object" || Array.isArray(value) || !("rules" in value)) throw new Error("Enter an object with intervention rules.");
            return config("tabletop.divine.configure", { ...value, deity_id: deity.deity_id, expected_revision: deityRules?.revision ?? 0 });
          }} />
        </> : <EmptyState title="No deities" detail="Author deities and their domains in the campaign definition." />}
      </div>
    </Panel>
  </>;
}
